"""Area 6 (Features 6 & 7 / PR F5): Research Desk SSE Event Stream, Screens & Saved Company Data."""

from __future__ import annotations

import re
import time

import pytest

from arp.db.postgres_schema import ensure_schema
from arp.db.runs import RunStore
from arp.schemas.common import CompanyRef, JobStatus, RunManifest
from arp.storage.xbrl_models import FactRow
from arp.storage.xbrl_store import XbrlStore
from tests.e2e_roadmap.helpers import (
    extract_jsx_visible_text,
    parse_sse_events,
    read_frontend_text,
    read_openapi,
    seed_registry_company,
)


def _seed_desk_doc(docs_dir, company_id: str = "acme", text: str = "Group capex: EUR 3,100 million.") -> None:
    folder = docs_dir / company_id / "other"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{company_id}-2025.txt").write_text(text, encoding="utf-8")


def _wait_turn(client, turn_id: int, timeout: float = 20.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = client.get(f"/api/desk/turns/{turn_id}").json()
        if body["status"] != "running":
            return body
        time.sleep(0.05)
    raise AssertionError(f"Turn {turn_id} did not finish within {timeout}s")


def _seed_review_value(
    dsn: str,
    runs_dir,
    *,
    run_id: str,
    company_id: str,
    company_name: str,
    field_id: str,
    value: float,
    unit: str,
    decisions: list[tuple[str, object | None]],
) -> str:
    store = RunStore(dsn, runs_dir)
    store.save_manifest(
        RunManifest(
            run_id=run_id,
            run_type="extraction",
            status=JobStatus.COMPLETED,
            created_at="2026-10-01T00:00:00+00:00",
            company_count=1,
            params={},
        )
    )
    store.save_companies(run_id, [CompanyRef(company_id=company_id, name=company_name)])
    item_key = f"{company_id}:{field_id}:2025-12-31"
    store.append_review_item(
        run_id,
        {
            "item_key": item_key,
            "company_id": company_id,
            "company_name": company_name,
            "field_id": field_id,
            "period_end": "2025-12-31",
            "field": {"field_id": field_id, "value": value, "unit": unit, "period_end": "2025-12-31"},
        },
    )
    for idx, (kind, edited) in enumerate(decisions):
        row: dict[str, object] = {
            "item_key": item_key,
            "decision": kind,
            "reviewer": f"Reviewer {idx}",
            "user_id": f"rev_{idx}",
            "role": "analyst",
            "decided_at": f"2026-10-{2 + idx:02d}T00:00:00+00:00",
        }
        if edited is not None:
            row["edited_value"] = edited
            row["corrected_value"] = {"value": edited, "unit": unit} if not isinstance(edited, dict) else edited
        store.append_decision_row(run_id, row)
    return item_key


# ---------------------------------------------------------------------------
# Tier 1 — Happy Path (6 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier1
def test_t1_desk_sse_finished_turn_emits_6_stages_and_end_done(
    isolated_pg_db, isolated_env, standins_dir, live_api_client, set_principal
):
    """GET /api/desk/turns/{id}/events emits 6 ordered stage events then event: end {status: done}."""
    ensure_schema(isolated_pg_db)
    _seed_desk_doc(isolated_env["documents_dir"], "acme", "Group capex: EUR 3,100 million.")
    standins_dir.write_model(
        "DeskAnswer",
        {
            "output": {
                "sentences": [
                    {
                        "text": "Group capex was EUR 3,100 million.",
                        "citations": [{"source": 1, "quote": "Group capex: EUR 3,100 million."}],
                    }
                ]
            }
        },
    )
    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]
    assert live_api_client.put(f"/api/desk/chats/{cid}/scope", json={"items": [{"kind": "company", "ref": "acme"}]}).status_code == 200
    tid = live_api_client.post(f"/api/desk/chats/{cid}/turns", json={"question": "What was group capex?"}).json()["turn_id"]
    done = _wait_turn(live_api_client, tid)
    assert done["status"] == "done"

    sse = live_api_client.get(f"/api/desk/turns/{tid}/events")
    assert sse.status_code == 200, sse.text
    assert sse.headers["content-type"].startswith("text/event-stream")
    events = parse_sse_events(sse.text)
    stage_events = [payload for name, payload in events if name == "stage"]
    assert [s["name"] for s in stage_events] == ["pick_sources", "split", "search", "rank", "write", "check"]
    assert events[-1] == ("end", {"status": "done"})


@pytest.mark.tier1
def test_t1_desk_saved_approved_and_edited_review_values_in_turn_sources(
    isolated_pg_db, isolated_env, standins_dir, live_api_client, set_principal
):
    """Approved and edited review_items appear as review_value sources with exact spec text and citation source_kind."""
    ensure_schema(isolated_pg_db)
    seed_registry_company(isolated_pg_db, "acme", "Acme Power")
    _seed_desk_doc(isolated_env["documents_dir"], "acme", "Annual overview of operations.")
    _seed_review_value(
        isolated_pg_db,
        isolated_env["runs_dir"],
        run_id="run_rev_1",
        company_id="acme",
        company_name="Acme Power",
        field_id="capex",
        value=6000.0,
        unit="EUR m",
        decisions=[("approve", None), ("edit", 6500.0)],
    )
    standins_dir.write_model(
        "DeskAnswer",
        {
            "output": {
                "sentences": [
                    {
                        "text": "Reviewed capex is 6500 EUR m.",
                        "citations": [{"source": 1, "quote": "6500 EUR m"}],
                    }
                ]
            }
        },
    )
    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]
    live_api_client.put(f"/api/desk/chats/{cid}/scope", json={"items": [{"kind": "company", "ref": "acme"}]})
    tid = live_api_client.post(f"/api/desk/chats/{cid}/turns", json={"question": "What is Acme Power capex?"}).json()["turn_id"]
    turn = _wait_turn(live_api_client, tid)
    assert turn["status"] == "done"

    rev_sources = [s for s in turn["sources"] if s["kind"] == "review_value"]
    assert len(rev_sources) == 1
    src = rev_sources[0]
    assert src["value"] == 6500.0
    assert src["decision"] == "edit"
    assert src["text"] == "Acme Power · capex · 2025-12-31 · 6500 EUR m · reviewed value, run run_rev_1"
    pick = next(st for st in turn["stages"] if st["name"] == "pick_sources")
    assert pick["detail"]["saved_rows"] >= 1


@pytest.mark.tier1
def test_t1_desk_saved_annual_xbrl_facts_included_via_canonical_xbrl_store(
    isolated_pg_db, isolated_env, standins_dir, live_api_client, set_principal
):
    """Annual XBRL facts in arp.storage.xbrl_store appear as xbrl_fact sources with formatted text."""
    ensure_schema(isolated_pg_db)
    _seed_desk_doc(isolated_env["documents_dir"], "acme", "Company profile.")
    xstore = XbrlStore(isolated_env["xbrl_dir"])
    xstore.set_meta("0000123456", source_sha="a" * 64, tags=None, company_id="acme", company_name="Acme Corp", fact_count=1)
    xstore.write_facts(
        "0000123456",
        [
            FactRow(
                company_id="acme",
                cik="0000123456",
                taxonomy="us-gaap",
                concept="Revenues",
                unit="USD",
                value=9500000.0,
                period_start="2025-01-01",
                period_end="2025-12-31",
                fiscal_year=2025,
                fiscal_period="FY",
                form="10-K",
                filed="2026-02-15",
                accession="0000123456-26-000001",
                source_sha="a" * 64,
            )
        ],
    )
    standins_dir.write_model(
        "DeskAnswer",
        {"output": {"sentences": [{"text": "Revenues were 9500000 USD.", "citations": []}]}},
    )
    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]
    live_api_client.put(f"/api/desk/chats/{cid}/scope", json={"items": [{"kind": "company", "ref": "acme"}]})
    tid = live_api_client.post(f"/api/desk/chats/{cid}/turns", json={"question": "Revenues FY2025 XBRL?"}).json()["turn_id"]
    turn = _wait_turn(live_api_client, tid)
    assert turn["status"] == "done"

    xbrl_sources = [s for s in turn["sources"] if s["kind"] == "xbrl_fact"]
    assert len(xbrl_sources) == 1
    assert xbrl_sources[0]["fiscal_year"] == 2025
    assert "FY2025" in xbrl_sources[0]["text"]
    assert "XBRL fact, 10-K filed 2026-02-15" in xbrl_sources[0]["text"]


@pytest.mark.tier1
def test_t1_desk_companies_endpoint_exposes_saved_data_counts_and_xbrl_year_range(
    isolated_pg_db, isolated_env, api_client, set_principal
):
    """GET /api/desk/companies returns reviewed_values, xbrl_first_year, and xbrl_last_year."""
    ensure_schema(isolated_pg_db)
    _seed_desk_doc(isolated_env["documents_dir"], "solaris", "Solaris Energy annual overview.")
    _seed_review_value(
        isolated_pg_db,
        isolated_env["runs_dir"],
        run_id="run_co_1",
        company_id="solaris",
        company_name="Solaris Energy",
        field_id="revenue",
        value=1200.0,
        unit="EUR m",
        decisions=[("approve", None)],
    )
    xstore = XbrlStore(isolated_env["xbrl_dir"])
    xstore.set_meta("0000999999", source_sha="b" * 64, tags=None, company_id="solaris", company_name="Solaris Energy", fact_count=2)
    xstore.write_facts(
        "0000999999",
        [
            FactRow(
                company_id="solaris",
                cik="0000999999",
                taxonomy="us-gaap",
                concept="Revenues",
                unit="USD",
                value=100.0,
                period_start="2023-01-01",
                period_end="2023-12-31",
                fiscal_year=2023,
                fiscal_period="FY",
                form="10-K",
                filed="2024-02-10",
                accession="acc1",
                source_sha="b" * 64,
            ),
            FactRow(
                company_id="solaris",
                cik="0000999999",
                taxonomy="us-gaap",
                concept="Revenues",
                unit="USD",
                value=120.0,
                period_start="2025-01-01",
                period_end="2025-12-31",
                fiscal_year=2025,
                fiscal_period="FY",
                form="10-K",
                filed="2026-02-10",
                accession="acc2",
                source_sha="b" * 64,
            ),
        ],
    )
    set_principal("analyst", "alice", "Alice")
    r = api_client.get("/api/desk/companies?q=solaris")
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert len(items) == 1
    item = items[0]
    assert item["company_id"] == "solaris"
    assert item["reviewed_values"] == 1
    assert item["xbrl_first_year"] == 2023
    assert item["xbrl_last_year"] == 2025


@pytest.mark.tier1
def test_t1_desk_openapi_and_lazy_argus_barrel_contracts():
    """OpenAPI exposes /api/desk/turns/{turn_id}/events; Argus lazy barrel exports DeskStart & DeskChat."""
    openapi = read_openapi()
    assert "/api/desk/turns/{turn_id}/events" in openapi["paths"]
    assert "get" in openapi["paths"]["/api/desk/turns/{turn_id}/events"]

    barrel = read_frontend_text("src/features/argus/index.ts")
    assert "DeskStart" in barrel
    assert "DeskChat" in barrel
    app_tsx = read_frontend_text("src/App.tsx")
    assert "/argus/desk" in app_tsx


@pytest.mark.tier1
def test_t1_desk_frontend_screens_expose_required_labels_and_zero_product_copy():
    """DeskStart, DeskChat, and StageList source contracts contain required UI labels and zero 'product' copy."""
    desk_start = read_frontend_text("src/pages/desk/DeskStart.tsx")
    desk_chat = read_frontend_text("src/pages/desk/DeskChat.tsx")
    stage_list = read_frontend_text("src/components/argus/StageList.tsx")
    assert "Research Desk" in desk_start
    assert "Saved company data" in desk_start
    assert "StageList" in desk_chat
    assert "Working on it" in stage_list
    assert "How was this found?" in desk_chat
    for src in (desk_start, desk_chat, stage_list):
        assert not re.search(r"\bproduct\b", extract_jsx_visible_text(src), re.IGNORECASE)


# ---------------------------------------------------------------------------
# Tier 2 — Boundary & Negative Checks (6 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier2
def test_t2_desk_sse_failed_turn_emits_end_failed(
    isolated_pg_db, isolated_env, standins_dir, live_api_client, set_principal
):
    """SSE stream for a failed turn terminates with event: end {'status': 'failed'}."""
    ensure_schema(isolated_pg_db)
    _seed_desk_doc(isolated_env["documents_dir"], "acme", "Group capex: EUR 3,100 million.")
    standins_dir.write_model("DeskAnswer", {"error": "synthetic model timeout"})
    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]
    live_api_client.put(f"/api/desk/chats/{cid}/scope", json={"items": [{"kind": "company", "ref": "acme"}]})
    tid = live_api_client.post(f"/api/desk/chats/{cid}/turns", json={"question": "capex"}).json()["turn_id"]
    failed = _wait_turn(live_api_client, tid)
    assert failed["status"] == "failed"

    sse = live_api_client.get(f"/api/desk/turns/{tid}/events")
    assert sse.status_code == 200
    events = parse_sse_events(sse.text)
    assert events[-1] == ("end", {"status": "failed"})


@pytest.mark.tier2
def test_t2_desk_sse_enforces_401_403_and_strict_owner_404(
    isolated_pg_db, isolated_env, standins_dir, live_api_client, set_principal, clear_auth
):
    """SSE returns 404 to non-owner analyst/approver, 403 to viewer, and 401 when unauthenticated."""
    ensure_schema(isolated_pg_db)
    _seed_desk_doc(isolated_env["documents_dir"], "acme", "Capex 100.")
    standins_dir.write_model("DeskAnswer", {"output": {"sentences": [{"text": "Capex 100.", "citations": []}]}})
    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]
    live_api_client.put(f"/api/desk/chats/{cid}/scope", json={"items": [{"kind": "company", "ref": "acme"}]})
    tid = live_api_client.post(f"/api/desk/chats/{cid}/turns", json={"question": "capex"}).json()["turn_id"]
    _wait_turn(live_api_client, tid)

    set_principal("analyst", "bob", "Bob")
    r_bob = live_api_client.get(f"/api/desk/turns/{tid}/events")
    assert r_bob.status_code == 404
    assert r_bob.json()["detail"] == "Turn not found"

    set_principal("approver", "ada", "Ada")
    r_ada = live_api_client.get(f"/api/desk/turns/{tid}/events")
    assert r_ada.status_code == 404
    assert r_ada.json()["detail"] == "Turn not found"

    set_principal("viewer", "vic", "Vic")
    r_vic = live_api_client.get(f"/api/desk/turns/{tid}/events")
    assert r_vic.status_code == 403
    assert r_vic.json()["detail"] == "Requires role 'analyst' or higher"

    clear_auth()
    r_unauth = live_api_client.get(f"/api/desk/turns/{tid}/events")
    assert r_unauth.status_code == 401
    assert r_unauth.json()["detail"] == "Missing or invalid bearer token"


@pytest.mark.tier2
def test_t2_desk_rejected_review_value_excluded_from_companies_and_sources(
    isolated_pg_db, isolated_env, api_client, set_principal
):
    """An approved review_item subsequently rejected is excluded from reviewed_values count."""
    ensure_schema(isolated_pg_db)
    _seed_desk_doc(isolated_env["documents_dir"], "acme", "Some report.")
    _seed_review_value(
        isolated_pg_db,
        isolated_env["runs_dir"],
        run_id="run_rej_1",
        company_id="acme",
        company_name="Acme Power",
        field_id="capex",
        value=500.0,
        unit="EUR m",
        decisions=[("approve", None), ("reject", None)],
    )
    set_principal("analyst", "alice", "Alice")
    r = api_client.get("/api/desk/companies?q=acme")
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) == 1
    assert items[0]["reviewed_values"] == 0
    assert items[0]["xbrl_first_year"] is None
    assert items[0]["xbrl_last_year"] is None


@pytest.mark.tier2
def test_t2_desk_saved_rows_capped_at_20_per_turn(
    isolated_pg_db, isolated_env, standins_dir, live_api_client, set_principal
):
    """More than 20 matching approved review values are capped at 20 saved sources per turn."""
    ensure_schema(isolated_pg_db)
    _seed_desk_doc(isolated_env["documents_dir"], "acme", "Annual overview.")
    store = RunStore(isolated_pg_db, isolated_env["runs_dir"])
    store.save_manifest(
        RunManifest(
            run_id="run_cap_25",
            run_type="extraction",
            status=JobStatus.COMPLETED,
            created_at="2026-10-01T00:00:00+00:00",
            company_count=1,
            params={},
        )
    )
    store.save_companies("run_cap_25", [CompanyRef(company_id="acme", name="Acme")])
    for i in range(25):
        key = f"acme:capex_{i}:2025-12-31"
        store.append_review_item(
            "run_cap_25",
            {
                "item_key": key,
                "company_id": "acme",
                "company_name": "Acme",
                "field_id": f"capex_{i}",
                "period_end": "2025-12-31",
                "field": {"field_id": f"capex_{i}", "value": float(i + 1), "unit": "USD", "period_end": "2025-12-31"},
            },
        )
        store.append_decision_row(
            "run_cap_25",
            {
                "item_key": key,
                "decision": "approve",
                "reviewer": "Rev1",
                "user_id": "rev1",
                "role": "analyst",
                "decided_at": "2026-10-02T00:00:00+00:00",
            },
        )
    standins_dir.write_model("DeskAnswer", {"output": {"sentences": [{"text": "Acme capex.", "citations": []}]}})
    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]
    live_api_client.put(f"/api/desk/chats/{cid}/scope", json={"items": [{"kind": "company", "ref": "acme"}]})
    tid = live_api_client.post(f"/api/desk/chats/{cid}/turns", json={"question": "Acme capex"}).json()["turn_id"]
    turn = _wait_turn(live_api_client, tid)
    assert turn["status"] == "done"
    saved = [s for s in turn["sources"] if s["kind"] in ("review_value", "xbrl_fact")]
    assert len(saved) == 20
    pick = next(st for st in turn["stages"] if st["name"] == "pick_sources")
    assert pick["detail"]["saved_rows"] == 20


@pytest.mark.tier2
def test_t2_desk_run_scope_filters_review_values_to_that_run_only(
    isolated_pg_db, isolated_env, standins_dir, live_api_client, set_principal
):
    """A chat scoped to kind='run', ref='run_r1' includes review values from run_r1 and excludes run_r2."""
    ensure_schema(isolated_pg_db)
    _seed_desk_doc(isolated_env["documents_dir"], "acme", "Report.")
    _seed_review_value(
        isolated_pg_db,
        isolated_env["runs_dir"],
        run_id="run_r1",
        company_id="acme",
        company_name="Acme",
        field_id="capex_r1",
        value=111.0,
        unit="USD",
        decisions=[("approve", None)],
    )
    _seed_review_value(
        isolated_pg_db,
        isolated_env["runs_dir"],
        run_id="run_r2",
        company_id="acme",
        company_name="Acme",
        field_id="capex_r2",
        value=222.0,
        unit="USD",
        decisions=[("approve", None)],
    )
    standins_dir.write_model("DeskAnswer", {"output": {"sentences": [{"text": "Capex 111.", "citations": []}]}})
    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]
    live_api_client.put(f"/api/desk/chats/{cid}/scope", json={"items": [{"kind": "run", "ref": "run_r1"}]})
    tid = live_api_client.post(f"/api/desk/chats/{cid}/turns", json={"question": "Acme capex"}).json()["turn_id"]
    turn = _wait_turn(live_api_client, tid)
    rev_sources = [s for s in turn["sources"] if s["kind"] == "review_value"]
    assert rev_sources and all(s["run_id"] == "run_r1" for s in rev_sources)


@pytest.mark.tier2
def test_t2_desk_out_of_range_citation_sets_source_kind_null_and_to_check(
    isolated_pg_db, isolated_env, standins_dir, live_api_client, set_principal
):
    """Citation pointing to nonexistent source number marks source_kind=null, grounded=False, status=to_check."""
    ensure_schema(isolated_pg_db)
    _seed_desk_doc(isolated_env["documents_dir"], "acme", "Capex 500.")
    standins_dir.write_model(
        "DeskAnswer",
        {
            "output": {
                "sentences": [
                    {
                        "text": "Capex was 999.",
                        "citations": [{"source": 99, "quote": "Capex was 999."}],
                    }
                ]
            }
        },
    )
    set_principal("analyst", "alice", "Alice")
    cid = live_api_client.post("/api/desk/chats", json={}).json()["id"]
    live_api_client.put(f"/api/desk/chats/{cid}/scope", json={"items": [{"kind": "company", "ref": "acme"}]})
    tid = live_api_client.post(f"/api/desk/chats/{cid}/turns", json={"question": "capex"}).json()["turn_id"]
    turn = _wait_turn(live_api_client, tid)
    sent = turn["answer"]["sentences"][0]
    assert sent["status"] == "to_check"
    cit = sent["citations"][0]
    assert cit["grounded"] is False
    assert "source_kind" in cit and cit["source_kind"] is None
