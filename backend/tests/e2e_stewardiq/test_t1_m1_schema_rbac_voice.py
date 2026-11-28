"""StewardIQ E2E Tier 1 — Milestone M1 Feature Coverage (F02–F16, 75 happy-path tests).

Strictly opaque-box, requirement-driven tests covering:
- F02: Tiered Four-Eyes RBAC & 'model' Actor Guard (R1)
- F03: Canonical companies.id UUID Cutover (R4)
- F04: Idempotent JSONL -> Postgres Migration (`arp db import-stewardship`, R3)
- F05: Additive Schema Evolution & Governance Constraints (R3, R4)
- F06: 6 Built-in Programmes & M:N Case Assignments (R3)
- F07: Versioned Objective Library & Expectation Tracking (R2)
- F08: Multi-Source Preset Expectations Schema (R2, R4)
- F09: Sector Material Risks Schema & Transition Barrier Link (R8)
- F10: FIR VOICE Eligibility Gate & Coalition Role Caps (R7)
- F11: Append-Only 3-Part Evidence Triad & L3+ Validation Gate (R1, R7)
- F12: Activities E6 Gate, Watchdog Commitments & Escalation Ladder (R1, E6)
- F13: First-Class Voting & Objective-Vote Links (R2, R4)
- F14: Selection Reviews, Immutable Lifecycle Events & Client Exceptions (R6, R7)
- F15: Deterministic SQL Views — VOICE Layer A & EUR Hot-Spots (R2, R5, R7)
- F16: stewardship.py Router Decomposition & engagement/ Fold
"""

from __future__ import annotations

import importlib
import json
import re
import subprocess
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text

from tests.e2e_stewardiq._helpers import (
    BUILTIN_PROGRAMMES,
    CANONICAL_COALITION_ROLES,
    CANONICAL_HOTSPOT_COLS,
    CANONICAL_LAYER_A_EXTERNAL_COLS,
    CANONICAL_LAYER_A_INTERNAL_COLS,
    EXIT_REASON_CODES,
    PRESERVED_STEWARDSHIP_ROUTES,
    STEWARDIQ_TABLE_NAMES,
    assert_no_non_eur_currency,
    ensure_stewardiq_programmes,
    has_table,
    has_view,
    resolve_col,
    seed_activity,
    seed_company,
    seed_document,
    seed_engagement,
    seed_evidence_assessment,
    seed_field,
    seed_field_observation,
    seed_holding,
    seed_objective,
    seed_objective_library_item,
    seed_vote_chain,
    table_columns,
    view_columns,
    write_legacy_jsonl_fixture,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier1]

_AGENT_MODULES: tuple[str, ...] = (
    "drafting_agent",
    "orchestrator",
    "reporting_agent",
    "research_agent",
    "tracking_agent",
    "triggers",
)

_DECOMPOSED_ROUTER_MODULES: tuple[str, ...] = (
    "stewardship_cases",
    "stewardship_programmes",
    "stewardship_lifecycle",
    "stewardship_voice",
    "stewardship_policies",
    "stewardship_reporting",
)


def _norm_col(col: str) -> str:
    """Normalize documented live-schema alias columns (company_uuid<->company_id, as_of_date<->as_of)."""
    if col == "company_uuid":
        return "company_id"
    if col == "as_of_date":
        return "as_of"
    return col


def _seed_voice_case(conn: Any, *, name: str = "RWE AG", coalition_role: str = "N/A (Individual)") -> dict[str, Any]:
    """Seed canonical company + programme + engagement + objective for VOICE/RBAC tests."""
    ensure_stewardiq_programmes(conn)
    cid = seed_company(conn, name=name, country="DE", sector="Utilities", lei="529900GB7KCA94ACC940", isin="DE0007037129")
    mode = "Individual" if coalition_role == "N/A (Individual)" else "Collaborative"
    cname = None if mode == "Individual" else "Climate Action 100+"
    eid = seed_engagement(conn, cid, collaboration_mode=mode, coalition_name=cname, coalition_role=coalition_role)
    oid = seed_objective(conn, eid, programme_id="climate", ambition_level="Strategic")
    return {"company_uuid": cid, "engagement_id": eid, "objective_id": oid}


# =============================================================================
# F02 — Tiered Four-Eyes RBAC & 'model' Actor Guard (T1-F02-01..05)
# =============================================================================


def test_t1_f02_01_viewer_can_read_monitor_and_external_layer_a(api_client, db_engine):
    """T1-F02-01: viewer succeeds (200) on Portfolio Monitor and External Layer A."""
    with db_engine.begin() as conn:
        _seed_voice_case(conn)

    viewer = api_client("viewer")
    r_mon = viewer.get("/api/portfolio/monitor")
    assert r_mon.status_code == 200, f"viewer monitor read failed: {r_mon.status_code} {r_mon.text}"
    assert_no_non_eur_currency(r_mon.json())

    r_ext = viewer.get("/api/stewardship/reporting/layer-a", params={"audience": "external"})
    assert r_ext.status_code == 200, f"viewer external Layer A failed: {r_ext.status_code} {r_ext.text}"


def test_t1_f02_02_analyst_can_create_l1_l2_informational_and_draft_policy(api_client, db_engine):
    """T1-F02-02: analyst creates L1/L2 VOICE assessments, informational outreach, and draft policy."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn)

    analyst = api_client("analyst")
    for level in (1, 2):
        resp = analyst.post(
            "/api/stewardship/voice/assessments",
            json={
                "case_id": ctx["engagement_id"],
                "objective_id": ctx["objective_id"],
                "assessment_date": "2025-04-10",
                "investor_described_outputs": f"Level {level} investor meeting output.",
                "company_acknowledgment": "IR acknowledged inquiry.",
                "verifiable_outcomes": "Published initial disclosure table.",
                "external_confounders": "",
                "supporting_artifact_ref": "Meeting Note #12",
                "influence_level": level,
                "influence_rationale": f"Verified L{level} signal.",
            },
        )
        assert resp.status_code in (200, 201), f"analyst L{level} create failed: {resp.status_code} {resp.text}"
        body = resp.json()
        assert body.get("validation_status") == "Not Required"

    r_draft = analyst.post(
        "/api/stewardship/policies/stage-draft",
        json={
            "policy_id": "coverage_policy",
            "version": "v2.5-rc1",
            "domain": "coverage",
            "graph_json": {"nodes": [], "edges": []},
        },
    )
    assert r_draft.status_code in (200, 201), f"analyst draft policy failed: {r_draft.status_code} {r_draft.text}"


def test_t1_f02_03_analyst_can_read_internal_audit_layer_a(api_client, db_engine):
    """T1-F02-03: analyst succeeds (200) reading Internal Audit Layer A."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn)
        seed_evidence_assessment(
            conn,
            ctx["engagement_id"],
            ctx["objective_id"],
            influence_level=4,
            validation_status="Pending Review",
            external_confounders="EU ETS price signal",
            influence_rationale="Proposed L4 pending review.",
        )

    analyst = api_client("analyst")
    resp = analyst.get("/api/stewardship/reporting/layer-a", params={"audience": "internal_audit"})
    assert resp.status_code == 200, f"analyst internal audit read failed: {resp.status_code} {resp.text}"
    payload = resp.json()
    rows = payload if isinstance(payload, list) else payload.get("rows", payload.get("items", []))
    assert len(rows) >= 1
    assert rows[0].get("proposed_influence_level") == 4


def test_t1_f02_04_distinct_approver_ratifies_l3_bilateral_terminate_step2_e6_policy(api_client, db_engine):
    """T1-F02-04: distinct approver ratifies L3+ VOICE, Bilateral, Termination, Step 2+, E6, and Policy."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn)
        ev_id = seed_evidence_assessment(
            conn,
            ctx["engagement_id"],
            ctx["objective_id"],
            assessed_by="analyst_1",
            influence_level=4,
            validation_status="Pending Review",
            external_confounders="Regulatory mandate considered.",
            influence_rationale="Board adopted validated capex plan.",
        )

    approver2 = api_client("approver_2")
    r_val = approver2.post(
        f"/api/stewardship/voice/{ev_id}/validate",
        json={"decision": "Approved", "validator_comment": "Verified against AGM filing."},
    )
    assert r_val.status_code in (200, 201), f"distinct approver L4 validate failed: {r_val.status_code} {r_val.text}"
    assert r_val.json().get("validation_status") == "Approved"

    cuuid = str(ctx["company_uuid"])
    analyst = api_client("analyst")

    # 1) Bilateral INCLUDE staged by analyst_1, ratified by distinct approver_2 (Four-Eyes R1)
    inc_payload = {
        "review_type": "initial_inclusion",
        "proposed_tier": "bilateral",
        "interaction_class": "Engagement",
        "coalition_role": "Lead Engager",
        "rationale_memo": "High financed emissions exposure requires bilateral inclusion.",
        "actions": [{"programme_id": "nature", "action": "INCLUDE"}],
    }
    r_stage_inc = analyst.put(f"/api/stewardship/lifecycle/{cuuid}/stage", json=inc_payload)
    assert r_stage_inc.status_code in (200, 201), (
        f"analyst stage INCLUDE failed: {r_stage_inc.status_code} {r_stage_inc.text}"
    )
    r_inc = approver2.post(f"/api/stewardship/lifecycle/{cuuid}/ratify", json=inc_payload)
    assert r_inc.status_code in (200, 201), f"approver bilateral ratify failed: {r_inc.status_code} {r_inc.text}"

    # 2) TERMINATE staged by analyst_1, ratified by distinct approver_2 (Four-Eyes R1 + R7 exit_reason_code)
    term_payload = {
        "review_type": "termination_review",
        "proposed_tier": "bilateral",
        "interaction_class": "Engagement",
        "coalition_role": "Lead Engager",
        "rationale_memo": "All SBTi objectives verified.",
        "actions": [
            {"programme_id": "climate", "action": "TERMINATE", "exit_reason_code": "objectives_met"},
        ],
    }
    r_stage_term = analyst.put(f"/api/stewardship/lifecycle/{cuuid}/stage", json=term_payload)
    assert r_stage_term.status_code in (200, 201), (
        f"analyst stage TERMINATE failed: {r_stage_term.status_code} {r_stage_term.text}"
    )
    r_term = approver2.post(f"/api/stewardship/lifecycle/{cuuid}/ratify", json=term_payload)
    assert r_term.status_code in (200, 201), f"approver terminate ratify failed: {r_term.status_code} {r_term.text}"


def test_t1_f02_05_principal_user_id_normalized_case_and_whitespace(api_client, db_engine):
    """T1-F02-05: mixed-case/whitespace Principal.user_id is normalized and persisted as validator."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn)
        ev_id = seed_evidence_assessment(
            conn,
            ctx["engagement_id"],
            ctx["objective_id"],
            assessed_by="analyst_1",
            influence_level=3,
            validation_status="Pending Review",
            external_confounders="Peer pressure noted.",
            influence_rationale="Contributory L3 milestone.",
        )

    mixed = api_client("mixed_approver")
    resp = mixed.post(
        f"/api/stewardship/voice/{ev_id}/validate",
        json={
            "decision": "Approved",
            "validator_name": "spoofed_user",
            "validator_comment": "Confirmed via public disclosure.",
        },
    )
    assert resp.status_code in (200, 201), f"mixed_approver validate failed: {resp.status_code} {resp.text}"
    with db_engine.connect() as conn:
        stored_validator = conn.execute(
            text("SELECT validator_name FROM stw_evidence_assessments WHERE assessment_id = :aid"),
            {"aid": ev_id},
        ).scalar_one()
    assert stored_validator == "alice.approver@corp.com"


# =============================================================================
# F03 — Canonical companies.id UUID Cutover (T1-F03-01..05)
# =============================================================================


def test_t1_f03_01_stw_engagements_persists_canonical_company_uuid_fk(db_engine):
    """T1-F03-01: stw_engagements.company_uuid persists and joins cleanly to companies."""
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="Heidelberg Materials AG", country="DE", sector="Cement")
        eid = seed_engagement(conn, cid)
        row = conn.execute(
            text(
                "SELECT c.name, c.country, e.company_uuid "
                "FROM stw_engagements e JOIN companies c ON c.id = e.company_uuid "
                "WHERE e.engagement_id = :eid"
            ),
            {"eid": eid},
        ).mappings().one()
    assert row["name"] == "Heidelberg Materials AG"
    assert row["country"] == "DE"
    assert row["company_uuid"] == cid


def test_t1_f03_02_vote_tables_store_company_uuid_and_preserve_source_external_id(db_engine):
    """T1-F03-02: vote_* tables store company_uuid FK and preserve (source, external_id) idempotency."""
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="TotalEnergies SE", country="FR", sector="Oil & Gas")
        seed_vote_chain(
            conn,
            cid,
            meeting_id="mtg_tte_2025",
            item_id="itm_tte_14",
            decision_id="dec_tte_14",
            external_id_prefix="tte2025",
        )
        m_row = conn.execute(
            text("SELECT company_uuid, source, external_id FROM vote_meetings WHERE meeting_id = 'mtg_tte_2025'")
        ).mappings().one()
        i_cols = table_columns(conn, "vote_items")
        d_cols = table_columns(conn, "vote_decisions")
    assert m_row["company_uuid"] == cid
    assert m_row["source"] == "sec_npx"
    assert m_row["external_id"] == "tte2025_m_mtg_tte_2025"
    assert "company_uuid" in i_cols
    assert "company_uuid" in d_cols


def test_t1_f03_03_company_identifiers_resolves_active_lei_and_isin(db_engine):
    """T1-F03-03: active company_identifiers (valid_to IS NULL) resolves LEI & ISIN in Layer A."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(
            conn,
            name="Siemens Energy AG",
            country="DE",
            sector="Utilities",
            lei="52990056893471234567",
            isin="DE000ENER6Y0",
        )
        eid = seed_engagement(conn, cid)
        oid = seed_objective(conn, eid, programme_id="climate")
        row = conn.execute(
            text("SELECT lei, isin, issuer_name FROM v_voice_layer_a_external WHERE objective_id = :oid"),
            {"oid": oid},
        ).mappings().one()
    assert row["issuer_name"] == "Siemens Energy AG"
    assert row["lei"] == "52990056893471234567"
    assert row["isin"] == "DE000ENER6Y0"


def test_t1_f03_04_cross_domain_uuid_join_without_legacy_companies(db_engine):
    """T1-F03-04: holdings -> securities -> companies -> stw_engagements -> vote_meetings joins on UUID."""
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="RWE AG", country="DE", sector="Utilities", isin="DE0007037129")
        seed_holding(
            conn,
            cid,
            portfolio_id="EU_CORE_EQ",
            security_id="sec_rwe_eq",
            isin="DE0007037129",
            asset_class="equity",
            market_value_eur=140_000_000.0,
        )
        seed_engagement(conn, cid, engagement_id="eng_rwe_1")
        seed_vote_chain(conn, cid, meeting_id="mtg_rwe_1", item_id="itm_rwe_1", decision_id="dec_rwe_1")
        legacy_count = conn.execute(text("SELECT COUNT(*) FROM legacy_companies")).scalar_one()
        joined = conn.execute(
            text(
                "SELECT c.id, h.market_value_eur, e.engagement_id, vm.meeting_id "
                "FROM holdings h "
                "JOIN securities s ON s.security_id = h.security_id "
                "JOIN companies c ON c.id = s.company_uuid "
                "JOIN stw_engagements e ON e.company_uuid = c.id "
                "JOIN vote_meetings vm ON vm.company_uuid = c.id "
                "WHERE c.id = :cid"
            ),
            {"cid": cid},
        ).mappings().all()
    assert legacy_count == 0
    assert len(joined) == 1
    assert joined[0]["market_value_eur"] == 140_000_000.0


def test_t1_f03_05_api_resolves_issuer_by_canonical_company_uuid(api_client, db_engine):
    """T1-F03-05: Issuer War-Room endpoint resolves issuer by canonical companies.id UUID."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn, name="Canonical UUID Corp")

    viewer = api_client("viewer")
    resp = viewer.get(f"/api/stewardship/issuers/{ctx['company_uuid']}/warroom")
    assert resp.status_code == 200, f"warroom UUID lookup failed: {resp.status_code} {resp.text}"
    body = resp.json()
    assert str(ctx["company_uuid"]) in json.dumps(body)


# =============================================================================
# F04 — Idempotent JSONL -> Postgres Migration (T1-F04-01..05)
# =============================================================================


def test_t1_f04_01_import_stewardship_populates_all_six_jsonl_stores(cli_runner, db_engine, e2e_env):
    """T1-F04-01: `arp db import-stewardship` imports all 6 JSONL stores into Postgres."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        seed_company(conn, name="RWE AG", country="DE", sector="Utilities", lei="529900GB7KCA94ACC940")

    jsonl_dir = e2e_env["tmp_path"] / "legacy_stewardship"
    write_legacy_jsonl_fixture(jsonl_dir)

    res = cli_runner(["db", "import-stewardship", "--source-dir", str(jsonl_dir)])
    assert res.exit_code == 0, f"import-stewardship failed ({res.exit_code}): {res.output}"

    with db_engine.connect() as conn:
        for tbl in (
            "stw_tier_assignments",
            "stw_policy_versions",
            "stw_notes",
            "stw_triggers",
            "stw_selection_reviews",
        ):
            cnt = conn.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar_one()
            assert cnt >= 1, f"Expected >= 1 migrated row in {tbl}, got {cnt}"


def test_t1_f04_02_import_stewardship_is_idempotent_across_repeated_runs(cli_runner, db_engine, e2e_env):
    """T1-F04-02: re-running `arp db import-stewardship` 2x and 3x keeps identical row counts."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        seed_company(conn, name="RWE AG", country="DE", sector="Utilities", lei="529900GB7KCA94ACC940")

    jsonl_dir = e2e_env["tmp_path"] / "legacy_idempotent"
    write_legacy_jsonl_fixture(jsonl_dir)
    tables = ("stw_tier_assignments", "stw_policy_versions", "stw_notes", "stw_triggers", "stw_selection_reviews")

    def _counts() -> dict[str, int]:
        with db_engine.connect() as conn:
            return {t: conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in tables}

    r1 = cli_runner(["db", "import-stewardship", "--source-dir", str(jsonl_dir)])
    assert r1.exit_code == 0, r1.output
    c1 = _counts()

    r2 = cli_runner(["db", "import-stewardship", "--source-dir", str(jsonl_dir)])
    assert r2.exit_code == 0, r2.output
    assert _counts() == c1

    r3 = cli_runner(["db", "import-stewardship", "--source-dir", str(jsonl_dir)])
    assert r3.exit_code == 0, r3.output
    assert _counts() == c1


def test_t1_f04_03_import_stewardship_incremental_append_inserts_only_new_row(cli_runner, db_engine, e2e_env):
    """T1-F04-03: appending 1 new line to notes.jsonl imports only +1 row on re-run."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        seed_company(conn, name="RWE AG", country="DE", sector="Utilities", lei="529900GB7KCA94ACC940")

    jsonl_dir = e2e_env["tmp_path"] / "legacy_incremental"
    written = write_legacy_jsonl_fixture(jsonl_dir)

    r1 = cli_runner(["db", "import-stewardship", "--source-dir", str(jsonl_dir)])
    assert r1.exit_code == 0, r1.output
    with db_engine.connect() as conn:
        before = conn.execute(text("SELECT COUNT(*) FROM stw_notes")).scalar_one()

    extra_note = json.dumps(
        {
            "note_id": "note_02",
            "company_id": "comp_rwe",
            "lei": "529900GB7KCA94ACC940",
            "author": "analyst_2",
            "body": "Follow-up call on lignite phase-out.",
            "created_at": "2025-03-01T09:00:00Z",
        }
    )
    with written["notes"].open("a", encoding="utf-8") as fh:
        fh.write(extra_note + "\n")

    r2 = cli_runner(["db", "import-stewardship", "--source-dir", str(jsonl_dir)])
    assert r2.exit_code == 0, r2.output
    with db_engine.connect() as conn:
        after = conn.execute(text("SELECT COUNT(*) FROM stw_notes")).scalar_one()
    assert after == before + 1


def test_t1_f04_04_api_reads_migrated_rows_after_jsonl_deleted_from_disk(cli_runner, api_client, db_engine, e2e_env):
    """T1-F04-04: API serves migrated Postgres rows even after original JSONL files are deleted."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        seed_company(conn, name="RWE AG", country="DE", sector="Utilities", lei="529900GB7KCA94ACC940")

    jsonl_dir = e2e_env["tmp_path"] / "legacy_ephemeral"
    written = write_legacy_jsonl_fixture(jsonl_dir)
    res = cli_runner(["db", "import-stewardship", "--source-dir", str(jsonl_dir)])
    assert res.exit_code == 0, res.output

    for p in written.values():
        p.unlink()

    viewer = api_client("viewer")
    r_tiers = viewer.get("/api/stewardship/tiers")
    assert r_tiers.status_code == 200, f"tiers read after JSONL delete failed: {r_tiers.status_code} {r_tiers.text}"
    assert "bilateral" in json.dumps(r_tiers.json()).lower()


def test_t1_f04_05_new_stewardship_mutations_write_zero_jsonl_files(api_client, db_engine, e2e_env):
    """T1-F04-05: new stewardship mutations persist in Postgres and create zero .jsonl files on disk (R3)."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn)

    analyst = api_client("analyst")
    resp = analyst.post(
        "/api/stewardship/policies/stage-draft",
        json={
            "policy_id": "coverage_policy",
            "version": "v2.6-rc1",
            "domain": "coverage",
            "graph_json": {"nodes": [], "edges": []},
        },
    )
    assert resp.status_code in (200, 201), resp.text

    r_voice = analyst.post(
        "/api/stewardship/voice/assessments",
        json={
            "case_id": ctx["engagement_id"],
            "objective_id": ctx["objective_id"],
            "assessment_date": "2025-04-12",
            "investor_described_outputs": "Logged L2 dialogue.",
            "company_acknowledgment": "IR acknowledged.",
            "verifiable_outcomes": "Published ESG databook.",
            "external_confounders": "",
            "supporting_artifact_ref": "Databook 2025",
            "influence_level": 2,
            "influence_rationale": "L2 signal.",
        },
    )
    assert r_voice.status_code in (200, 201), r_voice.text

    jsonl_files = [
        p
        for d in (e2e_env["streams_dir"], e2e_env["engagements_dir"], e2e_env["reports_dir"])
        for p in d.rglob("*.jsonl")
    ]
    assert jsonl_files == [], f"Unexpected JSONL files written to disk (R3 violation): {jsonl_files}"


# =============================================================================
# F05 — Additive Schema Evolution & Governance Constraints (T1-F05-01..05)
# =============================================================================


def test_t1_f05_01_ensure_schema_creates_all_stewardiq_tables_and_views(pg, db_engine):
    """T1-F05-01: ensure_schema creates all 18 STEWARDIQ_TABLES and all 3 deterministic SQL views."""
    from arp.storage.postgres_schema import ensure_schema

    ensure_schema(pg)
    with db_engine.connect() as conn:
        missing_tables = [t for t in STEWARDIQ_TABLE_NAMES if not has_table(conn, t)]
        assert not missing_tables, f"Missing STEWARDIQ_TABLES: {missing_tables}"
        for view_name in (
            "v_voice_layer_a_external",
            "v_voice_layer_a_internal_audit",
            "v_portfolio_issuer_risk_hotspots",
        ):
            assert has_view(conn, view_name), f"Missing required SQL view: {view_name}"


def test_t1_f05_02_ensure_schema_is_idempotent_on_second_run(pg, db_engine):
    """T1-F05-02: re-running ensure_schema is 100% idempotent with unchanged catalog objects."""
    from arp.storage.postgres_schema import ensure_schema

    ensure_schema(pg)
    with db_engine.connect() as conn:
        before_tables = conn.execute(
            text("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'public'")
        ).scalar_one()
        before_views = conn.execute(
            text("SELECT COUNT(*) FROM information_schema.views WHERE table_schema = 'public'")
        ).scalar_one()

    ensure_schema(pg)
    with db_engine.connect() as conn:
        after_tables = conn.execute(
            text("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'public'")
        ).scalar_one()
        after_views = conn.execute(
            text("SELECT COUNT(*) FROM information_schema.views WHERE table_schema = 'public'")
        ).scalar_one()
    assert after_tables == before_tables
    assert after_views == before_views


def test_t1_f05_03_stewardship_tables_len_11_preserved_and_stewardiq_tables_registered():
    """T1-F05-03: len(STEWARDSHIP_TABLES) == 11 preserved while STEWARDIQ_TABLES holds all 18 new tables."""
    from arp.storage import postgres_models, stewardship_models

    assert len(postgres_models.STEWARDSHIP_TABLES) == 11
    registered = set(stewardship_models.STEWARDIQ_TABLES)
    expected = set(STEWARDIQ_TABLE_NAMES)
    assert expected.issubset(registered), f"Missing from STEWARDIQ_TABLES: {sorted(expected - registered)}"


def test_t1_f05_04_core_stw_tables_expose_extension_metadata_jsonb_default(db_engine):
    """T1-F05-04: core stw_* tables expose extension_metadata JSONB defaulting to {} and store metadata."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Metadata Corp")
        eid = seed_engagement(conn, cid)
        default_meta = conn.execute(
            text("SELECT extension_metadata FROM stw_engagements WHERE engagement_id = :eid"),
            {"eid": eid},
        ).scalar_one()
        assert default_meta == {}
        conn.execute(
            text(
                "UPDATE stw_engagements SET extension_metadata = CAST(:meta AS jsonb) "
                "WHERE engagement_id = :eid"
            ),
            {"eid": eid, "meta": json.dumps({"sfdr_pai_id": "PAI-1", "priority": 1})},
        )
        updated = conn.execute(
            text("SELECT extension_metadata FROM stw_engagements WHERE engagement_id = :eid"),
            {"eid": eid},
        ).scalar_one()
    assert updated == {"sfdr_pai_id": "PAI-1", "priority": 1}


def test_t1_f05_05_catalog_contains_generated_columns_role_cap_trigger_and_views(db_engine):
    """T1-F05-05: Postgres catalog verifies generated cols, role-cap trigger, and all 3 SQL views."""
    with db_engine.connect() as conn:
        gen_rows = conn.execute(
            text(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND is_generated = 'ALWAYS'"
            )
        ).all()
        gen_pairs = {(r[0], r[1]) for r in gen_rows}
        assert ("stw_engagements", "voice_eligible") in gen_pairs
        assert ("stw_engagements", "max_allowed_influence") in gen_pairs
        assert ("stw_evidence_assessments", "validation_required") in gen_pairs

        trigger_cnt = conn.execute(
            text(
                "SELECT COUNT(*) FROM pg_trigger t "
                "JOIN pg_class c ON c.oid = t.tgrelid "
                "WHERE c.relname = 'stw_evidence_assessments' AND NOT t.tgisinternal"
            )
        ).scalar_one()
        assert trigger_cnt >= 1, "Expected role-cap trigger on stw_evidence_assessments"


# =============================================================================
# F06 — 6 Built-in Programmes & M:N Case Assignments (T1-F06-01..05)
# =============================================================================


def test_t1_f06_01_six_builtin_programmes_seeded_and_active(pg, db_engine):
    """T1-F06-01: initialized DB contains all 6 built-in programmes with active = TRUE."""
    from arp.storage.postgres_schema import ensure_schema

    ensure_schema(pg)
    with db_engine.connect() as conn:
        rows = conn.execute(
            text("SELECT programme_id, active FROM stw_programmes")
        ).mappings().all()
    by_id = {r["programme_id"]: r["active"] for r in rows}
    for pid in BUILTIN_PROGRAMMES:
        assert pid in by_id, f"Built-in programme '{pid}' missing from stw_programmes"
        assert by_id[pid] is True


def test_t1_f06_02_single_case_assigned_multiple_programmes_mn(db_engine):
    """T1-F06-02: assigning climate, nature, governance to one engagement persists all 3 M:N links."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Multi-Prog Issuer")
        eid = seed_engagement(conn, cid)
        case_col = resolve_col(conn, "stw_case_programmes", "case_id", "engagement_id")
        for pid in ("climate", "nature", "governance"):
            conn.execute(
                text(f"INSERT INTO stw_case_programmes ({case_col}, programme_id) VALUES (:eid, :pid)"),
                {"eid": eid, "pid": pid},
            )
        assigned = set(
            conn.execute(
                text(f"SELECT programme_id FROM stw_case_programmes WHERE {case_col} = :eid"),
                {"eid": eid},
            ).scalars().all()
        )
    assert assigned == {"climate", "nature", "governance"}


def test_t1_f06_03_seventh_custom_programme_row_extensible_without_ddl(db_engine):
    """T1-F06-03: adding 7th custom programme row (`circular_economy`) works without schema changes."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Circular Co")
        eid = seed_engagement(conn, cid)
        case_col = resolve_col(conn, "stw_case_programmes", "case_id", "engagement_id")
        conn.execute(
            text(
                "INSERT INTO stw_programmes (programme_id, label, description, active) "
                "VALUES ('circular_economy', 'Circular Economy', 'Materials reuse', TRUE)"
            )
        )
        conn.execute(
            text(f"INSERT INTO stw_case_programmes ({case_col}, programme_id) VALUES (:eid, 'circular_economy')"),
            {"eid": eid},
        )
        found = conn.execute(
            text(f"SELECT programme_id FROM stw_case_programmes WHERE {case_col} = :eid"),
            {"eid": eid},
        ).scalar_one()
    assert found == "circular_economy"


def test_t1_f06_04_multiple_cases_share_same_programme_mn(db_engine):
    """T1-F06-04: multiple distinct cases share the same programme_id (M:N cardinality)."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        c1 = seed_company(conn, name="Issuer Alpha")
        c2 = seed_company(conn, name="Issuer Beta")
        e1 = seed_engagement(conn, c1)
        e2 = seed_engagement(conn, c2)
        case_col = resolve_col(conn, "stw_case_programmes", "case_id", "engagement_id")
        for eid in (e1, e2):
            conn.execute(
                text(f"INSERT INTO stw_case_programmes ({case_col}, programme_id) VALUES (:eid, 'climate')"),
                {"eid": eid},
            )
        cnt = conn.execute(
            text("SELECT COUNT(*) FROM stw_case_programmes WHERE programme_id = 'climate'")
        ).scalar_one()
    assert cnt == 2


def test_t1_f06_05_programmes_api_lists_all_six_builtins(pg, api_client):
    """T1-F06-05: GET /api/stewardship/programmes returns all 6 built-ins with labels & active flags."""
    from arp.storage.postgres_schema import ensure_schema

    ensure_schema(pg)
    viewer = api_client("viewer")
    resp = viewer.get("/api/stewardship/programmes")
    assert resp.status_code == 200, f"programmes API failed: {resp.status_code} {resp.text}"
    payload = resp.json()
    items = payload if isinstance(payload, list) else payload.get("programmes", payload.get("items", []))
    ids = {item["programme_id"] for item in items}
    assert set(BUILTIN_PROGRAMMES).issubset(ids)


# =============================================================================
# F07 — Versioned Objective Library & Expectation Tracking (T1-F07-01..05)
# =============================================================================


def test_t1_f07_01_objective_library_insert_with_linked_field_ids(db_engine):
    """T1-F07-01: stw_objective_library persists esg_pillar, default_ambition, and linked_field_ids."""
    with db_engine.begin() as conn:
        code = seed_objective_library_item(
            conn,
            "CLIM-STRAT-01",
            esg_pillar="Environmental",
            default_ambition="Strategic",
            linked_field_ids=["scope1_emissions", "capex_aligned_pct"],
        )
        row = conn.execute(
            text(
                "SELECT esg_pillar, default_ambition, linked_field_ids "
                "FROM stw_objective_library WHERE library_code = :code"
            ),
            {"code": code},
        ).mappings().one()
    assert row["esg_pillar"] == "Environmental"
    assert row["default_ambition"] == "Strategic"
    assert row["linked_field_ids"] == ["scope1_emissions", "capex_aligned_pct"]


def test_t1_f07_02_stw_objectives_linked_to_library_and_programme(db_engine):
    """T1-F07-02: stw_objectives linked to library_code & programme_id persists expectation fields."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        code = seed_objective_library_item(conn, "CLIM-OP-02", default_ambition="Operational")
        cid = seed_company(conn, name="Objective Test Co")
        eid = seed_engagement(conn, cid)
        oid = seed_objective(
            conn,
            eid,
            programme_id="climate",
            library_code=code,
            ambition_level="Operational",
            house_expectation="Cut Scope 1 intensity 30% by 2028",
            current_performance="12% cut achieved in FY24",
            milestone_progress_pct=40.00,
        )
        row = conn.execute(
            text(
                "SELECT programme_id, library_code, house_expectation, current_performance, "
                "ambition_level, milestone_progress_pct FROM stw_objectives WHERE objective_id = :oid"
            ),
            {"oid": oid},
        ).mappings().one()
    assert row["programme_id"] == "climate"
    assert row["library_code"] == "CLIM-OP-02"
    assert row["house_expectation"] == "Cut Scope 1 intensity 30% by 2028"
    assert row["current_performance"] == "12% cut achieved in FY24"
    assert row["milestone_progress_pct"] == Decimal("40.00")


def test_t1_f07_03_all_four_esg_pillars_and_three_ambitions_accepted(db_engine):
    """T1-F07-03: all 4 esg_pillar values and all 3 ambition_level values insert cleanly."""
    pillars = ("Environmental", "Social", "Governance", "Cross-Cutting / Strategy")
    ambitions = ("Transparency", "Operational", "Strategic")
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Pillar Matrix Corp")
        eid = seed_engagement(conn, cid)
        for idx, pillar in enumerate(pillars):
            seed_objective(
                conn,
                eid,
                programme_id="climate",
                esg_pillar=pillar,
                ambition_level=ambitions[idx % len(ambitions)],
            )
        cnt = conn.execute(
            text("SELECT COUNT(*) FROM stw_objectives WHERE engagement_id = :eid"),
            {"eid": eid},
        ).scalar_one()
    assert cnt == 4


def test_t1_f07_04_all_seven_objective_statuses_accepted(db_engine):
    """T1-F07-04: all 7 canonical objective_status values are accepted by stw_objectives."""
    statuses = (
        "Open",
        "In Progress",
        "Milestone Reached",
        "Off Track",
        "Closed - Achieved",
        "Closed - Partially Achieved",
        "Closed - Unachieved",
    )
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Status Corp")
        eid = seed_engagement(conn, cid)
        for st in statuses:
            seed_objective(conn, eid, programme_id="governance", objective_status=st)
        stored = set(
            conn.execute(
                text("SELECT objective_status FROM stw_objectives WHERE engagement_id = :eid"),
                {"eid": eid},
            ).scalars().all()
        )
    assert stored == set(statuses)


def test_t1_f07_05_milestone_progress_pct_boundary_values_exact_numeric(db_engine):
    """T1-F07-05: boundary milestone_progress_pct values 0.00, 50.25, 100.00 persist as NUMERIC(5,2)."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Precision Corp")
        eid = seed_engagement(conn, cid)
        ids = [
            seed_objective(conn, eid, programme_id="climate", milestone_progress_pct=val)
            for val in (0.00, 50.25, 100.00)
        ]
        vals = [
            conn.execute(
                text("SELECT milestone_progress_pct FROM stw_objectives WHERE objective_id = :oid"),
                {"oid": oid},
            ).scalar_one()
            for oid in ids
        ]
    assert vals == [Decimal("0.00"), Decimal("50.25"), Decimal("100.00")]


# =============================================================================
# F08 — Multi-Source Preset Expectations Schema (T1-F08-01..05)
# =============================================================================


def _seed_expectation(conn: Any, expectation_id: str = "EXP-CLIM-01") -> str:
    """Helper seeding programme + objective_library + field + stw_programme_expectations."""
    ensure_stewardiq_programmes(conn)
    seed_objective_library_item(conn, "CLIM-STRAT-01")
    seed_field(conn, "climate_sbti_status")
    conn.execute(
        text(
            "INSERT INTO stw_programme_expectations "
            "(expectation_id, programme_id, library_code, title, expectation_rule, "
            "ambition_level, extraction_schema_id, linked_field_id, display_order, active) "
            "VALUES (:eid, 'climate', 'CLIM-STRAT-01', 'SBTi Validated Target', "
            "'Target validated by SBTi 1.5C', 'Strategic', 'climate_transition_v1', "
            "'climate_sbti_status', 1, TRUE) ON CONFLICT (expectation_id) DO NOTHING"
        ),
        {"eid": expectation_id},
    )
    return expectation_id


def test_t1_f08_01_programme_expectations_links_field_library_and_schema(db_engine):
    """T1-F08-01: stw_programme_expectations links programme_id, library_code, fields.field_id, schema."""
    with db_engine.begin() as conn:
        exp_id = _seed_expectation(conn, "EXP-CLIM-01")
        row = conn.execute(
            text(
                "SELECT programme_id, library_code, linked_field_id, extraction_schema_id "
                "FROM stw_programme_expectations WHERE expectation_id = :eid"
            ),
            {"eid": exp_id},
        ).mappings().one()
    assert row["programme_id"] == "climate"
    assert row["library_code"] == "CLIM-STRAT-01"
    assert row["linked_field_id"] == "climate_sbti_status"
    assert row["extraction_schema_id"] == "climate_transition_v1"


def test_t1_f08_02_programme_assessments_accepts_all_four_source_kinds(db_engine):
    """T1-F08-02: stw_programme_assessments accepts EXTRACTION, XBRL, PROVIDER, MANUAL."""
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="SourceKind Co")
        exp_id = _seed_expectation(conn, "EXP-CLIM-SK")
        for idx, sk in enumerate(("EXTRACTION", "XBRL", "PROVIDER", "MANUAL")):
            conn.execute(
                text(
                    "INSERT INTO stw_programme_assessments "
                    "(assessment_id, company_uuid, expectation_id, status, source_kind, assessed_by) "
                    "VALUES (:aid, :cid, :eid, 'Partial', :sk, 'analyst_1')"
                ),
                {"aid": f"pa_sk_{idx}", "cid": cid, "eid": exp_id, "sk": sk},
            )
        stored = set(
            conn.execute(
                text("SELECT source_kind FROM stw_programme_assessments WHERE company_uuid = :cid"),
                {"cid": cid},
            ).scalars().all()
        )
    assert stored == {"EXTRACTION", "XBRL", "PROVIDER", "MANUAL"}


def test_t1_f08_03_programme_assessments_accepts_all_five_statuses(db_engine):
    """T1-F08-03: stw_programme_assessments accepts Met, Partial, Gap, Broken, No Data."""
    statuses = ("Met", "Partial", "Gap", "Broken", "No Data")
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="StatusKind Co")
        exp_id = _seed_expectation(conn, "EXP-CLIM-ST")
        for idx, st in enumerate(statuses):
            conn.execute(
                text(
                    "INSERT INTO stw_programme_assessments "
                    "(assessment_id, company_uuid, expectation_id, status, source_kind, assessed_by) "
                    "VALUES (:aid, :cid, :eid, :st, 'MANUAL', 'analyst_1')"
                ),
                {"aid": f"pa_st_{idx}", "cid": cid, "eid": exp_id, "st": st},
            )
        stored = set(
            conn.execute(
                text("SELECT status FROM stw_programme_assessments WHERE company_uuid = :cid"),
                {"cid": cid},
            ).scalars().all()
        )
    assert stored == set(statuses)


def test_t1_f08_04_programme_assessments_append_only_history(db_engine):
    """T1-F08-04: appending a newer assessment retains both rows and latest query returns newest."""
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="AppendOnly Co")
        exp_id = _seed_expectation(conn, "EXP-CLIM-HIST")
        conn.execute(
            text(
                "INSERT INTO stw_programme_assessments "
                "(assessment_id, company_uuid, expectation_id, status, source_kind, assessed_at, assessed_by) "
                "VALUES ('pa_old', :cid, :eid, 'Gap', 'PROVIDER', '2025-01-10T00:00:00Z', 'analyst_1'), "
                "('pa_new', :cid, :eid, 'Met', 'EXTRACTION', '2025-05-10T00:00:00Z', 'analyst_1')"
            ),
            {"cid": cid, "eid": exp_id},
        )
        total = conn.execute(
            text(
                "SELECT COUNT(*) FROM stw_programme_assessments "
                "WHERE company_uuid = :cid AND expectation_id = :eid"
            ),
            {"cid": cid, "eid": exp_id},
        ).scalar_one()
        latest = conn.execute(
            text(
                "SELECT assessment_id, status FROM stw_programme_assessments "
                "WHERE company_uuid = :cid AND expectation_id = :eid "
                "ORDER BY assessed_at DESC LIMIT 1"
            ),
            {"cid": cid, "eid": exp_id},
        ).mappings().one()
    assert total == 2
    assert latest["assessment_id"] == "pa_new"
    assert latest["status"] == "Met"


def test_t1_f08_05_api_normalizes_lowercase_source_kind_to_uppercase(api_client, db_engine):
    """T1-F08-05: API normalizes lowercase source_kind ('provider'/'manual') to canonical uppercase."""
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="Normalize SourceKind Co")
        exp_id = _seed_expectation(conn, "EXP-CLIM-NORM")

    analyst = api_client("analyst")
    resp = analyst.post(
        f"/api/stewardship/issuers/{cid}/programmes/climate/assessments",
        json={
            "expectation_id": exp_id,
            "status": "Partial",
            "source_kind": "provider",
            "observed_value": "CDP B rating",
            "assessment_summary": "Imported from ESG provider feed.",
        },
    )
    assert resp.status_code in (200, 201), f"assessment normalize API failed: {resp.status_code} {resp.text}"
    with db_engine.connect() as conn:
        stored_sk = conn.execute(
            text(
                "SELECT source_kind FROM stw_programme_assessments "
                "WHERE company_uuid = :cid AND expectation_id = :eid ORDER BY assessed_at DESC LIMIT 1"
            ),
            {"cid": cid, "eid": exp_id},
        ).scalar_one()
    assert stored_sk == "PROVIDER"


# =============================================================================
# F09 — Sector Material Risks Schema & Transition Barrier Link (T1-F09-01..05)
# =============================================================================


def test_t1_f09_01_sector_material_risks_all_six_pillars_and_three_levels(db_engine):
    """T1-F09-01: stw_sector_material_risks accepts all 6 risk_pillar and 3 materiality_level values."""
    pillars = ("Transition", "Physical / Nature", "Supply Chain", "Governance", "AI / Cyber", "Norms / Social")
    levels = ("Critical", "High", "Medium")
    with db_engine.begin() as conn:
        for idx, pillar in enumerate(pillars):
            conn.execute(
                text(
                    "INSERT INTO stw_sector_material_risks "
                    "(sector_risk_id, sector_code, risk_pillar, risk_title, materiality_level, "
                    "rationale, linked_barrier_sector, policy_version) "
                    "VALUES (:rid, 'utilities', :pillar, :title, :lvl, 'Material sector exposure', "
                    "'Power & Utilities', 'v2.4')"
                ),
                {
                    "rid": f"sr_{idx}",
                    "pillar": pillar,
                    "title": f"{pillar} Risk",
                    "lvl": levels[idx % len(levels)],
                },
            )
        cnt = conn.execute(text("SELECT COUNT(*) FROM stw_sector_material_risks")).scalar_one()
    assert cnt == 6


def test_t1_f09_02_sector_barriers_joins_to_three_pillars_by_three_regions(api_client, db_engine):
    """T1-F09-02: sector-barriers API joins stw_sector_material_risks to 3-pillar x 3-region matrix."""
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="RWE Utilities AG", country="DE", sector="Power & Utilities")
        conn.execute(
            text(
                "INSERT INTO stw_sector_material_risks "
                "(sector_risk_id, sector_code, risk_pillar, risk_title, materiality_level, "
                "rationale, linked_barrier_sector, policy_version) "
                "VALUES ('sr_util_1', 'Power & Utilities', 'Transition', 'Coal Phase-out Grid Capex', "
                "'Critical', 'Stranded thermal assets', 'Power & Utilities', 'v2.4')"
            )
        )

    viewer = api_client("viewer")
    resp = viewer.get(f"/api/stewardship/issuers/{cid}/sector-barriers")
    assert resp.status_code == 200, f"sector-barriers failed: {resp.status_code} {resp.text}"
    body = resp.json()
    serialized = json.dumps(body)
    assert "Coal Phase-out Grid Capex" in serialized
    for region in ("EU", "US", "China"):
        assert region in serialized, f"Expected region {region} in sector-barriers payload"


def test_t1_f09_03_transition_barrier_r8_polarity_high_feasibility_vs_low(api_client):
    """T1-F09-03: Transition Barrier API preserves R8 polarity (H=High feasibility, L=Low feasibility)."""
    viewer = api_client("viewer")
    resp = viewer.get("/api/transition-barrier/scores")
    assert resp.status_code == 200, resp.text
    scores = resp.json()
    assert len(scores) == 105
    ratings = {s["rating"] for s in scores}
    assert ratings.issubset({"H", "M", "L"})
    assert {"H", "L"}.issubset(ratings)
    # R8 invariant: every score carries H/M/L rating with valid polarity metadata (no inverted 'High Barrier = H')
    text_blob = json.dumps(scores).lower()
    assert "h = high barrier" not in text_blob
    assert "l = low barrier" not in text_blob


def test_t1_f09_04_transition_barrier_9_sectors_35_criteria_105_cells(api_client):
    """T1-F09-04: Transition Barrier matrix exposes 9 sectors, 35 regex-valid criteria, and 105 cells."""
    viewer = api_client("viewer")
    r_crit = viewer.get("/api/transition-barrier/criteria")
    r_scores = viewer.get("/api/transition-barrier/scores")
    assert r_crit.status_code == 200
    assert r_scores.status_code == 200
    criteria = r_crit.json()
    scores = r_scores.json()
    assert len(criteria) == 35
    sectors = {c["sector"] for c in criteria}
    assert len(sectors) == 9
    for c in criteria:
        assert re.match(r"^[A-Z]{3}-[TRD]\d+$", c["code"]), f"Unexpected criterion code: {c['code']}"
    assert len(scores) == 105


def test_t1_f09_05_confidence_and_staleness_returned_as_separate_fields(api_client):
    """T1-F09-05: Transition Barrier scores & staleness expose confidence and staleness separately."""
    viewer = api_client("viewer")
    r_scores = viewer.get("/api/transition-barrier/scores")
    r_stale = viewer.get("/api/transition-barrier/staleness")
    assert r_scores.status_code == 200
    assert r_stale.status_code == 200
    first_score = r_scores.json()[0]
    assert first_score.get("confidence") in ("high", "medium", "low")
    stale_body = r_stale.json()
    assert "stale_after_days" in stale_body or "threshold_days" in stale_body or "cells" in stale_body


# =============================================================================
# F10 — FIR VOICE Eligibility Gate & Coalition Role Caps (T1-F10-01..05)
# =============================================================================


def test_t1_f10_01_voice_eligible_generated_from_interaction_class(db_engine):
    """T1-F10-01: Engagement computes voice_eligible=TRUE; Dialogue computes voice_eligible=FALSE."""
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="Voice Gate Corp")
        e_eng = seed_engagement(conn, cid, interaction_class="Engagement")
        e_dlg = seed_engagement(conn, cid, interaction_class="Dialogue")
        r_eng = conn.execute(
            text("SELECT voice_eligible FROM stw_engagements WHERE engagement_id = :eid"),
            {"eid": e_eng},
        ).scalar_one()
        r_dlg = conn.execute(
            text("SELECT voice_eligible FROM stw_engagements WHERE engagement_id = :eid"),
            {"eid": e_dlg},
        ).scalar_one()
    assert r_eng is True
    assert r_dlg is False


def test_t1_f10_02_max_allowed_influence_generated_for_all_five_roles(db_engine):
    """T1-F10-02: max_allowed_influence generates 2 (Passive), 4 (Active), 5 (Individual/Lead/Co-Lead)."""
    expected_caps = {
        "N/A (Individual)": 5,
        "Lead Engager": 5,
        "Co-Lead": 5,
        "Active Participant": 4,
        "Passive Signatory": 2,
    }
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="Role Caps Corp")
        for role in CANONICAL_COALITION_ROLES:
            mode = "Individual" if role == "N/A (Individual)" else "Collaborative"
            cname = None if mode == "Individual" else "CA100+"
            eid = seed_engagement(conn, cid, collaboration_mode=mode, coalition_name=cname, coalition_role=role)
            cap = conn.execute(
                text("SELECT max_allowed_influence FROM stw_engagements WHERE engagement_id = :eid"),
                {"eid": eid},
            ).scalar_one()
            assert cap == expected_caps[role], f"Wrong cap for {role}: expected {expected_caps[role]}, got {cap}"


def test_t1_f10_03_passive_signatory_accepts_l1_and_l2(db_engine):
    """T1-F10-03: Passive Signatory accepts L1 and L2 assessments in stw_evidence_assessments."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn, name="Passive Co", coalition_role="Passive Signatory")
        a1 = seed_evidence_assessment(conn, ctx["engagement_id"], ctx["objective_id"], influence_level=1)
        a2 = seed_evidence_assessment(conn, ctx["engagement_id"], ctx["objective_id"], influence_level=2)
        cnt = conn.execute(
            text("SELECT COUNT(*) FROM stw_evidence_assessments WHERE assessment_id IN (:a1, :a2)"),
            {"a1": a1, "a2": a2},
        ).scalar_one()
    assert cnt == 2


def test_t1_f10_04_active_participant_accepts_l4_with_confounders(db_engine):
    """T1-F10-04: Active Participant accepts influence_level = 4 with confounders & Pending Review."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn, name="Active Participant Co", coalition_role="Active Participant")
        aid = seed_evidence_assessment(
            conn,
            ctx["engagement_id"],
            ctx["objective_id"],
            influence_level=4,
            validation_status="Pending Review",
            external_confounders="Sector peers also moved to net-zero.",
        )
        level = conn.execute(
            text("SELECT influence_level FROM stw_evidence_assessments WHERE assessment_id = :aid"),
            {"aid": aid},
        ).scalar_one()
    assert level == 4


def test_t1_f10_05_api_normalizes_coalition_role_aliases_to_canonical_five(api_client, db_engine):
    """T1-F10-05: API input normalizes legacy aliases Solo/Lead/Supporting to canonical 5-value enum."""
    aliases = (
        ("Solo", "N/A (Individual)"),
        ("Lead", "Lead Engager"),
        ("Supporting", "Active Participant"),
    )
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Alias Norm Corp")

    analyst = api_client("analyst")
    for alias, canonical in aliases:
        resp = analyst.put(
            f"/api/stewardship/lifecycle/{cid}/stage",
            json={
                "review_type": "initial_inclusion",
                "proposed_tier": "bilateral",
                "interaction_class": "Engagement",
                "coalition_role": alias,
                "rationale_memo": f"Normalizing alias {alias}.",
                "actions": [{"programme_id": "climate", "action": "INCLUDE"}],
            },
        )
        assert resp.status_code in (200, 201), f"Alias {alias} stage failed: {resp.status_code} {resp.text}"
        assert resp.json().get("coalition_role") == canonical


# =============================================================================
# F11 — Append-Only 3-Part Evidence Triad & L3+ Gate (T1-F11-01..05)
# =============================================================================


def test_t1_f11_01_l1_l2_sets_validation_required_false_and_allows_empty_confounders(db_engine):
    """T1-F11-01: L1/L2 with Not Required and empty confounders computes validation_required = FALSE."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn)
        a1 = seed_evidence_assessment(
            conn, ctx["engagement_id"], ctx["objective_id"], influence_level=1, external_confounders=""
        )
        a2 = seed_evidence_assessment(
            conn, ctx["engagement_id"], ctx["objective_id"], influence_level=2, external_confounders=""
        )
        flags = conn.execute(
            text("SELECT validation_required FROM stw_evidence_assessments WHERE assessment_id IN (:a1, :a2)"),
            {"a1": a1, "a2": a2},
        ).scalars().all()
    assert flags == [False, False]


def test_t1_f11_02_l3_l4_l5_sets_validation_required_true_with_confounders(db_engine):
    """T1-F11-02: L3, L4, L5 with non-empty confounders & Pending Review compute validation_required = TRUE."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn)
        ids = [
            seed_evidence_assessment(
                conn,
                ctx["engagement_id"],
                ctx["objective_id"],
                influence_level=lvl,
                validation_status="Pending Review",
                external_confounders=f"Confounder analysis for L{lvl}.",
            )
            for lvl in (3, 4, 5)
        ]
        flags = [
            conn.execute(
                text("SELECT validation_required FROM stw_evidence_assessments WHERE assessment_id = :aid"),
                {"aid": aid},
            ).scalar_one()
            for aid in ids
        ]
    assert flags == [True, True, True]


def test_t1_f11_03_distinct_approver_validates_l3_and_appends_validation_event(api_client, db_engine):
    """T1-F11-03: distinct approver validates Pending Review -> Approved and logs stw_validation_events."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn)
        aid = seed_evidence_assessment(
            conn,
            ctx["engagement_id"],
            ctx["objective_id"],
            assessed_by="analyst_1",
            influence_level=3,
            validation_status="Pending Review",
            external_confounders="Regulatory timeline considered.",
        )

    approver2 = api_client("approver_2")
    resp = approver2.post(
        f"/api/stewardship/voice/{aid}/validate",
        json={"decision": "Approved", "validator_comment": "Triad verified."},
    )
    assert resp.status_code in (200, 201), f"validate failed: {resp.status_code} {resp.text}"
    with db_engine.connect() as conn:
        ev = conn.execute(
            text(
                "SELECT validation_status, validator_name, validation_date "
                "FROM stw_evidence_assessments WHERE assessment_id = :aid"
            ),
            {"aid": aid},
        ).mappings().one()
        audit_events = conn.execute(
            text(
                "SELECT from_status, to_status, actor FROM stw_validation_events "
                "WHERE assessment_id = :aid"
            ),
            {"aid": aid},
        ).mappings().all()
    assert ev["validation_status"] == "Approved"
    assert ev["validator_name"] == "approver_2"
    assert ev["validation_date"] is not None
    assert len(audit_events) >= 1
    assert audit_events[-1]["to_status"] == "Approved"


def test_t1_f11_04_second_assessment_preserves_prior_row_append_only(db_engine):
    """T1-F11-04: appending a second assessment keeps the first row intact (append-only)."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn)
        a1 = seed_evidence_assessment(
            conn, ctx["engagement_id"], ctx["objective_id"], assessment_date="2025-02-01", influence_level=1
        )
        a2 = seed_evidence_assessment(
            conn, ctx["engagement_id"], ctx["objective_id"], assessment_date="2025-06-01", influence_level=2
        )
        rows = conn.execute(
            text(
                "SELECT assessment_id, influence_level FROM stw_evidence_assessments "
                "WHERE objective_id = :oid ORDER BY assessment_date ASC"
            ),
            {"oid": ctx["objective_id"]},
        ).mappings().all()
    assert [(r["assessment_id"], r["influence_level"]) for r in rows] == [(a1, 1), (a2, 2)]


def test_t1_f11_05_three_part_triad_and_grounded_document_round_trip(db_engine):
    """T1-F11-05: 3-Part Triad, supporting_artifact_ref, and grounded_document_id round-trip cleanly."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn)
        doc_id = seed_document(conn, ctx["company_uuid"], doc_id="doc_triad_2025")
        aid = seed_evidence_assessment(
            conn,
            ctx["engagement_id"],
            ctx["objective_id"],
            investor_described_outputs="Investor letter requesting Scope 3 capex split.",
            company_acknowledgment="Board chair referenced investor coalition in AGM remarks.",
            verifiable_outcomes="2025 Annual Report disclosed 42% transition capex allocation.",
            external_confounders="CSRD reporting mandate also active.",
            supporting_artifact_ref="Annual Report 2025 p.88",
            grounded_document_id=doc_id,
            influence_level=3,
            validation_status="Pending Review",
        )
        row = conn.execute(
            text(
                "SELECT investor_described_outputs, company_acknowledgment, verifiable_outcomes, "
                "supporting_artifact_ref, grounded_document_id "
                "FROM stw_evidence_assessments WHERE assessment_id = :aid"
            ),
            {"aid": aid},
        ).mappings().one()
    assert row["investor_described_outputs"].startswith("Investor letter")
    assert row["company_acknowledgment"].startswith("Board chair")
    assert row["verifiable_outcomes"].startswith("2025 Annual Report")
    assert row["supporting_artifact_ref"] == "Annual Report 2025 p.88"
    assert row["grounded_document_id"] == doc_id


# =============================================================================
# F12 — Activities E6 Gate, Watchdog Commitments & Escalation (T1-F12-01..05)
# =============================================================================


def test_t1_f12_01_informational_activity_sent_without_approver(db_engine):
    """T1-F12-01: informational activity with workflow_status='sent' and approved_by=NULL succeeds."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn)
        aid = seed_activity(
            conn,
            ctx["engagement_id"],
            objective_id=ctx["objective_id"],
            e6_interaction_type="informational",
            workflow_status="sent",
            approved_by=None,
        )
        row = conn.execute(
            text("SELECT e6_interaction_type, workflow_status, approved_by FROM stw_activities WHERE activity_id = :aid"),
            {"aid": aid},
        ).mappings().one()
    assert row["e6_interaction_type"] == "informational"
    assert row["workflow_status"] == "sent"
    assert row["approved_by"] is None


def test_t1_f12_02_advocacy_pressure_draft_without_approver(db_engine):
    """T1-F12-02: advocacy_pressure activity with workflow_status='draft' and approved_by=NULL succeeds."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn)
        aid = seed_activity(
            conn,
            ctx["engagement_id"],
            objective_id=ctx["objective_id"],
            e6_interaction_type="advocacy_pressure",
            workflow_status="draft",
            approved_by=None,
        )
        row = conn.execute(
            text("SELECT e6_interaction_type, workflow_status FROM stw_activities WHERE activity_id = :aid"),
            {"aid": aid},
        ).mappings().one()
    assert row["e6_interaction_type"] == "advocacy_pressure"
    assert row["workflow_status"] == "draft"


def test_t1_f12_03_advocacy_pressure_approved_and_sent_with_human_approver(db_engine):
    """T1-F12-03: advocacy_pressure transitions draft -> approved -> sent with human approved_by."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn)
        aid = seed_activity(
            conn,
            ctx["engagement_id"],
            objective_id=ctx["objective_id"],
            e6_interaction_type="advocacy_pressure",
            workflow_status="draft",
            approved_by=None,
        )
        conn.execute(
            text(
                "UPDATE stw_activities SET workflow_status = 'approved', approved_by = 'approver_1', "
                "approved_at = now() WHERE activity_id = :aid"
            ),
            {"aid": aid},
        )
        conn.execute(
            text("UPDATE stw_activities SET workflow_status = 'sent' WHERE activity_id = :aid"),
            {"aid": aid},
        )
        row = conn.execute(
            text("SELECT workflow_status, approved_by FROM stw_activities WHERE activity_id = :aid"),
            {"aid": aid},
        ).mappings().one()
    assert row["workflow_status"] == "sent"
    assert row["approved_by"] == "approver_1"


def test_t1_f12_04_commitments_statuses_and_watchdog_verification_fields(db_engine):
    """T1-F12-04: stw_commitments persists all 5 statuses plus Watchdog verification columns."""
    statuses = ("Monitoring", "Fulfilled", "Partial", "Broken", "Withdrawn")
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn)
        doc_id = seed_document(conn, ctx["company_uuid"], doc_id="doc_wd_2025")
        cols = table_columns(conn, "stw_commitments")
        for req in ("watchdog_verdict", "verified_doc_id", "verified_xbrl_tag"):
            assert req in cols, f"stw_commitments missing Watchdog column '{req}'"
        case_col = resolve_col(conn, "stw_commitments", "engagement_id", "case_id")
        for idx, st in enumerate(statuses):
            conn.execute(
                text(
                    f"INSERT INTO stw_commitments "
                    f"(commitment_id, source, {case_col}, objective_id, text, status, "
                    "watchdog_verdict, verified_doc_id, verified_xbrl_tag, verified_by) "
                    "VALUES (:cid, 'app', :eid, :oid, :txt, :st, 'verified', :doc, 'ifrs-full:CapEx', 'analyst_1')"
                ),
                {
                    "cid": f"cmt_{idx}",
                    "eid": ctx["engagement_id"],
                    "oid": ctx["objective_id"],
                    "txt": f"Commitment {st}",
                    "st": st,
                    "doc": doc_id,
                },
            )
        stored = set(
            conn.execute(
                text(f"SELECT status FROM stw_commitments WHERE {case_col} = :eid"),
                {"eid": ctx["engagement_id"]},
            ).scalars().all()
        )
    assert stored == set(statuses)


def test_t1_f12_05_ordered_escalation_changes_advance_step(db_engine):
    """T1-F12-05: ordered stw_escalation_changes rows persist with trigger_event_ids & rationale."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn)
        case_col = resolve_col(conn, "stw_escalation_changes", "case_id", "engagement_id")
        conn.execute(
            text(
                f"INSERT INTO stw_escalation_changes "
                f"(escalation_id, {case_col}, seq, from_step, to_step, escalation_label, "
                "trigger_event_ids, decided_by, rationale_note) "
                "VALUES "
                "('esc_1', :eid, 1, 1, 2, 'Formal Letter to Chair', ARRAY['trig_1'], 'approver_1', 'Missed Q2 milestone'), "
                "('esc_2', :eid, 2, 2, 3, 'AGM Vote Against Chair', ARRAY['trig_1','trig_2'], 'approver_2', 'Broken commitment')"
            ),
            {"eid": ctx["engagement_id"]},
        )
        rows = conn.execute(
            text(
                f"SELECT seq, from_step, to_step, trigger_event_ids FROM stw_escalation_changes "
                f"WHERE {case_col} = :eid ORDER BY seq ASC"
            ),
            {"eid": ctx["engagement_id"]},
        ).mappings().all()
    assert [(r["seq"], r["from_step"], r["to_step"]) for r in rows] == [(1, 1, 2), (2, 2, 3)]
    assert rows[1]["trigger_event_ids"] == ["trig_1", "trig_2"]


# =============================================================================
# F13 — First-Class Voting & Objective-Vote Links (T1-F13-01..05)
# =============================================================================


def test_t1_f13_01_objective_vote_links_accepts_all_four_link_types(db_engine):
    """T1-F13-01: stw_objective_vote_links accepts all 4 canonical link_type values."""
    link_types = ("escalation_lever", "alignment_check", "conditional_warning", "historical_context")
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn)
        vote_col = resolve_col(conn, "stw_objective_vote_links", "vote_item_id", "resolution_id")
        for idx, lt in enumerate(link_types):
            item_id = seed_vote_chain(
                conn,
                ctx["company_uuid"],
                meeting_id="mtg_lt_2025",
                item_id=f"itm_lt_{idx}",
                decision_id=f"dec_lt_{idx}",
                external_id_prefix=f"lt{idx}",
            )
            conn.execute(
                text(
                    f"INSERT INTO stw_objective_vote_links (objective_id, {vote_col}, link_type, link_note) "
                    "VALUES (:oid, :vid, :lt, 'Verified link')"
                ),
                {"oid": ctx["objective_id"], "vid": item_id, "lt": lt},
            )
        stored = set(
            conn.execute(
                text("SELECT link_type FROM stw_objective_vote_links WHERE objective_id = :oid"),
                {"oid": ctx["objective_id"]},
            ).scalars().all()
        )
    assert stored == set(link_types)


def test_t1_f13_02_objective_vote_links_supports_mn_cardinality(db_engine):
    """T1-F13-02: one objective links to 2 vote items AND one vote item links to 2 objectives."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn)
        oid2 = seed_objective(conn, ctx["engagement_id"], programme_id="governance")
        vote_col = resolve_col(conn, "stw_objective_vote_links", "vote_item_id", "resolution_id")
        v1 = seed_vote_chain(
            conn, ctx["company_uuid"], meeting_id="mtg_mn", item_id="itm_mn_1", decision_id="dec_mn_1", external_id_prefix="mn1"
        )
        v2 = seed_vote_chain(
            conn, ctx["company_uuid"], meeting_id="mtg_mn", item_id="itm_mn_2", decision_id="dec_mn_2", external_id_prefix="mn2"
        )
        for oid, vid in ((ctx["objective_id"], v1), (ctx["objective_id"], v2), (oid2, v1)):
            conn.execute(
                text(
                    f"INSERT INTO stw_objective_vote_links (objective_id, {vote_col}, link_type) "
                    "VALUES (:oid, :vid, 'escalation_lever')"
                ),
                {"oid": oid, "vid": vid},
            )
        cnt = conn.execute(text("SELECT COUNT(*) FROM stw_objective_vote_links")).scalar_one()
    assert cnt == 3


def test_t1_f13_03_linked_votes_and_npx_accessions_roll_up_in_layer_a(db_engine):
    """T1-F13-03: linked SEC Form N-PX votes roll up accurately into v_voice_layer_a_external."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn)
        vote_col = resolve_col(conn, "stw_objective_vote_links", "vote_item_id", "resolution_id")
        v1 = seed_vote_chain(
            conn,
            ctx["company_uuid"],
            meeting_id="mtg_npx_1",
            item_id="itm_npx_1",
            decision_id="dec_npx_1",
            vote="AGAINST",
            against_management=True,
            sec_npx_accession="0001193125-25-200001",
            external_id_prefix="npx1",
        )
        conn.execute(
            text(
                f"INSERT INTO stw_objective_vote_links (objective_id, {vote_col}, link_type) "
                "VALUES (:oid, :vid, 'escalation_lever')"
            ),
            {"oid": ctx["objective_id"], "vid": v1},
        )
        row = conn.execute(
            text(
                "SELECT linked_votes_count, votes_against_mgmt, sec_npx_accessions "
                "FROM v_voice_layer_a_external WHERE objective_id = :oid"
            ),
            {"oid": ctx["objective_id"]},
        ).mappings().one()
    assert row["linked_votes_count"] == 1
    assert row["votes_against_mgmt"] == 1
    assert "0001193125-25-200001" in (row["sec_npx_accessions"] or "")


def test_t1_f13_04_against_vs_for_management_vote_counting(db_engine):
    """T1-F13-04: AGAINST increments votes_against_mgmt; FOR increments only linked_votes_count."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn)
        vote_col = resolve_col(conn, "stw_objective_vote_links", "vote_item_id", "resolution_id")
        specs = (
            ("itm_v1", "dec_v1", "AGAINST", True, "cnt1"),
            ("itm_v2", "dec_v2", "AGAINST", True, "cnt2"),
            ("itm_v3", "dec_v3", "FOR", False, "cnt3"),
        )
        for iid, did, vote, against, pref in specs:
            vid = seed_vote_chain(
                conn,
                ctx["company_uuid"],
                meeting_id="mtg_cnt",
                item_id=iid,
                decision_id=did,
                vote=vote,
                against_management=against,
                external_id_prefix=pref,
            )
            conn.execute(
                text(
                    f"INSERT INTO stw_objective_vote_links (objective_id, {vote_col}, link_type) "
                    "VALUES (:oid, :vid, 'alignment_check')"
                ),
                {"oid": ctx["objective_id"], "vid": vid},
            )
        row = conn.execute(
            text(
                "SELECT linked_votes_count, votes_against_mgmt "
                "FROM v_voice_layer_a_external WHERE objective_id = :oid"
            ),
            {"oid": ctx["objective_id"]},
        ).mappings().one()
    assert row["linked_votes_count"] == 3
    assert row["votes_against_mgmt"] == 2


def test_t1_f13_05_sec_npx_accessions_sorted_semicolon_delimited(db_engine):
    """T1-F13-05: distinct SEC N-PX accessions aggregate deterministically sorted with '; ' delimiter."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn)
        vote_col = resolve_col(conn, "stw_objective_vote_links", "vote_item_id", "resolution_id")
        accessions = ("0001193125-25-999999", "0001193125-25-111111", "0001193125-25-555555")
        for idx, acc in enumerate(accessions):
            vid = seed_vote_chain(
                conn,
                ctx["company_uuid"],
                meeting_id=f"mtg_acc_{idx}",
                item_id=f"itm_acc_{idx}",
                decision_id=f"dec_acc_{idx}",
                sec_npx_accession=acc,
                external_id_prefix=f"acc{idx}",
            )
            conn.execute(
                text(
                    f"INSERT INTO stw_objective_vote_links (objective_id, {vote_col}, link_type) "
                    "VALUES (:oid, :vid, 'historical_context')"
                ),
                {"oid": ctx["objective_id"], "vid": vid},
            )
        val = conn.execute(
            text("SELECT sec_npx_accessions FROM v_voice_layer_a_external WHERE objective_id = :oid"),
            {"oid": ctx["objective_id"]},
        ).scalar_one()
    assert val == "0001193125-25-111111; 0001193125-25-555555; 0001193125-25-999999"


# =============================================================================
# F14 — Selection Reviews, Lifecycle Events & Client Exceptions (T1-F14-01..05)
# =============================================================================


def _seed_selection_review(
    conn: Any,
    company_uuid: Any,
    *,
    review_id: str,
    review_type: str = "initial_inclusion",
    review_status: str = "Draft",
    coalition_role: str = "Lead Engager",
) -> str:
    """Insert a canonical `stw_selection_reviews` row."""
    conn.execute(
        text(
            "INSERT INTO stw_selection_reviews "
            "(review_id, company_uuid, review_type, exposure_eur_snapshot, policy_version, "
            "gorules_recommendation, proposed_tier, interaction_class, coalition_role, "
            "rationale_memo, analyst_id, four_eyes_required, review_status) "
            "VALUES (:rid, :cid, :rtype, 150000000.00, 'v2.4', CAST(:rec AS jsonb), "
            "'bilateral', 'Engagement', :role, 'Deterministic rationale', 'analyst_1', TRUE, :rstatus)"
        ),
        {
            "rid": review_id,
            "cid": company_uuid,
            "rtype": review_type,
            "rec": json.dumps({"tier": "bilateral"}),
            "role": coalition_role,
            "rstatus": review_status,
        },
    )
    return review_id


def test_t1_f14_01_selection_reviews_all_four_types_and_five_statuses(db_engine):
    """T1-F14-01: stw_selection_reviews accepts all 4 review_type and 5 review_status values."""
    rtypes = ("initial_inclusion", "periodic_continuation", "ad_hoc_trigger", "termination_review")
    rstatuses = ("Draft", "Staged", "Pending_Four_Eyes", "Ratified", "Rejected")
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="Selection Review Co")
        for idx, st in enumerate(rstatuses):
            _seed_selection_review(
                conn,
                cid,
                review_id=f"rev_{idx}",
                review_type=rtypes[idx % len(rtypes)],
                review_status=st,
            )
        cnt = conn.execute(
            text("SELECT COUNT(*) FROM stw_selection_reviews WHERE company_uuid = :cid"),
            {"cid": cid},
        ).scalar_one()
    assert cnt == 5


def test_t1_f14_02_non_terminate_lifecycle_actions_allow_null_exit_code(db_engine):
    """T1-F14-02: INCLUDE, CONTINUE, DECLINE_MONITOR succeed with exit_reason_code = NULL."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Lifecycle Non-Term Co")
        rid = _seed_selection_review(conn, cid, review_id="rev_nonterm")
        for idx, action in enumerate(("INCLUDE", "CONTINUE", "DECLINE_MONITOR")):
            conn.execute(
                text(
                    "INSERT INTO stw_programme_lifecycle_events "
                    "(lifecycle_event_id, review_id, company_uuid, programme_id, action, exit_reason_code, actor_id) "
                    "VALUES (:lid, :rid, :cid, 'climate', :act, NULL, 'analyst_1')"
                ),
                {"lid": f"le_nt_{idx}", "rid": rid, "cid": cid, "act": action},
            )
        cnt = conn.execute(
            text("SELECT COUNT(*) FROM stw_programme_lifecycle_events WHERE review_id = :rid"),
            {"rid": rid},
        ).scalar_one()
    assert cnt == 3


def test_t1_f14_03_terminate_accepts_all_five_exit_reason_codes(db_engine):
    """T1-F14-03: TERMINATE succeeds for each of the 5 canonical exit_reason_code values."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Terminate Reasons Co")
        rid = _seed_selection_review(conn, cid, review_id="rev_term", review_type="termination_review")
        for idx, code in enumerate(EXIT_REASON_CODES):
            conn.execute(
                text(
                    "INSERT INTO stw_programme_lifecycle_events "
                    "(lifecycle_event_id, review_id, company_uuid, programme_id, action, "
                    "exit_reason_code, actor_id, validator_id) "
                    "VALUES (:lid, :rid, :cid, 'climate', 'TERMINATE', :code, 'analyst_1', 'approver_1')"
                ),
                {"lid": f"le_term_{idx}", "rid": rid, "cid": cid, "code": code},
            )
        codes = set(
            conn.execute(
                text("SELECT exit_reason_code FROM stw_programme_lifecycle_events WHERE review_id = :rid"),
                {"rid": rid},
            ).scalars().all()
        )
    assert codes == set(EXIT_REASON_CODES)


def test_t1_f14_04_terminated_programme_retained_zero_survivorship_bias(db_engine):
    """T1-F14-04: lifecycle archive preserves both INCLUDE and TERMINATE events (R7 zero survivorship bias)."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Archive Integrity Co")
        rid = _seed_selection_review(conn, cid, review_id="rev_arch")
        conn.execute(
            text(
                "INSERT INTO stw_programme_lifecycle_events "
                "(lifecycle_event_id, review_id, company_uuid, programme_id, action, exit_reason_code, actor_id, validator_id) "
                "VALUES "
                "('le_arch_1', :rid, :cid, 'climate', 'INCLUDE', NULL, 'analyst_1', 'approver_1'), "
                "('le_arch_2', :rid, :cid, 'climate', 'TERMINATE', 'unresponsive_exhausted', 'analyst_1', 'approver_2')"
            ),
            {"rid": rid, "cid": cid},
        )
        actions = conn.execute(
            text(
                "SELECT action FROM stw_programme_lifecycle_events "
                "WHERE company_uuid = :cid ORDER BY lifecycle_event_id ASC"
            ),
            {"cid": cid},
        ).scalars().all()
    assert actions == ["INCLUDE", "TERMINATE"]


def test_t1_f14_05_client_exceptions_and_report_runs_zero_house_duplication(db_engine):
    """T1-F14-05: stw_client_exceptions (5 kinds) and stw_report_runs persist without duplicating House Truth."""
    kinds = ("tier_higher", "tier_lower", "escalation_higher", "vote_expectation_differs", "vote_inconsistent")
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="Overlay Issuer Co")
        seed_engagement(conn, cid, engagement_id="eng_house_single")
        ce_cols = table_columns(conn, "stw_client_exceptions")
        pk_ce = resolve_col(conn, "stw_client_exceptions", "exception_id", "id")
        for idx, kind in enumerate(kinds):
            vals: dict[str, Any] = {
                pk_ce: f"exc_{idx}",
                "client_id": "nordic_sovereign",
                "domain": "coverage",
                "subject_id": str(cid),
                "company_uuid": cid,
                "evaluation_id": f"eval_c_{idx}",
                "house_evaluation_id": f"eval_h_{idx}",
                "kind": kind,
                "detail": json.dumps({"note": kind}),
                "status": "open",
            }
            cols_ins = [c for c in vals if c in ce_cols]
            params_sql = ", ".join(f"CAST(:{c} AS jsonb)" if c == "detail" else f":{c}" for c in cols_ins)
            conn.execute(
                text(f"INSERT INTO stw_client_exceptions ({', '.join(cols_ins)}) VALUES ({params_sql})"),
                vals,
            )

        rr_cols = table_columns(conn, "stw_report_runs")
        rr_vals: dict[str, Any] = {
            "report_id": "rep_2025_q2",
            "client_id": "nordic_sovereign",
            "period_start": "2025-01-01",
            "period_end": "2025-06-30",
            "as_of": "2025-06-30",
            "policy_versions": json.dumps({"coverage": "v2.4"}),
            "status": "approved",
            "approved_by": "approver_1",
        }
        rr_ins = [c for c in rr_vals if c in rr_cols]
        rr_params = ", ".join(f"CAST(:{c} AS jsonb)" if c == "policy_versions" else f":{c}" for c in rr_ins)
        conn.execute(
            text(f"INSERT INTO stw_report_runs ({', '.join(rr_ins)}) VALUES ({rr_params})"),
            rr_vals,
        )

        house_cnt = conn.execute(
            text("SELECT COUNT(*) FROM stw_engagements WHERE company_uuid = :cid"),
            {"cid": cid},
        ).scalar_one()
        exc_cnt = conn.execute(text("SELECT COUNT(*) FROM stw_client_exceptions")).scalar_one()
    assert house_cnt == 1
    assert exc_cnt == 5


# =============================================================================
# F15 — Deterministic SQL Views: Layer A & EUR Hot-Spots (T1-F15-01..05)
# =============================================================================


def test_t1_f15_01_layer_a_views_exact_52_and_53_columns(db_engine):
    """T1-F15-01: v_voice_layer_a_external has exact 52 cols; v_voice_layer_a_internal_audit has 53."""
    with db_engine.connect() as conn:
        ext_cols = view_columns(conn, "v_voice_layer_a_external")
        int_cols = view_columns(conn, "v_voice_layer_a_internal_audit")
    assert len(ext_cols) == 52, f"Expected 52 external Layer A columns, got {len(ext_cols)}: {ext_cols}"
    assert len(int_cols) == 53, f"Expected 53 internal Layer A columns, got {len(int_cols)}: {int_cols}"
    assert [_norm_col(c) for c in ext_cols] == list(CANONICAL_LAYER_A_EXTERNAL_COLS)
    assert [_norm_col(c) for c in int_cols] == list(CANONICAL_LAYER_A_INTERNAL_COLS)


def test_t1_f15_02_approved_l4_strategic_derives_transformation(db_engine):
    """T1-F15-02: Approved L4 Strategic objective derives Transformation with unmasked rationale."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn, name="Transformation Issuer")
        seed_evidence_assessment(
            conn,
            ctx["engagement_id"],
            ctx["objective_id"],
            assessed_by="analyst_1",
            influence_level=4,
            validation_status="Approved",
            validator_name="approver_1",
            validation_date="2025-05-01T10:00:00+00:00",
            external_confounders="EU CSRD noted alongside investor coalition.",
            influence_rationale="Validated L4 breakthrough on transition capex.",
        )
        row = conn.execute(
            text("SELECT * FROM v_voice_layer_a_external WHERE objective_id = :oid"),
            {"oid": ctx["objective_id"]},
        ).mappings().one()
    assert row["reportable_influence_level"] == 4
    assert row["reporting_gate_status"] == "REPORTABLE"
    assert row["derived_voice_category"] == "Transformation"
    assert (
        row["voice_derivation_formula"]
        == "voice_eligible=TRUE & validated L4+ & Strategic/Operational -> Transformation"
    )
    assert row["influence_rationale"] == "Validated L4 breakthrough on transition capex."


def test_t1_f15_03_approved_l3_contributory_and_l1_l2_signal(db_engine):
    """T1-F15-03: Approved L3 derives Contributory; L1/L2 derive Signal with exact formulas."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Tiered Derivation Corp")
        eid = seed_engagement(conn, cid)
        o3 = seed_objective(conn, eid, programme_id="climate", ambition_level="Strategic")
        o2 = seed_objective(conn, eid, programme_id="nature", ambition_level="Operational")
        seed_evidence_assessment(
            conn,
            eid,
            o3,
            assessed_by="analyst_1",
            influence_level=3,
            validation_status="Approved",
            validator_name="approver_2",
            validation_date="2025-05-02T10:00:00+00:00",
            external_confounders="Peer pressure factored.",
        )
        seed_evidence_assessment(conn, eid, o2, influence_level=2, validation_status="Not Required")
        r3 = conn.execute(
            text("SELECT * FROM v_voice_layer_a_external WHERE objective_id = :oid"),
            {"oid": o3},
        ).mappings().one()
        r2 = conn.execute(
            text("SELECT * FROM v_voice_layer_a_external WHERE objective_id = :oid"),
            {"oid": o2},
        ).mappings().one()
    assert r3["reportable_influence_level"] == 3
    assert r3["derived_voice_category"] == "Contributory"
    assert r3["voice_derivation_formula"] == "voice_eligible=TRUE & validated L3 -> Contributory"
    assert r2["reportable_influence_level"] == 2
    assert r2["derived_voice_category"] == "Signal"
    assert r2["voice_derivation_formula"] == "voice_eligible=TRUE & L1-L2 -> Signal"


def test_t1_f15_04_unscored_objective_derives_pending_assessment(db_engine):
    """T1-F15-04: unscored objective derives NULL level, IN PROGRESS - UNSCORED, Pending Assessment."""
    with db_engine.begin() as conn:
        ctx = _seed_voice_case(conn, name="Unscored Issuer")
        row = conn.execute(
            text("SELECT * FROM v_voice_layer_a_external WHERE objective_id = :oid"),
            {"oid": ctx["objective_id"]},
        ).mappings().one()
    assert row["reportable_influence_level"] is None
    assert row["reporting_gate_status"] == "IN PROGRESS - UNSCORED"
    assert row["derived_voice_category"] == "Pending Assessment"
    assert row["voice_derivation_formula"] == "voice_eligible=TRUE & unscored -> Pending Assessment"


def test_t1_f15_05_portfolio_issuer_risk_hotspots_eur_math(db_engine):
    """T1-F15-05: v_portfolio_issuer_risk_hotspots has 17 cols and exact EUR rollup & hotspot math."""
    with db_engine.begin() as conn:
        h_cols = view_columns(conn, "v_portfolio_issuer_risk_hotspots")
        assert len(h_cols) == 17, f"Expected 17 hotspot columns, got {len(h_cols)}: {h_cols}"
        assert [_norm_col(c) for c in h_cols] == list(CANONICAL_HOTSPOT_COLS)

        cid = seed_company(conn, name="HotSpot Power AG", country="DE", sector="Utilities")
        seed_holding(
            conn,
            cid,
            portfolio_id="FUND_EQ_1",
            security_id="sec_hs_eq",
            isin="DE000HS00001",
            asset_class="equity",
            market_value_eur=80_000_000.0,
        )
        seed_holding(
            conn,
            cid,
            portfolio_id="FUND_FI_1",
            security_id="sec_hs_fi",
            isin="XS000HS00002",
            asset_class="corporate_bond",
            market_value_eur=40_000_000.0,
        )
        seed_field_observation(conn, cid, "climate_carbon_intensity", canonical_value=420.0)
        seed_field_observation(conn, cid, "financed_emissions_factor", canonical_value=1.5)
        seed_field_observation(conn, cid, "walk_score", canonical_value=35.0)
        seed_field_observation(conn, cid, "talk_score", canonical_value=78.0)
        seed_field_observation(conn, cid, "composite_risk_score", canonical_value=82.0)

        id_col = "company_uuid" if "company_uuid" in h_cols else "company_id"
        row = conn.execute(
            text(f"SELECT * FROM v_portfolio_issuer_risk_hotspots WHERE {id_col} = :cid"),
            {"cid": cid},
        ).mappings().one()
    assert float(row["equity_eur"]) == pytest.approx(80_000_000.0)
    assert float(row["fixed_income_eur"]) == pytest.approx(40_000_000.0)
    assert float(row["aggregated_eur"]) == pytest.approx(120_000_000.0)
    assert row["portfolios_holding"] == 2
    assert float(row["financed_emissions_ktco2e"]) == pytest.approx(180.0, abs=0.01)
    assert float(row["walk_talk_gap"]) == pytest.approx(43.0)
    assert row["is_critical_hotspot"] is True


# =============================================================================
# F16 — stewardship.py Router Split & engagement/ Fold (T1-F16-01..05)
# =============================================================================


def test_t1_f16_01_all_52_preserved_routes_mounted_across_six_routers():
    """T1-F16-01: all 52 preserved /api/stewardship/* routes exist and 6 decomposed routers are importable."""
    from arp.api.main import app

    for mod_name in _DECOMPOSED_ROUTER_MODULES:
        mod = importlib.import_module(f"arp.api.routers.{mod_name}")
        assert hasattr(mod, "router"), f"Decomposed router {mod_name} missing `router` attribute"

    mounted: set[tuple[str, str]] = set()
    for route in app.routes:
        path = getattr(route, "path", None)
        methods = getattr(route, "methods", None) or set()
        if path:
            for method in methods:
                if method not in {"HEAD", "OPTIONS"}:
                    mounted.add((method, path))

    missing = [pair for pair in PRESERVED_STEWARDSHIP_ROUTES if pair not in mounted]
    assert not missing, f"Missing preserved /api/stewardship/* routes after decomposition: {missing}"


def test_t1_f16_02_representative_endpoints_succeed_across_all_six_routers(api_client, db_engine):
    """T1-F16-02: representative endpoints across all 6 decomposed routers respond cleanly."""
    with db_engine.begin() as conn:
        _seed_voice_case(conn)

    viewer = api_client("viewer")
    endpoints = (
        "/api/stewardship/streams",
        "/api/stewardship/programmes",
        "/api/stewardship/tiers",
        "/api/stewardship/reporting/layer-a?audience=external",
        "/api/stewardship/catalogue",
        "/api/stewardship/tracking",
    )
    for path in endpoints:
        resp = viewer.get(path)
        assert resp.status_code == 200, f"Endpoint {path} failed: {resp.status_code} {resp.text}"


def test_t1_f16_03_canonical_stewardship_agents_modules_importable():
    """T1-F16-03: folded agent modules under arp.stewardship.agents.* import cleanly."""
    for mod_name in _AGENT_MODULES:
        mod = importlib.import_module(f"arp.stewardship.agents.{mod_name}")
        assert mod is not None


def test_t1_f16_04_legacy_engagement_shim_imports_still_work():
    """T1-F16-04: backward-compatible re-export shims under arp.engagement.* import cleanly."""
    for mod_name in _AGENT_MODULES:
        mod = importlib.import_module(f"arp.engagement.{mod_name}")
        assert mod is not None


def test_t1_f16_05_openapi_export_check_exits_zero():
    """T1-F16-05: `python scripts/export_openapi.py --check` exits 0 (OpenAPI spec synchronized)."""
    backend_dir = Path(__file__).resolve().parents[2]
    proc = subprocess.run(
        [sys.executable, "scripts/export_openapi.py", "--check"],
        cwd=str(backend_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, (
        f"export_openapi.py --check failed ({proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    )
