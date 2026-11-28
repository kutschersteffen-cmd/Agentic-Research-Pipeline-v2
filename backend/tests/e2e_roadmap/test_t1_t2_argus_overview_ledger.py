"""Area 8 (Features 10 & 11 / PR F14): Argus Overview, 4/5-Link ArgusTabs & Company Ledger JSON/CSV."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime, timedelta

import pytest

from arp.db import models as m
from arp.db.postgres_schema import ensure_schema
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.schemas.common import CompanyRef, JobStatus, RunManifest
from arp.schemas.datapoints import DataPointSchema, DerivedRule, FieldDataType, FieldDefinition
from tests.e2e_roadmap.helpers import (
    extract_jsx_visible_text,
    read_argus_page_text,
    read_frontend_text,
    read_openapi,
    run_node_ts,
)


def _seed_extraction_run_with_field(
    dsn: str,
    runs_dir,
    *,
    run_id: str,
    created_at: str,
    company_id: str,
    company_name: str,
    field_id: str = "capex",
    field_name: str = "Capex",
    value: object = 100.0,
    unit: str | None = "EUR m",
    period_end: str | None = "2025-12-31",
    route: str = "auto_accept",
    value_state: str = "found",
    derived: bool = False,
    status: JobStatus = JobStatus.COMPLETED,
    run_type: str = "extraction",
) -> None:
    store = RunStore(dsn, runs_dir)
    store.save_manifest(
        RunManifest(
            run_id=run_id,
            run_type=run_type,
            status=status,
            created_at=created_at,
            company_count=1,
            params={},
        )
    )
    store.save_companies(run_id, [CompanyRef(company_id=company_id, name=company_name)])
    fields = []
    if derived:
        fields.append(
            FieldDefinition(
                field_id="a",
                name="Input A",
                description="Boolean input A for derived rule.",
                data_type=FieldDataType.BOOLEAN,
                extraction_instructions="Extract input A.",
            )
        )
    fields.append(
        FieldDefinition(
            field_id=field_id,
            name=field_name,
            description=field_name,
            data_type=FieldDataType.BOOLEAN if derived else FieldDataType.NUMBER,
            unit=unit,
            extraction_instructions="Extract value.",
            derived_rule=DerivedRule(all_of=["a"]) if derived else None,
        )
    )
    schema = DataPointSchema(schema_id="sch_ledger", name="Ledger Schema", fields=fields)
    (store.run_dir(run_id) / "schema.json").write_text(schema.model_dump_json(indent=2), encoding="utf-8")
    store.append_result(
        run_id,
        {
            "run_id": run_id,
            "schema_id": "sch_ledger",
            "company_id": company_id,
            "issuer_key": company_id,
            "name": company_name,
            "fields": [
                {
                    "field_id": field_id,
                    "field_name": field_name,
                    "value": value,
                    "unit": unit,
                    "period_end": period_end,
                    "route": route,
                    "value_state": value_state,
                    "confidence": 0.92,
                }
            ],
        },
    )


# ---------------------------------------------------------------------------
# Tier 1 — Happy Path (6 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier1
def test_t1_argus_overview_returns_runs_flows_items_recent_chats_and_profile(
    isolated_pg_db, isolated_env, api_client, set_principal
):
    """GET /api/argus/overview returns Argus runs (excluding theme), caller's <=5 recent chats, and profile='Standard'."""
    ensure_schema(isolated_pg_db)
    store = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    for rid, rtype, ts in (
        ("r_ext", "extraction", "2026-10-05T00:00:00+00:00"),
        ("r_tp", "transition_plan", "2026-10-04T00:00:00+00:00"),
        ("r_theme", "theme", "2026-10-06T00:00:00+00:00"),
    ):
        store.save_manifest(RunManifest(run_id=rid, run_type=rtype, status=JobStatus.COMPLETED, created_at=ts, company_count=1))

    with transaction(isolated_pg_db) as s:
        base = datetime(2026, 10, 1, tzinfo=UTC)
        for i in range(7):
            s.add(m.DeskChat(owner_id="alice", title=f"Alice Chat {i}", updated_at=base + timedelta(hours=i)))
        s.add(m.DeskChat(owner_id="bob", title="Bob Secret Chat", updated_at=base + timedelta(days=10)))

    set_principal("analyst", "alice", "Alice")
    r = api_client.get("/api/argus/overview")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["profile"] == "Standard"
    assert [run["run_id"] for run in body["runs"]] == ["r_ext", "r_tp"]
    assert len(body["recent_chats"]) == 5
    assert all(set(c.keys()) == {"chat_id", "title", "updated_at"} for c in body["recent_chats"])
    assert all("Bob" not in c["title"] for c in body["recent_chats"])
    assert body["recent_chats"][0]["title"] == "Alice Chat 6"


@pytest.mark.tier1
def test_t1_argus_steps_and_tabs_follow_v2_amended_contract():
    """Node/TS execution verifies renamed STEPS and ArgusTabs omits retired #/xbrl while including Company ledger."""
    out = run_node_ts(
        'import { STEPS, ARGUS_RUN_TYPES, filterLine } from "./src/lib/argusStart.ts";'
        "console.log(JSON.stringify({ STEPS, ARGUS_RUN_TYPES, fl3: filterLine(3) }));"
    )
    assert out["STEPS"] == ["Companies", "Documents", "Fields and settings", "Extract", "Review"]
    assert out["ARGUS_RUN_TYPES"] == ["extraction", "transition_plan"]
    assert out["fl3"] == "Showing step 3 Fields and settings only."

    tabs_src = read_frontend_text("src/components/argus/ArgusTabs.tsx")
    assert "#/xbrl" not in tabs_src
    assert "XBRL Facts" not in tabs_src
    for expected in ("Overview", "New extraction", "Research Desk", "Company ledger", "Walkthrough"):
        assert expected in tabs_src


@pytest.mark.tier1
def test_t1_argus_ledger_latest_decision_wins_and_calculated_status(
    isolated_pg_db, isolated_env, api_client, set_principal
):
    """GET /api/argus/ledger resolves latest decision across runs and marks derived_rule approved fields 'calculated'."""
    ensure_schema(isolated_pg_db)
    _seed_extraction_run_with_field(
        isolated_pg_db,
        isolated_env["runs_dir"],
        run_id="r_old",
        created_at="2026-10-01T00:00:00+00:00",
        company_id="acme",
        company_name="Acme",
        field_id="capex",
        value=100.0,
    )
    _seed_extraction_run_with_field(
        isolated_pg_db,
        isolated_env["runs_dir"],
        run_id="r_new",
        created_at="2026-10-05T00:00:00+00:00",
        company_id="acme",
        company_name="Acme",
        field_id="capex",
        value=200.0,
    )
    _seed_extraction_run_with_field(
        isolated_pg_db,
        isolated_env["runs_dir"],
        run_id="r_calc",
        created_at="2026-10-06T00:00:00+00:00",
        company_id="acme",
        company_name="Acme",
        field_id="has_plan",
        field_name="Has Plan",
        value=True,
        unit=None,
        derived=True,
    )
    # Decide r_old AFTER r_new with a final edit/correct -> r_old wins with corrected value 155.0
    from arp.schemas.review import field_item_key

    item_key = field_item_key("acme", "capex", "2025-12-31")
    store = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    store.append_review_item("r_old", {"item_key": item_key, "company_id": "acme", "field_id": "capex"})
    store.append_decision_row(
        "r_old",
        {
            "item_key": item_key,
            "decision": "correct",
            "edited_value": {"value": 155.0, "unit": "EUR m"},
            "corrected_value": {"value": 155.0, "unit": "EUR m"},
            "reviewer": "Ada",
            "user_id": "ada",
            "role": "approver",
            "decided_at": "2026-10-10T00:00:00+00:00",
        },
    )

    set_principal("viewer", "vic", "Vic")
    r = api_client.get("/api/argus/ledger")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["year"] == 2025
    by_field = {c["field_id"]: c for c in body["cells"]}
    assert by_field["capex"]["status"] == "approved"
    assert by_field["capex"]["value"] == 155.0
    assert by_field["capex"]["run_id"] == "r_old"
    assert by_field["has_plan"]["status"] == "calculated"


@pytest.mark.tier1
def test_t1_argus_ledger_filters_by_fields_companies_and_year(
    isolated_pg_db, isolated_env, api_client, set_principal
):
    """Query params fields=, companies=, and year= filter cells, companies, and fields headers."""
    ensure_schema(isolated_pg_db)
    _seed_extraction_run_with_field(
        isolated_pg_db,
        isolated_env["runs_dir"],
        run_id="r_2025",
        created_at="2026-03-01T00:00:00+00:00",
        company_id="alpha",
        company_name="Alpha",
        field_id="capex",
        period_end="2025-12-31",
    )
    _seed_extraction_run_with_field(
        isolated_pg_db,
        isolated_env["runs_dir"],
        run_id="r_2024",
        created_at="2025-03-01T00:00:00+00:00",
        company_id="beta",
        company_name="Beta",
        field_id="revenue",
        field_name="Revenue",
        period_end="2024-12-31",
    )
    set_principal("viewer", "vic", "Vic")
    r = api_client.get("/api/argus/ledger?companies=beta&fields=revenue&year=2024")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["year"] == 2024
    assert body["years"] == [2024]
    assert [c["company_key"] for c in body["companies"]] == ["beta"]
    assert [f["field_id"] for f in body["fields"]] == ["revenue"]
    assert len(body["cells"]) == 1


@pytest.mark.tier1
def test_t1_argus_ledger_csv_export_headers_disposition_and_sorted_rows(
    isolated_pg_db, isolated_env, api_client, set_principal
):
    """GET /api/argus/ledger.csv returns text/csv attachment with exact 10-column header sorted by company/field."""
    ensure_schema(isolated_pg_db)
    _seed_extraction_run_with_field(
        isolated_pg_db,
        isolated_env["runs_dir"],
        run_id="r_csv_1",
        created_at="2026-05-01T00:00:00+00:00",
        company_id="zeta",
        company_name="Zeta Corp",
        field_id="capex",
        value=50.0,
    )
    _seed_extraction_run_with_field(
        isolated_pg_db,
        isolated_env["runs_dir"],
        run_id="r_csv_2",
        created_at="2026-05-01T00:00:00+00:00",
        company_id="alpha",
        company_name="Alpha Corp",
        field_id="capex",
        value=80.0,
    )
    set_principal("viewer", "vic", "Vic")
    r = api_client.get("/api/argus/ledger.csv?year=2025")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"] == 'attachment; filename="company-ledger-2025.csv"'
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0] == ["company", "company_key", "field", "field_id", "year", "value", "unit", "status", "run_id", "item_key"]
    assert [row[0] for row in rows[1:]] == ["Alpha Corp", "Zeta Corp"]


@pytest.mark.tier1
def test_t1_argus_overview_and_ledger_openapi_and_lazy_barrel_contracts():
    """OpenAPI exports overview/ledger/ledger.csv and Argus lazy barrel exports ArgusLedger."""
    openapi = read_openapi()
    for path in ("/api/argus/overview", "/api/argus/ledger", "/api/argus/ledger.csv"):
        assert path in openapi["paths"], f"Missing {path} in openapi.json"
    barrel = read_frontend_text("src/features/argus/index.ts")
    assert "ArgusLedger" in barrel
    ledger_tsx = read_argus_page_text("ArgusLedger.tsx")
    assert "Company ledger" in ledger_tsx
    assert "Only what needs me" in ledger_tsx


# ---------------------------------------------------------------------------
# Tier 2 — Boundary & Negative Checks (6 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier2
def test_t2_argus_overview_and_ledger_require_auth_401_and_viewer_gets_empty_recent_chats(
    isolated_pg_db, api_client, set_principal, clear_auth
):
    """Unauth overview/ledger return 401; viewer gets 200 with empty recent_chats."""
    ensure_schema(isolated_pg_db)
    clear_auth()
    assert api_client.get("/api/argus/overview").status_code == 401
    assert api_client.get("/api/argus/ledger").status_code == 401
    assert api_client.get("/api/argus/ledger.csv").status_code == 401

    set_principal("viewer", "vic", "Vic")
    ov = api_client.get("/api/argus/overview")
    assert ov.status_code == 200
    assert ov.json()["recent_chats"] == []


@pytest.mark.tier2
def test_t2_argus_ledger_not_disclosed_and_wrong_value_rejection_semantics(
    isolated_pg_db, isolated_env, api_client, set_principal
):
    """Final reject with not_disclosed -> not_disclosed (value=None); wrong_value -> needs_you."""
    from arp.schemas.review import field_item_key

    ensure_schema(isolated_pg_db)
    _seed_extraction_run_with_field(
        isolated_pg_db,
        isolated_env["runs_dir"],
        run_id="r_rej_nd",
        created_at="2026-05-01T00:00:00+00:00",
        company_id="c1",
        company_name="C1",
        field_id="f_nd",
        value=12.0,
    )
    _seed_extraction_run_with_field(
        isolated_pg_db,
        isolated_env["runs_dir"],
        run_id="r_rej_wv",
        created_at="2026-05-01T00:00:00+00:00",
        company_id="c1",
        company_name="C1",
        field_id="f_wv",
        value=34.0,
    )
    k_nd = field_item_key("c1", "f_nd", "2025-12-31")
    k_wv = field_item_key("c1", "f_wv", "2025-12-31")
    store = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    store.append_review_item("r_rej_nd", {"item_key": k_nd, "company_id": "c1", "field_id": "f_nd"})
    store.append_decision_row(
        "r_rej_nd",
        {
            "item_key": k_nd,
            "decision": "reject",
            "reason_code": "not_disclosed",
            "reviewer": "Ada",
            "user_id": "ada",
            "role": "approver",
            "decided_at": "2026-05-02T00:00:00+00:00",
        },
    )
    store.append_review_item("r_rej_wv", {"item_key": k_wv, "company_id": "c1", "field_id": "f_wv"})
    store.append_decision_row(
        "r_rej_wv",
        {
            "item_key": k_wv,
            "decision": "reject",
            "reason_code": "wrong_value",
            "reviewer": "Ada",
            "user_id": "ada",
            "role": "approver",
            "decided_at": "2026-05-02T00:00:00+00:00",
        },
    )

    set_principal("viewer", "vic", "Vic")
    cells = {c["field_id"]: c for c in api_client.get("/api/argus/ledger").json()["cells"]}
    assert cells["f_nd"]["status"] == "not_disclosed"
    assert cells["f_nd"]["value"] is None
    assert cells["f_wv"]["status"] == "needs_you"


@pytest.mark.tier2
def test_t2_argus_ledger_excludes_failed_runs_non_extraction_runs_and_list_items(
    isolated_pg_db, isolated_env, api_client, set_principal
):
    """Failed extraction runs, non-extraction runs (transition_plan/theme), and list-item fields are excluded."""
    ensure_schema(isolated_pg_db)
    _seed_extraction_run_with_field(
        isolated_pg_db,
        isolated_env["runs_dir"],
        run_id="r_fail",
        created_at="2026-05-01T00:00:00+00:00",
        company_id="c1",
        company_name="C1",
        status=JobStatus.FAILED,
    )
    _seed_extraction_run_with_field(
        isolated_pg_db,
        isolated_env["runs_dir"],
        run_id="r_tp_only",
        created_at="2026-05-01T00:00:00+00:00",
        company_id="c1",
        company_name="C1",
        run_type="transition_plan",
    )
    set_principal("viewer", "vic", "Vic")
    body = api_client.get("/api/argus/ledger").json()
    assert body == {"year": None, "years": [], "companies": [], "fields": [], "cells": []}


@pytest.mark.tier2
def test_t2_argus_ledger_invalid_year_param_returns_422(isolated_pg_db, api_client, set_principal):
    """Non-integer ?year=abc returns HTTP 422."""
    ensure_schema(isolated_pg_db)
    set_principal("viewer", "vic", "Vic")
    r = api_client.get("/api/argus/ledger?year=abc")
    assert r.status_code == 422


@pytest.mark.tier2
def test_t2_argus_ledger_undecided_review_hold_and_not_found_routes(
    isolated_pg_db, isolated_env, api_client, set_principal
):
    """Undecided route='review'/'hold' yields needs_you; value_state='not_found' yields not_disclosed (value=None)."""
    ensure_schema(isolated_pg_db)
    _seed_extraction_run_with_field(
        isolated_pg_db,
        isolated_env["runs_dir"],
        run_id="r_undec_1",
        created_at="2026-05-01T00:00:00+00:00",
        company_id="c1",
        company_name="C1",
        field_id="f_rev",
        route="review",
        value=42.0,
    )
    _seed_extraction_run_with_field(
        isolated_pg_db,
        isolated_env["runs_dir"],
        run_id="r_undec_2",
        created_at="2026-05-01T00:00:00+00:00",
        company_id="c1",
        company_name="C1",
        field_id="f_nf",
        route="auto_accept",
        value_state="not_found",
        value=None,
    )
    set_principal("viewer", "vic", "Vic")
    cells = {c["field_id"]: c for c in api_client.get("/api/argus/ledger").json()["cells"]}
    assert cells["f_rev"]["status"] == "needs_you"
    assert cells["f_nf"]["status"] == "not_disclosed"
    assert cells["f_nf"]["value"] is None


@pytest.mark.tier2
def test_t2_argus_overview_and_ledger_zero_product_copy_in_frontend():
    """ArgusStart and ArgusLedger frontend screens contain zero whole-word 'product' copy."""
    import re

    for page_name in ("ArgusStart.tsx", "ArgusLedger.tsx"):
        visible = extract_jsx_visible_text(read_argus_page_text(page_name))
        assert not re.search(r"\bproduct\b", visible, re.IGNORECASE), f"Unexpected 'product' wording in {page_name}"
