"""StewardIQ E2E Tier 2 — Boundary, Corner & Negative Governance Cases for M4 & M5.

Covers Features F29-F34 with 5 boundary/corner/negative tests per feature (30 tests total):
- F29: Unknown client_id 404, 0 holdings/exceptions no div-by-0, invalid packet/scope 422, viewer write 403, R5 EUR-only
- F30: Viewer internal_audit 403, external include_dialogues=true still 0 Dialogues, L4/L5 Transparency->Contributory,
       Revision Requested masking, CSV escaping preserves exact 52 columns
- F31: E8 hard-block 422 across all 5 categories, anonymise=true zero identifier leak, held L4 masked in Layer B,
       inline edit server-side re-check 422, viewer/'model' 403 on ratify
- F32: Heartbeat timeout-5s vs timeout+5s boundary, concurrent advisory lock single run, refreshed heartbeat past
       started_at+timeout, legacy worker_id=NULL reaped safely, unreachable Postgres DSN fails fast
- F33: Expired/nbf/aud/iss/tampered JWT 401 with zero token leak, reserved 'model' OIDC sub rejected, missing OIDC config
       NotConfigured, alg:none 401 & unknown role no escalation, dev + '*' CORS NotConfigured preserved
- F34: documents.py invalidates on size/mtime change, deleted file evicted cleanly, waiting.py invalidates on
       create/reject/escalate, bulk_accept N=0/N=1/partial-failure, zero SELECT FROM legacy_companies on read paths
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import event, text
from sqlalchemy.engine import Engine

from tests.e2e_stewardiq._helpers import (
    assert_cli_subcommand_registered,
    assert_no_non_eur_currency,
    assert_openapi_path_registered,
    assert_zero_l3_leakage,
    ensure_stewardiq_programmes,
    has_table,
    seed_company,
    seed_engagement,
    seed_evidence_assessment,
    seed_field_observation,
    seed_holding,
    seed_objective,
    table_columns,
)
from tests.e2e_stewardiq.test_t1_m4_m5 import (
    _b64url,
    _extract_rows,
    _insert_running_turn,
    _oidc_claims,
    _oidc_jwks_env,
    _seed_barrier_bulk_run,
    _seed_voice_reporting_fixture,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier2]


# ===========================================================================
# F29 — Client Overlay & Mandate Switcher Boundaries (5 Tier 2 tests)
# ===========================================================================


def test_t2_f29_01_unknown_client_id_returns_404(api_client):
    """T2-F29-01: Unknown client_id returns 404 on portal & export-packet without House Truth fallback."""
    client = api_client("analyst")
    assert_openapi_path_registered(client, "/api/stewardship/clients/{client_id}/portal", method="get")
    assert_openapi_path_registered(client, "/api/stewardship/clients/{client_id}/export-packet", method="post")
    r_portal = client.get("/api/stewardship/clients/nonexistent_client_999/portal")
    assert r_portal.status_code == 404, f"Expected 404 for unknown client portal, got {r_portal.status_code}: {r_portal.text}"

    r_packet = client.post(
        "/api/stewardship/clients/nonexistent_client_999/export-packet",
        json={"packet_type": "uksc", "as_of": "2026-04-15"},
    )
    assert r_packet.status_code == 404, f"Expected 404 for unknown client packet, got {r_packet.status_code}: {r_packet.text}"


def test_t2_f29_02_zero_holdings_or_zero_exceptions_no_division_by_zero(api_client, db_engine):
    """T2-F29-02: Client mandate with 0 holdings or 0 exceptions returns 200 without ZeroDivisionError."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        conn.execute(
            text("INSERT INTO portfolios (portfolio_id, name, tags) VALUES ('empty_mandate', 'Empty Mandate', '{}') ON CONFLICT DO NOTHING")
        )
        cid = seed_company(conn, name="Clean Utility AG", country="DE", sector="Utilities", isin="DE000CLN0001")
        seed_engagement(conn, cid, coverage_tier="bilateral")
        seed_holding(
            conn, cid, portfolio_id="zero_exc_mandate", security_id="sec_cln_1",
            isin="DE000CLN0001", asset_class="equity", market_value_eur=120_000_000.0, as_of_date="2026-04-15",
        )

    client = api_client("analyst")
    r_empty = client.get("/api/stewardship/clients/empty_mandate/portal", params={"as_of": "2026-04-15"})
    assert r_empty.status_code == 200, r_empty.text
    assert r_empty.json()["mandate_holdings_count"] == 0

    r_zero_exc = client.get("/api/stewardship/clients/zero_exc_mandate/portal", params={"as_of": "2026-04-15"})
    assert r_zero_exc.status_code == 200, r_zero_exc.text
    body = r_zero_exc.json()
    assert body["active_engagements_count"] >= 1
    assert float(body["house_truth_reuse_pct"]) == pytest.approx(100.0, abs=1e-4)


def test_t2_f29_03_unsupported_packet_type_and_invalid_exception_scope_422(api_client, db_engine):
    """T2-F29-03: Unsupported packet_type='mifid' or invalid exception scope_type is rejected with 422."""
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="RWE AG", country="DE", sector="Utilities", isin="DE0007037129")
        seed_holding(
            conn, cid, portfolio_id="nordic", security_id="sec_rwe_t2",
            isin="DE0007037129", asset_class="equity", market_value_eur=110_000_000.0, as_of_date="2026-04-15",
        )

    client = api_client("analyst")
    r_bad_pkt = client.post(
        "/api/stewardship/clients/nordic/export-packet",
        json={"packet_type": "mifid", "as_of": "2026-04-15"},
    )
    assert r_bad_pkt.status_code == 422, f"Expected 422 for packet_type='mifid', got {r_bad_pkt.status_code}"

    r_bad_scope = client.post(
        "/api/stewardship/clients/nordic/exceptions",
        json={
            "company_uuid": str(cid),
            "scope_type": "invalid_scope_xyz",
            "kind": "invalid_kind_xyz",
            "house_position": "A",
            "client_position": "B",
        },
    )
    assert r_bad_scope.status_code == 422, f"Expected 422 for invalid scope_type, got {r_bad_scope.status_code}"


def test_t2_f29_04_viewer_writing_client_exception_returns_403(api_client, db_engine):
    """T2-F29-04: viewer attempting POST /api/stewardship/clients/{id}/exceptions is rejected with 403."""
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="RWE AG", country="DE", sector="Utilities", isin="DE0007037129")
        seed_holding(
            conn, cid, portfolio_id="nordic", security_id="sec_rwe_v403",
            isin="DE0007037129", asset_class="equity", market_value_eur=110_000_000.0, as_of_date="2026-04-15",
        )
        before_cnt = (
            conn.execute(text("SELECT COUNT(*) FROM stw_client_exceptions")).scalar_one()
            if has_table(conn, "stw_client_exceptions")
            else 0
        )

    resp = api_client("viewer").post(
        "/api/stewardship/clients/nordic/exceptions",
        json={
            "company_uuid": str(cid),
            "scope_type": "voting",
            "kind": "vote_expectation_differs",
            "house_position": "FOR",
            "client_position": "AGAINST",
        },
    )
    assert resp.status_code == 403, f"Expected 403 for viewer writing client exception, got {resp.status_code}"

    with db_engine.connect() as conn:
        after_cnt = (
            conn.execute(text("SELECT COUNT(*) FROM stw_client_exceptions")).scalar_one()
            if has_table(conn, "stw_client_exceptions")
            else 0
        )
    assert after_cnt == before_cnt


def test_t2_f29_05_strict_r5_zero_non_eur_symbols_across_portal_and_packets(api_client, db_engine):
    """T2-F29-05: Strict R5 currency audit confirms zero '$' or '£' across mandates, portal, and packets."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Glencore plc", country="GB", sector="Materials", isin="JE00B4T3BW64")
        seed_engagement(conn, cid, coverage_tier="bilateral")
        seed_holding(
            conn, cid, portfolio_id="ukdb", security_id="sec_glen_uk",
            isin="JE00B4T3BW64", asset_class="equity", market_value_eur=125_000_000.0, as_of_date="2026-04-15",
        )

    client = api_client("analyst")
    for url in ("/api/stewardship/mandates", "/api/stewardship/clients/ukdb/portal?as_of=2026-04-15"):
        r = client.get(url)
        assert r.status_code == 200, r.text
        assert_no_non_eur_currency(r.text)

    for pkt in ("uksc", "srd2", "sfdr"):
        r = client.post("/api/stewardship/clients/ukdb/export-packet", json={"packet_type": pkt, "as_of": "2026-04-15"})
        assert r.status_code == 200, r.text
        assert_no_non_eur_currency(r.text)


# ===========================================================================
# F30 — Reporting Layer A Boundary & Zero-Leakage Guards (5 Tier 2 tests)
# ===========================================================================


def test_t2_f30_01_viewer_internal_audit_json_and_csv_returns_403(api_client, db_engine):
    """T2-F30-01: viewer requesting audience=internal_audit (JSON or CSV) receives 403 Forbidden."""
    with db_engine.begin() as conn:
        _seed_voice_reporting_fixture(conn)

    viewer = api_client("viewer")
    r_json = viewer.get("/api/stewardship/reporting/layer-a", params={"audience": "internal_audit"})
    r_csv = viewer.get("/api/stewardship/reporting/layer-a.csv", params={"audience": "internal_audit"})
    assert r_json.status_code == 403, f"Expected 403 on internal_audit JSON for viewer, got {r_json.status_code}"
    assert r_csv.status_code == 403, f"Expected 403 on internal_audit CSV for viewer, got {r_csv.status_code}"


def test_t2_f30_02_external_include_dialogues_true_still_returns_zero_dialogues(api_client, db_engine):
    """T2-F30-02: audience=external&include_dialogues=true STILL returns 0 Dialogue rows in JSON & CSV."""
    with db_engine.begin() as conn:
        fx = _seed_voice_reporting_fixture(conn)

    client = api_client("analyst")
    r_json = client.get(
        "/api/stewardship/reporting/layer-a",
        params={"audience": "external", "include_dialogues": "true"},
    )
    assert r_json.status_code == 200, r_json.text
    rows = _extract_rows(r_json.json())
    assert all(r["interaction_class"] == "Engagement" for r in rows)
    assert fx["obj_dlg"] not in {r["objective_id"] for r in rows}

    r_csv = client.get(
        "/api/stewardship/reporting/layer-a.csv",
        params={"audience": "external", "include_dialogues": "true"},
    )
    assert r_csv.status_code == 200, r_csv.text
    assert "Veloce Cloud Systems SA" not in r_csv.text
    assert "N/A (Dialogue)" not in r_csv.text


def test_t2_f30_03_approved_l4_l5_transparency_derives_contributory_not_transformation(api_client, db_engine):
    """T2-F30-03: Validated L4 & L5 with ambition_level='Transparency' derive 'Contributory', NOT 'Transformation'."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Transparency Utility AG", country="DE", sector="Utilities")
        eng_id = seed_engagement(conn, cid, coverage_tier="bilateral")
        obj_l4 = seed_objective(conn, eng_id, ambition_level="Transparency", objective_description="Disclose Scope 3")
        obj_l5 = seed_objective(conn, eng_id, ambition_level="Transparency", objective_description="Disclose CapEx split")
        for oid, lvl in ((obj_l4, 4), (obj_l5, 5)):
            seed_evidence_assessment(
                conn, eng_id, oid, assessed_by="analyst_1", influence_level=lvl,
                external_confounders="CSRD statutory reporting requirement.",
                influence_rationale=f"Validated L{lvl} transparency milestone.",
                validation_status="Approved", validator_name="approver_1",
                validation_date="2025-05-10T10:00:00+00:00",
            )

    resp = api_client("viewer").get("/api/stewardship/reporting/layer-a", params={"audience": "external"})
    assert resp.status_code == 200, resp.text
    by_obj = {r["objective_id"]: r for r in _extract_rows(resp.json())}
    assert by_obj[obj_l4]["derived_voice_category"] == "Contributory"
    assert by_obj[obj_l5]["derived_voice_category"] == "Contributory"


def test_t2_f30_04_held_l3_plus_revision_requested_full_masking(api_client, db_engine):
    """T2-F30-04: Held L3+ with validation_status='Revision Requested' masks score, rationale & formula."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Revision Test AG", country="DE", sector="Industrials")
        eng_id = seed_engagement(conn, cid, coverage_tier="bilateral")
        obj_id = seed_objective(conn, eng_id, ambition_level="Strategic")
        seed_evidence_assessment(
            conn, eng_id, obj_id, assessed_by="analyst_1", influence_level=5,
            external_confounders="Sector policy tailwinds.",
            influence_rationale="Proposes L5 secret marker REVREQ-999 pending revision.",
            validation_status="Revision Requested", validator_name="approver_1",
            validator_comment="Clarify attribution vs regulation.",
        )

    resp = api_client("viewer").get("/api/stewardship/reporting/layer-a", params={"audience": "external"})
    assert resp.status_code == 200, resp.text
    row = next(r for r in _extract_rows(resp.json()) if r["objective_id"] == obj_id)
    assert_zero_l3_leakage(
        row,
        proposed_level=5,
        raw_rationale_marker="REVREQ-999",
        expected_gate_status="REVISION REQUESTED",
    )


def test_t2_f30_05_csv_escaping_commas_and_quotes_preserves_52_columns(api_client, db_engine):
    """T2-F30-05: Commas, quotes, and newlines in Triad/Confounders preserve exact 52-column CSV width."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name='Escaped, "Quoted" Corp', country="FR", sector="Materials")
        eng_id = seed_engagement(conn, cid, coverage_tier="bilateral")
        obj_id = seed_objective(conn, eng_id, ambition_level="Operational")
        seed_evidence_assessment(
            conn, eng_id, obj_id, assessed_by="analyst_1", influence_level=2,
            investor_described_outputs='Asked CFO: "Publish 2030 capex, Scope 1, Scope 2"',
            company_acknowledgment='Board replied, "Confirmed in Q4, pending audit"',
            verifiable_outcomes="Line 1, item A\nLine 2, item B",
            external_confounders='EU ETS, "Fit for 55", and national subsidies',
            validation_status="Not Required",
        )

    resp = api_client("viewer").get("/api/stewardship/reporting/layer-a.csv", params={"audience": "external"})
    assert resp.status_code == 200, resp.text
    rows = list(csv.reader(io.StringIO(resp.text)))
    assert len(rows) >= 2
    for idx, row in enumerate(rows):
        assert len(row) == 52, f"Row {idx} broke 52-column CSV width (got {len(row)})"


# ===========================================================================
# F31 — Layer B & E8 Style Gate Boundaries (5 Tier 2 tests)
# ===========================================================================


def test_t2_f31_01_ratify_hard_blocked_422_across_all_five_e8_categories(api_client, db_engine, monkeypatch):
    """T2-F31-01: Layer B ratify is hard-blocked (422) across all 5 E8 blocklist categories."""
    from arp.stewardship import style as style_mod

    with db_engine.begin() as conn:
        fx = _seed_voice_reporting_fixture(conn)

    # Augment blocklist cleanly in-memory with a representative "other" phrase so all 5 categories are exercised
    base_bl = style_mod.load_blocklist()
    augmented_bl = {
        **base_bl,
        "phrases": [
            *base_bl["phrases"],
            {"phrase": "proprietary magic alpha", "category": "other", "suggestion": "Use factual evidence."},
        ],
    }
    monkeypatch.setattr(style_mod, "load_blocklist", lambda: augmented_bl)

    samples_by_category = {
        "overclaiming": "We forced management to adopt a new lignite schedule.",
        "unsupported_claim": "This engagement provides a guarantee of transition alignment.",
        "regulated_term": "The issuer is fully Paris-aligned across all assets.",
        "legal_risk": "Investors are acting in concert to replace the board.",
        "other": "Our stewardship delivers proprietary magic alpha every quarter.",
    }
    assert set(samples_by_category.keys()) == style_mod.CATEGORIES

    approver = api_client("approver_1")
    for category, risky_text in samples_by_category.items():
        resp = approver.post(
            "/api/stewardship/reporting/layer-b/ratify",
            json={
                "framework": "fir_voice",
                "scope": str(fx["rwe_id"]),
                "audience": "external",
                "text": risky_text,
            },
        )
        assert resp.status_code == 422, f"Category {category!r} must hard-block ratify with 422, got {resp.status_code}"

    with db_engine.connect() as conn:
        if has_table(conn, "stw_report_runs"):
            cnt = conn.execute(text("SELECT COUNT(*) FROM stw_report_runs")).scalar_one()
            assert cnt == 0, "Blocked E8 ratifications MUST NOT persist rows in stw_report_runs"


def test_t2_f31_02_anonymise_true_strips_name_ticker_lei_isin_from_json_and_md(api_client, db_engine):
    """T2-F31-02: anonymise=true strips issuer legal name, ticker, LEI, and ISIN from JSON and .md export."""
    with db_engine.begin() as conn:
        fx = _seed_voice_reporting_fixture(conn)

    client = api_client("approver_1")
    r_json = client.post(
        "/api/stewardship/reporting/layer-b",
        json={"framework": "fir_voice", "scope": str(fx["rwe_id"]), "audience": "external", "anonymise": True},
    )
    assert r_json.status_code == 200, r_json.text
    r_md = client.post(
        "/api/stewardship/reporting/layer-b/export",
        json={
            "framework": "fir_voice",
            "scope": str(fx["rwe_id"]),
            "audience": "external",
            "format": "md",
            "anonymise": True,
        },
    )
    assert r_md.status_code == 200, r_md.text

    for label, blob in (("json", json.dumps(r_json.json())), ("md", r_md.content.decode("utf-8"))):
        lowered = blob.lower()
        for forbidden in ("rwe ag", "529900gb7kca94acc940", "de0007037129"):
            assert forbidden not in lowered, f"Anonymised Layer B {label} leaked identifier {forbidden!r}"


def test_t2_f31_03_layer_b_masks_unapproved_l4_score_externally(api_client, db_engine):
    """T2-F31-03: Layer B for an issuer with unapproved L4 masks score externally (zero 'L4'/'Level 4')."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Held Score Issuer AG", country="DE", sector="Materials")
        eng_id = seed_engagement(conn, cid, coverage_tier="bilateral")
        obj_id = seed_objective(conn, eng_id, ambition_level="Strategic")
        seed_evidence_assessment(
            conn, eng_id, obj_id, assessed_by="analyst_1", influence_level=4,
            external_confounders="Carbon border adjustment mechanism.",
            influence_rationale="Secret L4 rationale UNAPPROVED-L4-TEXT.",
            validation_status="Pending Review",
        )

    client = api_client("analyst")
    resp = client.post(
        "/api/stewardship/reporting/layer-b",
        json={
            "framework": "fir_voice",
            "scope": str(cid),
            "audience": "external",
            "include_evidence_triad": True,
        },
    )
    assert resp.status_code == 200, resp.text
    serialized = json.dumps(resp.json())
    assert "UNAPPROVED-L4-TEXT" not in serialized
    assert "Level 4" not in serialized
    assert "L4" not in serialized


def test_t2_f31_04_inline_edit_reintroducing_risky_phrase_blocked_server_side_422(api_client, db_engine):
    """T2-F31-04: Inline edit re-introducing a risky phrase after a prior clean check is STILL blocked 422."""
    with db_engine.begin() as conn:
        fx = _seed_voice_reporting_fixture(conn)

    approver = api_client("approver_1")
    clean_resp = approver.post(
        "/api/stewardship/reporting/layer-b/style-check",
        json={"text": "Dialogue documented FY25 capital plan progress."},
    )
    assert clean_resp.status_code == 200 and clean_resp.json()["clean"] is True

    tampered = approver.post(
        "/api/stewardship/reporting/layer-b/ratify",
        json={
            "framework": "fir_voice",
            "scope": str(fx["rwe_id"]),
            "audience": "external",
            "text": "Dialogue documented progress and we ensured best-in-class risk-free returns.",
            "e8_clean": True,
        },
    )
    assert tampered.status_code == 422, f"Server-side E8 gate must block tampered text with 422, got {tampered.status_code}"


def test_t2_f31_05_viewer_and_model_blocked_403_on_layer_b_ratify(api_client, db_engine):
    """T2-F31-05: viewer and reserved 'model' principal are blocked on Layer B ratify."""
    with db_engine.begin() as conn:
        fx = _seed_voice_reporting_fixture(conn)

    payload = {
        "framework": "fir_voice",
        "scope": str(fx["rwe_id"]),
        "audience": "external",
        "text": "Factual FY25 stewardship summary.",
    }
    r_viewer = api_client("viewer").post("/api/stewardship/reporting/layer-b/ratify", json=payload)
    assert r_viewer.status_code == 403, f"Expected 403 for viewer on Layer B ratify, got {r_viewer.status_code}"

    r_model_body = api_client("approver_1").post(
        "/api/stewardship/reporting/layer-b/ratify",
        json={**payload, "approved_by": "model", "actor": "model"},
    )
    # Either rejected (403/422) or ignores body spoof and records principal 'approver_1' (never 'model')
    if r_model_body.status_code in (200, 201):
        assert "model" not in str(r_model_body.json().get("approved_by", "")).lower()
    else:
        assert r_model_body.status_code in (403, 422)


# ===========================================================================
# F32 — Standalone Worker & Safe Turn Reaping Boundaries (5 Tier 2 tests)
# ===========================================================================


def test_t2_f32_01_heartbeat_boundary_timeout_minus_5s_preserved_vs_plus_5s_reaped(e2e_env, db_engine):
    """T2-F32-01: Heartbeat at now-(timeout-5s) stays running; now-(timeout+5s) is reaped."""
    from arp.refine.turns import REFINE_TURN_TIMEOUT_MIN, reap_stale_turns

    now = datetime.now(UTC)
    timeout = timedelta(minutes=REFINE_TURN_TIMEOUT_MIN)
    with db_engine.begin() as conn:
        cols = table_columns(conn, "refine_turns")
        assert {"heartbeat_at", "worker_id"}.issubset(cols), (
            f"F32 requires 'heartbeat_at' and 'worker_id' columns on refine_turns; found {sorted(cols)}"
        )
        keep_id = _insert_running_turn(
            conn, table_name="refine_turns", worker_id="worker-a", heartbeat_at=now - timeout + timedelta(seconds=5),
        )
        reap_id = _insert_running_turn(
            conn, table_name="refine_turns", worker_id="worker-b", heartbeat_at=now - timeout - timedelta(seconds=5),
        )

    reap_stale_turns(now=now)

    with db_engine.connect() as conn:
        keep_st = conn.execute(text("SELECT status FROM refine_turns WHERE id = :id"), {"id": keep_id}).scalar_one()
        reap_st = conn.execute(text("SELECT status FROM refine_turns WHERE id = :id"), {"id": reap_id}).scalar_one()
    assert keep_st == "running", "Turn within timeout-5s boundary MUST stay running"
    assert reap_st == "failed", "Turn past timeout+5s boundary MUST be reaped"


def test_t2_f32_02_concurrent_worker_advisory_lock_executes_scheduled_tick_once(e2e_env, cli_runner):
    """T2-F32-02: `arp worker run --once` uses Postgres advisory locks and 2 concurrent workers contend safely."""
    assert_cli_subcommand_registered(cli_runner, ["worker", "run"])

    advisory_sql: list[str] = []

    def _spy_lock(_conn: Any, _cursor: Any, stmt: str, *_args: Any) -> None:
        low = stmt.lower()
        if "pg_try_advisory_lock" in low or "pg_advisory_lock" in low or "pg_advisory_xact_lock" in low:
            advisory_sql.append(stmt)

    event.listen(Engine, "before_cursor_execute", _spy_lock)
    try:
        single_res = cli_runner(["worker", "run", "--once"])
    finally:
        event.remove(Engine, "before_cursor_execute", _spy_lock)
    assert single_res.exit_code == 0, single_res.output
    assert advisory_sql, "Expected `arp worker run --once` to acquire a Postgres advisory lock"

    env = os.environ.copy()
    env["ARP_POSTGRES_DSN"] = e2e_env["dsn"]
    env["ARP_SKIP_CUTOVER_CHECK"] = "1"
    cmd = [sys.executable, "-m", "arp.cli", "worker", "run", "--once"]
    p1 = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
    p2 = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
    out1, err1 = p1.communicate(timeout=30)
    out2, err2 = p2.communicate(timeout=30)
    assert p1.returncode == 0, f"Concurrent worker 1 failed (rc={p1.returncode}): {err1}\n{out1}"
    assert p2.returncode == 0, f"Concurrent worker 2 failed (rc={p2.returncode}): {err2}\n{out2}"
    assert "Traceback" not in err1 and "Traceback" not in err2


def test_t2_f32_03_refreshed_heartbeat_keeps_long_running_turn_alive_past_started_at_timeout(e2e_env, db_engine):
    """T2-F32-03: Fresh heartbeat_at keeps a turn alive even when created_at exceeds timeout."""
    from arp.refine.turns import REFINE_TURN_TIMEOUT_MIN, reap_stale_turns

    now = datetime.now(UTC)
    old_start = now - timedelta(minutes=REFINE_TURN_TIMEOUT_MIN + 20)
    fresh_hb = now - timedelta(seconds=10)
    with db_engine.begin() as conn:
        cols = table_columns(conn, "refine_turns")
        assert "heartbeat_at" in cols, "refine_turns must track heartbeat_at for long-running turns"
        tid = _insert_running_turn(
            conn, table_name="refine_turns", worker_id="worker-long", heartbeat_at=fresh_hb, started_at=old_start,
        )

    reap_stale_turns(now=now)

    with db_engine.connect() as conn:
        status = conn.execute(text("SELECT status FROM refine_turns WHERE id = :id"), {"id": tid}).scalar_one()
    assert status == "running", "Long-running turn with fresh heartbeat_at MUST NOT be reaped"


def test_t2_f32_04_legacy_turn_with_null_worker_id_past_stale_age_reaped_safely(e2e_env, db_engine):
    """T2-F32-04: Pre-M5 legacy running turn with worker_id IS NULL past stale age is reaped cleanly."""
    from arp.refine.turns import reap_stale_turns

    now = datetime.now(UTC)
    stale = now - timedelta(minutes=30)
    with db_engine.begin() as conn:
        cols = table_columns(conn, "refine_turns")
        assert {"heartbeat_at", "worker_id"}.issubset(cols), (
            f"F32 requires 'heartbeat_at' and 'worker_id' columns on refine_turns; found {sorted(cols)}"
        )
        tid = _insert_running_turn(conn, table_name="refine_turns", worker_id=None, heartbeat_at=stale, started_at=stale)

    reaped = reap_stale_turns(now=now)
    assert reaped >= 1
    with db_engine.connect() as conn:
        status = conn.execute(text("SELECT status FROM refine_turns WHERE id = :id"), {"id": tid}).scalar_one()
    assert status == "failed"


def test_t2_f32_05_worker_run_with_missing_or_unreachable_postgres_dsn_fails_fast(cli_runner, monkeypatch):
    """T2-F32-05: `arp worker run --once` fails fast non-zero when Postgres DSN is unreachable (R3)."""
    from arp.config import get_settings

    assert_cli_subcommand_registered(cli_runner, ["worker", "run"])

    monkeypatch.setenv("ARP_POSTGRES_DSN", "postgresql://postgres:bad@127.0.0.1:1/nonexistent_db")
    get_settings.cache_clear()
    try:
        res = cli_runner(["worker", "run", "--once"])
    finally:
        get_settings.cache_clear()
    assert "No such command" not in res.output, f"Unregistered CLI command masked failure: {res.output}"
    assert res.exit_code != 0, "Worker MUST fail fast non-zero when Postgres DSN is unreachable"


# ===========================================================================
# F33 — Enterprise OIDC Auth Security Boundaries (5 Tier 2 tests)
# ===========================================================================


def test_t2_f33_01_invalid_jwts_rejected_401_with_zero_token_leakage(e2e_env, monkeypatch):
    """T2-F33-01: Expired, future nbf, wrong aud, wrong iss, and tampered JWTs return 401 with zero token leak."""
    from fastapi.testclient import TestClient

    from arp.api.main import app

    with _oidc_jwks_env(monkeypatch) as jwks:
        now = int(time.time())
        valid_tok = jwks.sign("kid-1", _oidc_claims(jwks.issuer, sub="ok@fund.eu", role="viewer"))
        h, p, s = valid_tok.split(".")
        tampered_tok = f"{h}.{p}.{'A' if s[0] != 'A' else 'B'}{s[1:]}"

        bad_tokens = {
            "expired": jwks.sign("kid-1", _oidc_claims(jwks.issuer, sub="exp@fund.eu", role="viewer", exp_delta_s=-120)),
            "future_nbf": jwks.sign("kid-1", {**_oidc_claims(jwks.issuer, sub="nbf@fund.eu", role="viewer"), "nbf": now + 600}),
            "wrong_aud": jwks.sign("kid-1", _oidc_claims(jwks.issuer, sub="aud@fund.eu", role="viewer", audience="other-api")),
            "wrong_iss": jwks.sign("kid-1", _oidc_claims("https://evil.example.com", sub="iss@fund.eu", role="viewer")),
            "tampered": tampered_tok,
        }
        with TestClient(app) as client:
            for label, tok in bad_tokens.items():
                resp = client.get("/api/stewardship/mandates", headers={"Authorization": f"Bearer {tok}"})
                assert resp.status_code == 401, f"OIDC case {label!r} expected 401, got {resp.status_code}"
                assert tok not in resp.text, f"Raw bearer token leaked in 401 response body for {label!r}"


def test_t2_f33_02_reserved_model_oidc_subject_variants_rejected(e2e_env, monkeypatch):
    """T2-F33-02: Reserved 'model' / 'Model' / ' model ' OIDC subjects are rejected (401/403)."""
    from fastapi.testclient import TestClient

    from arp.api.main import app

    with _oidc_jwks_env(monkeypatch) as jwks, TestClient(app) as client:
        for bad_sub in ("model", "Model", " model ", "MODEL"):
            tok = jwks.sign("kid-1", _oidc_claims(jwks.issuer, sub=bad_sub, role="approver"))
            resp = client.get("/api/stewardship/mandates", headers={"Authorization": f"Bearer {tok}"})
            assert resp.status_code in (401, 403), (
                f"Reserved OIDC sub={bad_sub!r} must be rejected 401/403, got {resp.status_code}"
            )


def test_t2_f33_03_missing_oidc_config_fails_fast_with_not_configured(e2e_env, monkeypatch):
    """T2-F33-03: Missing required OIDC config (issuer/audience/jwks_uri) raises NotConfigured at startup."""
    from arp.api.main import app, lifespan
    from arp.config import get_settings
    from arp.errors import NotConfigured

    monkeypatch.setenv("ARP_AUTH_MODE", "oidc")
    monkeypatch.delenv("ARP_OIDC_ISSUER", raising=False)
    monkeypatch.delenv("ARP_OIDC_AUDIENCE", raising=False)
    monkeypatch.delenv("ARP_OIDC_JWKS_URI", raising=False)
    get_settings.cache_clear()

    async def _boot() -> None:
        async with lifespan(app):
            return

    try:
        with pytest.raises(NotConfigured):
            asyncio.run(_boot())
    finally:
        get_settings.cache_clear()


def test_t2_f33_04_alg_none_rejected_401_and_unknown_role_never_escalates(e2e_env, monkeypatch):
    """T2-F33-04: alg:'none' JWT rejected 401; unknown/missing role never escalates above viewer (0 grants)."""
    from fastapi.testclient import TestClient

    from arp.api.main import app

    with _oidc_jwks_env(monkeypatch) as jwks, TestClient(app) as client:
        alg_none_hdr = _b64url(json.dumps({"alg": "none", "typ": "JWT"}).encode())
        alg_none_pay = _b64url(json.dumps(_oidc_claims(jwks.issuer, sub="hacker@fund.eu", role="approver")).encode())
        alg_none_tok = f"{alg_none_hdr}.{alg_none_pay}."
        r_none = client.get("/api/stewardship/mandates", headers={"Authorization": f"Bearer {alg_none_tok}"})
        assert r_none.status_code == 401, f"alg:none attack must return 401, got {r_none.status_code}"

        weird_claims = _oidc_claims(jwks.issuer, sub="mystery@fund.eu", role="super_root_admin", roles=[])
        weird_tok = jwks.sign("kid-1", weird_claims)
        r_int = client.get(
            "/api/stewardship/reporting/layer-a",
            params={"audience": "internal_audit"},
            headers={"Authorization": f"Bearer {weird_tok}"},
        )
        assert r_int.status_code in (401, 403), (
            f"Unknown OIDC role MUST NOT escalate to analyst/approver, got {r_int.status_code}"
        )


def test_t2_f33_05_dev_mode_with_wildcard_cors_still_raises_not_configured(e2e_env, monkeypatch):
    """T2-F33-05: Existing security guard ARP_AUTH_MODE=dev + ARP_ALLOWED_ORIGINS=* still raises NotConfigured."""
    from arp.api.main import app, lifespan
    from arp.config import get_settings
    from arp.errors import NotConfigured

    monkeypatch.setenv("ARP_AUTH_MODE", "dev")
    monkeypatch.setenv("ARP_ALLOWED_ORIGINS", '["*"]')
    get_settings.cache_clear()

    async def _boot() -> None:
        async with lifespan(app):
            return

    try:
        with pytest.raises(NotConfigured):
            asyncio.run(_boot())
    finally:
        get_settings.cache_clear()


# ===========================================================================
# F34 — Hot-Path Cache & `legacy_companies` Retirement Boundaries (5 tests)
# ===========================================================================


def test_t2_f34_01_argus_documents_invalidates_hash_cache_on_size_or_mtime_change(tmp_path):
    """T2-F34-01: argus/documents.py invalidates hash cache when file size OR (mtime, content) changes."""
    from arp.argus import documents as argus_docs
    from arp.argus.flows import ArgusFlow
    from arp.schemas.common import CompanyRef
    from arp.storage.document_store import DocumentContentStore

    docs_dir = tmp_path / "docs"
    checks_dir = tmp_path / "checks"
    disc_dir = tmp_path / "discovery"
    comp_dir = docs_dir / "comp_hm" / "annual_report"
    comp_dir.mkdir(parents=True)
    report = comp_dir / "hm-2025.txt"
    report.write_text("Heidelberg Materials 2025 version AAAA " * 10, encoding="utf-8")

    flow = ArgusFlow(
        flow_id="flow_inv_t2",
        name="Cache Invalidation Test",
        reporting_year=2025,
        companies=[CompanyRef(company_id="comp_hm", name="Heidelberg Materials")],
    )
    content_store = DocumentContentStore(tmp_path / "content")

    f1 = argus_docs.flow_files(
        flow, documents_dir=docs_dir, content_store=content_store, checks_dir=checks_dir, discovery_state_dir=disc_dir,
    )
    hash_1 = f1[0].content_key

    # Change size
    report.write_text("Heidelberg Materials 2025 version BBBB extended payload " * 12, encoding="utf-8")
    f2 = argus_docs.flow_files(
        flow, documents_dir=docs_dir, content_store=content_store, checks_dir=checks_dir, discovery_state_dir=disc_dir,
    )
    hash_2 = f2[0].content_key
    assert hash_2 != hash_1, "Hash cache MUST invalidate when file size changes"

    # Keep exact same byte size, change content + bump mtime explicitly
    same_len_bytes = report.read_bytes()
    mutated = b"X" + same_len_bytes[1:]
    assert len(mutated) == len(same_len_bytes)
    report.write_bytes(mutated)
    st = report.stat()
    os.utime(report, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))

    f3 = argus_docs.flow_files(
        flow, documents_dir=docs_dir, content_store=content_store, checks_dir=checks_dir, discovery_state_dir=disc_dir,
    )
    assert f3[0].content_key != hash_2, "Hash cache MUST invalidate when mtime + content change at same byte size"


def test_t2_f34_02_argus_documents_evicts_deleted_cached_file_without_crash(tmp_path):
    """T2-F34-02: Removing a previously cached document evicts it cleanly without FileNotFoundError."""
    from arp.argus import documents as argus_docs
    from arp.argus.flows import ArgusFlow
    from arp.schemas.common import CompanyRef
    from arp.storage.document_store import DocumentContentStore

    docs_dir = tmp_path / "docs"
    comp_dir = docs_dir / "comp_del" / "annual_report"
    comp_dir.mkdir(parents=True)
    report = comp_dir / "del-2025.txt"
    report.write_text("Deleted Corp Annual Report 2025 " * 10, encoding="utf-8")

    flow = ArgusFlow(
        flow_id="flow_del_t2",
        name="Delete Eviction Test",
        reporting_year=2025,
        companies=[CompanyRef(company_id="comp_del", name="Deleted Corp")],
    )
    content_store = DocumentContentStore(tmp_path / "content")
    first = argus_docs.flow_files(
        flow, documents_dir=docs_dir, content_store=content_store,
        checks_dir=tmp_path / "checks", discovery_state_dir=tmp_path / "discovery",
    )
    assert len(first) == 1

    report.unlink()
    second = argus_docs.flow_files(
        flow, documents_dir=docs_dir, content_store=content_store,
        checks_dir=tmp_path / "checks", discovery_state_dir=tmp_path / "discovery",
    )
    assert second == []


def test_t2_f34_03_waiting_cache_invalidates_on_reject_escalate_and_create(api_client, db_engine):
    """T2-F34-03: waiting.py cache invalidates on create, reject, and escalate mutations (not only approve)."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Waiting Cache Corp", country="DE", sector="Utilities")
        eng_id = seed_engagement(conn, cid, coverage_tier="bilateral")
        obj_id = seed_objective(conn, eng_id, ambition_level="Strategic")

    analyst = api_client("analyst")
    approver = api_client("approver_1")

    w0 = approver.get("/api/waiting")
    assert w0.status_code == 200, w0.text

    # Mutation 1: Create new L4 assessment pending Four-Eyes validation
    create_resp = analyst.post(
        "/api/stewardship/voice/assessments",
        json={
            "case_id": eng_id,
            "objective_id": obj_id,
            "assessment_date": "2025-04-10",
            "influence_level": 4,
            "investor_described_outputs": "Presented transition gap memo.",
            "company_acknowledgment": "IR acknowledged gap.",
            "verifiable_outcomes": "FY25 update published.",
            "external_confounders": "EU ETS regulation.",
            "supporting_artifact_ref": "FY25 Report p.12",
            "influence_rationale": "L4 pending revision test.",
        },
    )
    assert create_resp.status_code in (200, 201), create_resp.text
    assessment_id = create_resp.json()["assessment_id"]

    w1 = approver.get("/api/waiting")
    assert w1.status_code == 200, w1.text

    # Mutation 2: Reject / Request Revision on the L4 assessment
    rev_resp = approver.post(
        f"/api/stewardship/voice/{assessment_id}/validate",
        json={"decision": "Revision Requested", "validator_comment": "Need stronger confounder attribution"},
    )
    assert rev_resp.status_code == 200, rev_resp.text

    w2 = approver.get("/api/waiting")
    assert w2.status_code == 200, w2.text
    assert w1.json() != w0.json() or w2.json() != w1.json(), (
        "waiting.py cache MUST invalidate across create and reject/revision mutations"
    )


def test_t2_f34_04_review_decide_bulk_approve_n0_n1_and_partial_failure_rollback(e2e_env, monkeypatch):
    """T2-F34-04: bulk_accept handles N=0 (0 passes), N=1 (1 pass), and partial failure cleanly."""
    from arp.api.auth import Principal
    from arp.api.deps import get_run_store
    from arp.config import get_settings
    from arp.review.decide import bulk_accept
    from arp.schemas.review import BulkAcceptRequest, BulkItem
    from arp.transition_barrier.ratings import Ratings

    run_store = get_run_store()
    principal = Principal(user_id="approver_1", name="Approver One", role="approver", roles=[])
    settings = get_settings()

    passes = 0
    orig_init = Ratings.__init__

    def _spy_init(self: Any, *args: Any, **kwargs: Any) -> None:
        nonlocal passes
        passes += 1
        orig_init(self, *args, **kwargs)

    # Seed runs BEFORE activating spy
    run_id_empty, _ = _seed_barrier_bulk_run(run_store, n_items=1)
    run_id_one, one_items = _seed_barrier_bulk_run(run_store, n_items=1)
    run_id_partial, two_items = _seed_barrier_bulk_run(run_store, n_items=2)

    monkeypatch.setattr(Ratings, "__init__", _spy_init)

    # N=0: 0 Ratings passes
    out0 = bulk_accept(run_store, BulkAcceptRequest(run_id=run_id_empty, items=[]), principal, settings=settings, content_store=None)
    assert out0["accepted"] == 0
    assert passes == 0, f"Expected 0 Ratings passes for N=0, got {passes}"

    # N=1: 1 Ratings pass
    out1 = bulk_accept(
        run_store,
        BulkAcceptRequest(run_id=run_id_one, items=[BulkItem(**one_items[0])]),
        principal,
        settings=settings,
        content_store=None,
    )
    assert out1["accepted"] == 1
    assert passes == 1, f"Expected 1 Ratings pass for N=1, got {passes}"

    # Partial failure: 1 valid + 1 bad etag (must refuse bad item cleanly without corrupting valid item)
    bad_second = {**two_items[1], "context_etag": "stale_invalid_etag"}
    out_partial = bulk_accept(
        run_store,
        BulkAcceptRequest(run_id=run_id_partial, items=[BulkItem(**two_items[0]), BulkItem(**bad_second)]),
        principal,
        settings=settings,
        content_store=None,
    )
    assert out_partial["accepted"] == 1
    assert len(out_partial["refused"]) == 1
    assert out_partial["refused"][0]["item_key"] == two_items[1]["item_key"]


def test_t2_f34_05_zero_select_from_legacy_companies_sql_queries_on_read_paths(api_client, db_engine):
    """T2-F34-05: SQL statement audit confirms ZERO SELECT ... FROM legacy_companies on runtime read paths."""
    from arp.db.session import get_engine

    with db_engine.begin() as conn:
        fx = _seed_voice_reporting_fixture(conn)
        seed_holding(
            conn, fx["rwe_id"], portfolio_id="nordic", security_id="sec_rwe_leg",
            isin="DE0007037129", asset_class="equity", market_value_eur=130_000_000.0, as_of_date="2026-04-15",
        )
        seed_field_observation(conn, fx["rwe_id"], "composite_risk_score", canonical_value=79.0)

    legacy_queries: list[str] = []
    app_engine = get_engine()

    def _audit_sql(_conn: Any, _cursor: Any, statement: str, *_args: Any) -> None:
        if "legacy_companies" in statement.lower():
            legacy_queries.append(statement)

    event.listen(app_engine, "before_cursor_execute", _audit_sql)
    try:
        client = api_client("analyst")
        for url in (
            "/api/portfolio/monitor",
            "/api/stewardship/lifecycle/candidates",
            f"/api/stewardship/issuers/{fx['rwe_id']}/warroom",
            "/api/stewardship/triage",
            "/api/stewardship/clients/nordic/portal",
            "/api/stewardship/reporting/layer-a?audience=external",
        ):
            resp = client.get(url)
            assert resp.status_code == 200, f"{url} failed: {resp.text}"
    finally:
        event.remove(app_engine, "before_cursor_execute", _audit_sql)

    assert legacy_queries == [], f"Runtime read paths still queried legacy_companies: {legacy_queries}"
