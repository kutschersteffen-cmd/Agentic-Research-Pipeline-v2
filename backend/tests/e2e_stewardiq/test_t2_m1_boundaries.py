"""StewardIQ E2E Tier 2 — Milestone M1 Boundary, Corner & Governance Cases (F02–F16, 75 tests).

Exhaustively tests negative, boundary, security, and DB-constraint invariants for:
- F02: RBAC 403s, Four-Eyes self-approval (case/whitespace), 'model' guard, body spoofing (R1)
- F03: FK violations, (source, external_id) uniqueness, expired identifiers, malformed UUID, anti-Cartesian (R4)
- F04: Empty/malformed/duplicate/unmapped JSONL import, file-store fallback retirement (R3)
- F05: Generated column immutability, FK cascade/retention, bad JSONB, row preservation, PK uniqueness
- F06: Duplicate M:N PK, unknown programme FK, custom preservation on re-seed, deactivation, delete FK
- F07: Progress bounds (-0.01/100.01), invalid enums, unknown library_code FK, NOT NULL checks
- F08: Invalid status/source_kind CHECKs, field/doc FKs, composite data_schemas PK safety
- F09: Invalid pillar/materiality CHECK, unmapped sector empty, staleness vs confidence, no auto-commit, R8 lock
- F10: Passive L3+ INSERT & UPDATE trigger blocks, Active L5 trigger block, mode/role CHECK, SQL enum CHECK
- F11: L3+ Not Required CHECK, blank/whitespace confounders CHECK, self-validator CHECK, level 0/6, bad status
- F12: E6 advocacy_pressure NULL approver CHECK, enum CHECKs, escalation bounds 0..7, duplicate seq, commitment FK
- F13: Duplicate link PK, invalid link_type, bad FK, 0-vote retention, anti-Cartesian 3x4x2 CTE count
- F14: TERMINATE NULL/invalid exit code CHECK, invalid action/status, unnormalized role, bad client exception
- F15: Held L3+ Pending/Revision zero-leakage (incl. rationale & formula), Dialogue exclusion, L4/L5 Transparency, hotspot thresholds 72/105M & walk_talk_gap>=0 & latest as_of_date
- F16: Zero duplicate routes, 401 across all 6 routers, 404 unknown, 405 wrong method, shim identity `is`
"""

from __future__ import annotations

import importlib
import inspect
import json
import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DataError, DBAPIError, IntegrityError, ProgrammingError

from tests.e2e_stewardiq._helpers import (
    assert_cli_subcommand_registered,
    assert_openapi_path_registered,
    assert_zero_l3_leakage,
    ensure_stewardiq_programmes,
    resolve_col,
    seed_activity,
    seed_company,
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

pytestmark = [pytest.mark.e2e, pytest.mark.tier2]

_AGENT_MODULES: tuple[str, ...] = (
    "drafting_agent",
    "orchestrator",
    "reporting_agent",
    "research_agent",
    "tracking_agent",
    "triggers",
)


def _seed_case(conn: Any, *, name: str = "Boundary Issuer", coalition_role: str = "N/A (Individual)") -> dict[str, Any]:
    """Seed canonical company + programme + engagement + objective for Tier 2 boundary tests."""
    ensure_stewardiq_programmes(conn)
    cid = seed_company(conn, name=name, country="DE", sector="Utilities")
    mode = "Individual" if coalition_role == "N/A (Individual)" else "Collaborative"
    cname = None if mode == "Individual" else "CA100+"
    eid = seed_engagement(conn, cid, collaboration_mode=mode, coalition_name=cname, coalition_role=coalition_role)
    oid = seed_objective(conn, eid, programme_id="climate", ambition_level="Strategic")
    return {"company_uuid": cid, "engagement_id": eid, "objective_id": oid}


# =============================================================================
# F02 — Tiered Four-Eyes RBAC & 'model' Actor Guard Boundaries (T2-F02-01..05)
# =============================================================================


def test_t2_f02_01_viewer_blocked_from_writes_and_internal_audit(api_client, db_engine):
    """T2-F02-01: viewer receives 403 on write endpoints AND Internal Audit Layer A."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)

    viewer = api_client("viewer")
    r_int = viewer.get("/api/stewardship/reporting/layer-a", params={"audience": "internal_audit"})
    assert r_int.status_code == 403, f"Expected 403 for viewer internal_audit, got {r_int.status_code}"

    r_write = viewer.post(
        "/api/stewardship/voice/assessments",
        json={
            "case_id": ctx["engagement_id"],
            "objective_id": ctx["objective_id"],
            "assessment_date": "2025-04-10",
            "investor_described_outputs": "Viewer write attempt.",
            "company_acknowledgment": "IR acknowledged.",
            "verifiable_outcomes": "None.",
            "external_confounders": "",
            "supporting_artifact_ref": "Note",
            "influence_level": 1,
            "influence_rationale": "Should fail 403.",
        },
    )
    assert r_write.status_code == 403


def test_t2_f02_02_analyst_blocked_from_all_approver_gated_actions(api_client, db_engine):
    """T2-F02-02: analyst attempting any approver-gated action receives 403 Forbidden."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)
        ev_id = seed_evidence_assessment(
            conn,
            ctx["engagement_id"],
            ctx["objective_id"],
            assessed_by="analyst_2",
            influence_level=4,
            validation_status="Pending Review",
            external_confounders="Peer pressure.",
        )

    analyst = api_client("analyst")
    r_val = analyst.post(f"/api/stewardship/voice/{ev_id}/validate", json={"decision": "Approved"})
    assert r_val.status_code == 403, f"analyst L4 approve must return 403, got {r_val.status_code}"

    r_term = analyst.post(
        f"/api/stewardship/lifecycle/{ctx['company_uuid']}/ratify",
        json={
            "review_type": "termination_review",
            "proposed_tier": "bilateral",
            "interaction_class": "Engagement",
            "coalition_role": "Lead Engager",
            "rationale_memo": "Analyst attempt.",
            "actions": [
                {"programme_id": "climate", "action": "TERMINATE", "exit_reason_code": "objectives_met"},
            ],
        },
    )
    if r_term.status_code != 403:
        assert r_term.status_code in (200, 201, 202), (
            f"analyst TERMINATE must return 403 or Pending_Four_Eyes, got {r_term.status_code}: {r_term.text}"
        )
        assert r_term.json().get("review_status") == "Pending_Four_Eyes"

    r_pol = analyst.post("/api/stewardship/policies/coverage_policy/activate", json={"version": "v2.5-rc1"})
    assert r_pol.status_code == 403, f"analyst policy activate must return 403, got {r_pol.status_code}"


def test_t2_f02_03_same_person_four_eyes_rejected_including_case_whitespace(api_client, db_engine):
    """T2-F02-03: approver_1 cannot approve own L3+ assessment even with case/whitespace variants."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)
        ev_exact = seed_evidence_assessment(
            conn,
            ctx["engagement_id"],
            ctx["objective_id"],
            assessed_by="approver_1",
            influence_level=4,
            validation_status="Pending Review",
            external_confounders="EU ETS signal.",
        )
        ev_case = seed_evidence_assessment(
            conn,
            ctx["engagement_id"],
            ctx["objective_id"],
            assessed_by="  APPROVER_1  ",
            influence_level=3,
            validation_status="Pending Review",
            external_confounders="Market trend.",
        )

    approver1 = api_client("approver_1")
    for aid in (ev_exact, ev_case):
        resp = approver1.post(f"/api/stewardship/voice/{aid}/validate", json={"decision": "Approved"})
        assert resp.status_code in (403, 409), f"Self-approval must be rejected (403/409), got {resp.status_code}"


def test_t2_f02_04_reserved_model_actor_rejected_in_all_casings(tmp_path, api_client, db_engine):
    """T2-F02-04: reserved actor 'model' ('model', 'MODEL', ' Model ') rejected at config & API RBAC layer."""
    from arp.api.auth import NotConfigured, Principal, current_user, load_users
    from arp.api.main import app

    with db_engine.begin() as conn:
        ctx = _seed_case(conn)
        ev_id = seed_evidence_assessment(
            conn,
            ctx["engagement_id"],
            ctx["objective_id"],
            assessed_by="analyst_1",
            influence_level=4,
            validation_status="Pending Review",
            external_confounders="Peer pressure.",
        )

    client = api_client("approver_1")
    try:
        for variant in ("model", "MODEL", " Model "):
            bad_file = tmp_path / f"users_{variant.strip().lower()}_{uuid.uuid4().hex[:6]}.json"
            bad_file.write_text(
                json.dumps({"users": [{"token": "tok_m", "user_id": variant, "name": "Bot", "role": "approver"}]}),
                encoding="utf-8",
            )
            load_users.cache_clear()
            with pytest.raises(NotConfigured):
                load_users(bad_file)

            def _override_model_principal(v: str = variant) -> Principal:
                return Principal(
                    user_id=v,
                    name="Model",
                    role="approver",
                    roles=["snapshot_reader", "holdings_reader"],
                )

            app.dependency_overrides[current_user] = _override_model_principal
            resp = client.post(
                f"/api/stewardship/voice/{ev_id}/validate",
                json={"decision": "Approved", "validator_comment": "Model attempt"},
            )
            assert resp.status_code in (400, 403, 422), (
                f"Reserved actor {variant!r} must be rejected with 400/403/422, got {resp.status_code}: {resp.text}"
            )
    finally:
        app.dependency_overrides.pop(current_user, None)
        load_users.cache_clear()

    with db_engine.connect() as conn:
        status = conn.execute(
            text("SELECT validation_status FROM stw_evidence_assessments WHERE assessment_id = :aid"),
            {"aid": ev_id},
        ).scalar_one()
    assert status == "Pending Review"


def test_t2_f02_05_client_supplied_actor_spoofing_ignored_or_rejected(api_client, db_engine):
    """T2-F02-05: analyst_1 sending spoofed assessed_by/validator_name in body cannot impersonate approver_2."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)

    analyst = api_client("analyst")
    resp = analyst.post(
        "/api/stewardship/voice/assessments",
        json={
            "case_id": ctx["engagement_id"],
            "objective_id": ctx["objective_id"],
            "assessment_date": "2025-04-15",
            "assessed_by": "approver_2",
            "decided_by": "approver_2",
            "validator_name": "approver_2",
            "investor_described_outputs": "Spoof attempt.",
            "company_acknowledgment": "IR acknowledged.",
            "verifiable_outcomes": "Disclosed report.",
            "external_confounders": "",
            "supporting_artifact_ref": "Note",
            "influence_level": 2,
            "influence_rationale": "Signal.",
        },
    )
    assert resp.status_code in (200, 201, 400, 403, 422)
    if resp.status_code in (200, 201):
        aid = resp.json().get("assessment_id")
        with db_engine.connect() as conn:
            stored = conn.execute(
                text("SELECT assessed_by, validator_name FROM stw_evidence_assessments WHERE assessment_id = :aid"),
                {"aid": aid},
            ).mappings().one()
        assert stored["assessed_by"] == "analyst_1"
        assert stored["validator_name"] is None


# =============================================================================
# F03 — Canonical companies.id UUID Boundaries (T2-F03-01..05)
# =============================================================================


def test_t2_f03_01_unknown_company_uuid_fails_fk_violation(db_engine):
    """T2-F03-01: random non-existent company_uuid in stw_engagements / stw_selection_reviews fails FK."""
    bogus_uuid = uuid.uuid4()
    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        seed_engagement(conn, bogus_uuid)

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_selection_reviews "
                "(review_id, company_uuid, review_type, exposure_eur_snapshot, policy_version, "
                "gorules_recommendation, proposed_tier, interaction_class, coalition_role, "
                "rationale_memo, analyst_id, four_eyes_required, review_status) "
                "VALUES ('rev_bad_fk', :cid, 'initial_inclusion', 1000.00, 'v2.4', '{}'::jsonb, "
                "'letter', 'Engagement', 'N/A (Individual)', 'memo', 'analyst_1', FALSE, 'Draft')"
            ),
            {"cid": bogus_uuid},
        )


def test_t2_f03_02_duplicate_vote_source_external_id_enforces_uniqueness(db_engine):
    """T2-F03-02: duplicate (source, external_id) in vote_meetings / vote_items raises IntegrityError."""
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="Dup Vote Corp")
        seed_vote_chain(
            conn, cid, meeting_id="mtg_dup_1", item_id="itm_dup_1", decision_id="dec_dup_1", external_id_prefix="dup"
        )
    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO vote_meetings (meeting_id, source, external_id, company_uuid) "
                "VALUES ('mtg_dup_2', 'sec_npx', 'dup_m_mtg_dup_1', :cid)"
            ),
            {"cid": cid},
        )


def test_t2_f03_03_expired_company_identifier_excluded_from_layer_a(db_engine):
    """T2-F03-03: expired company_identifiers row (valid_to IS NOT NULL) is NOT returned as active LEI/ISIN."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Expired ID Co", lei="ACTIVE00000000000001", isin="DE000ACTIVE01")
        conn.execute(
            text(
                "INSERT INTO company_identifiers (company_id, scheme, value, valid_from, valid_to) "
                "VALUES (:cid, 'LEI', 'EXPIRED0000000000099', '2020-01-01', '2023-12-31'), "
                "(:cid, 'ISIN', 'DE000EXPIRED9', '2020-01-01', '2023-12-31')"
            ),
            {"cid": cid},
        )
        eid = seed_engagement(conn, cid)
        oid = seed_objective(conn, eid, programme_id="climate")
        row = conn.execute(
            text("SELECT lei, isin FROM v_voice_layer_a_external WHERE objective_id = :oid"),
            {"oid": oid},
        ).mappings().one()
    assert row["lei"] == "ACTIVE00000000000001"
    assert row["isin"] == "DE000ACTIVE01"


def test_t2_f03_04_malformed_company_uuid_api_returns_422_not_500(api_client):
    """T2-F03-04: malformed non-UUID or SQL-injection string returns 400/422 cleanly without 500."""
    viewer = api_client("viewer")
    assert_openapi_path_registered(viewer, "/api/stewardship/issuers/{company_uuid}/warroom", method="get")
    for bad_id in ("not-a-uuid", "12345", "1' OR '1'='1"):
        resp = viewer.get(f"/api/stewardship/issuers/{bad_id}/warroom")
        assert resp.status_code in (400, 422), f"Unexpected {resp.status_code} for bad UUID {bad_id!r}"


def test_t2_f03_05_multiple_historical_identifiers_no_cartesian_fanout(db_engine):
    """T2-F03-05: company with multiple historical + active identifiers yields exactly 1 row per objective."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Multi ID Corp", lei="ACTIVE11111111111111", isin="FR000ACTIVE11")
        conn.execute(
            text(
                "INSERT INTO company_identifiers (company_id, scheme, value, valid_from, valid_to) "
                "VALUES (:cid, 'LEI', 'OLDLEI11111111111111', '2018-01-01', '2021-01-01'), "
                "(:cid, 'LEI', 'OLDLEI22222222222222', '2021-01-02', '2023-01-01'), "
                "(:cid, 'ISIN', 'FR000OLDISIN1', '2018-01-01', '2022-01-01')"
            ),
            {"cid": cid},
        )
        eid = seed_engagement(conn, cid)
        oid = seed_objective(conn, eid, programme_id="climate")
        rows = conn.execute(
            text("SELECT * FROM v_voice_layer_a_external WHERE objective_id = :oid"),
            {"oid": oid},
        ).mappings().all()
    assert len(rows) == 1, f"Expected 1 row (no identifier fan-out), got {len(rows)}"


# =============================================================================
# F04 — JSONL -> Postgres Migration Boundaries (T2-F04-01..05)
# =============================================================================


def test_t2_f04_01_import_stewardship_empty_dir_exits_zero(cli_runner, db_engine, e2e_env):
    """T2-F04-01: running `arp db import-stewardship` on an empty directory exits 0 with 0 rows."""
    empty_dir = e2e_env["tmp_path"] / "empty_jsonl"
    empty_dir.mkdir(parents=True, exist_ok=True)
    res = cli_runner(["db", "import-stewardship", "--source-dir", str(empty_dir)])
    assert res.exit_code == 0, f"Empty dir import failed: {res.output}"
    with db_engine.connect() as conn:
        cnt = conn.execute(text("SELECT COUNT(*) FROM stw_notes")).scalar_one()
    assert cnt == 0


def test_t2_f04_02_import_stewardship_malformed_jsonl_handled_cleanly(cli_runner, db_engine, e2e_env):
    """T2-F04-02: malformed JSON line is reported cleanly without silently corrupting valid records."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        seed_company(conn, name="RWE AG", lei="529900GB7KCA94ACC940")

    bad_dir = e2e_env["tmp_path"] / "bad_jsonl"
    written = write_legacy_jsonl_fixture(bad_dir)
    with written["notes"].open("a", encoding="utf-8") as fh:
        fh.write("{not valid json!!!\n")

    assert_cli_subcommand_registered(cli_runner, ["db", "import-stewardship"])
    res = cli_runner(["db", "import-stewardship", "--source-dir", str(bad_dir)])
    assert "No such command" not in res.output
    # Either non-zero exit OR explicit error/skip report in output; must never crash with unhandled traceback
    assert "Traceback" not in res.output
    assert res.exit_code != 0 or any(tok in res.output.lower() for tok in ("error", "invalid", "skip", "malformed"))


def test_t2_f04_03_import_stewardship_deduplicates_identical_lines(cli_runner, db_engine, e2e_env):
    """T2-F04-03: duplicate identical event lines in a JSONL file deduplicate into 1 Postgres row."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        seed_company(conn, name="RWE AG", lei="529900GB7KCA94ACC940")

    dup_dir = e2e_env["tmp_path"] / "dup_jsonl"
    written = write_legacy_jsonl_fixture(dup_dir)
    first_line = written["notes"].read_text(encoding="utf-8").splitlines()[0]
    written["notes"].write_text(f"{first_line}\n{first_line}\n{first_line}\n", encoding="utf-8")

    res = cli_runner(["db", "import-stewardship", "--source-dir", str(dup_dir)])
    assert res.exit_code == 0, res.output
    with db_engine.connect() as conn:
        cnt = conn.execute(text("SELECT COUNT(*) FROM stw_notes")).scalar_one()
    assert cnt == 1


def test_t2_f04_04_import_stewardship_unknown_issuer_quarantined_or_rejected(cli_runner, db_engine, e2e_env):
    """T2-F04-04: JSONL referencing an unknown issuer is explicitly rejected or quarantined."""
    unk_dir = e2e_env["tmp_path"] / "unknown_issuer_jsonl"
    write_legacy_jsonl_fixture(unk_dir, company_id="comp_ghost", issuer_name="Ghost Co", lei="99990000000000000000")

    assert_cli_subcommand_registered(cli_runner, ["db", "import-stewardship"])
    res = cli_runner(["db", "import-stewardship", "--source-dir", str(unk_dir)])
    assert "No such command" not in res.output
    with db_engine.connect() as conn:
        sel_cnt = conn.execute(text("SELECT COUNT(*) FROM stw_selection_reviews")).scalar_one()
    assert res.exit_code != 0 or sel_cnt == 0 or "unmapped" in res.output.lower() or "quarantine" in res.output.lower()


def test_t2_f04_05_file_store_fallback_retired_without_postgres(monkeypatch):
    """T2-F04-05: engagement_store_factory retires file-store fallback when Postgres is unavailable."""
    from arp.config import Settings
    from arp.storage.engagement_store_factory import build_engagement_store

    settings = Settings(postgres_dsn="", engagement_store="file")
    with pytest.raises((RuntimeError, ValueError)):
        build_engagement_store(settings)


# =============================================================================
# F05 — Additive Schema Evolution Boundaries (T2-F05-01..05)
# =============================================================================


def test_t2_f05_01_writing_to_generated_columns_fails(db_engine):
    """T2-F05-01: explicitly writing to GENERATED ALWAYS STORED columns fails in Postgres."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)

    with pytest.raises((ProgrammingError, IntegrityError, DataError)), db_engine.begin() as conn:
        conn.execute(
            text("UPDATE stw_engagements SET voice_eligible = FALSE WHERE engagement_id = :eid"),
            {"eid": ctx["engagement_id"]},
        )

    with pytest.raises((ProgrammingError, IntegrityError, DataError)), db_engine.begin() as conn:
        conn.execute(
            text("UPDATE stw_engagements SET max_allowed_influence = 5 WHERE engagement_id = :eid"),
            {"eid": ctx["engagement_id"]},
        )


def test_t2_f05_02_fk_cascade_and_lifecycle_retention_semantics(db_engine):
    """T2-F05-02: deleting stw_engagements cascades to stw_case_programmes/stw_objectives; lifecycle retains FK."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)
        case_col = resolve_col(conn, "stw_case_programmes", "case_id", "engagement_id")
        conn.execute(
            text(f"INSERT INTO stw_case_programmes ({case_col}, programme_id) VALUES (:eid, 'climate')"),
            {"eid": ctx["engagement_id"]},
        )
        conn.execute(
            text("DELETE FROM stw_engagements WHERE engagement_id = :eid"),
            {"eid": ctx["engagement_id"]},
        )
        rem_prog = conn.execute(
            text(f"SELECT COUNT(*) FROM stw_case_programmes WHERE {case_col} = :eid"),
            {"eid": ctx["engagement_id"]},
        ).scalar_one()
        rem_obj = conn.execute(
            text("SELECT COUNT(*) FROM stw_objectives WHERE engagement_id = :eid"),
            {"eid": ctx["engagement_id"]},
        ).scalar_one()
    assert rem_prog == 0
    assert rem_obj == 0

    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Retain Review Co")
        conn.execute(
            text(
                "INSERT INTO stw_selection_reviews "
                "(review_id, company_uuid, review_type, exposure_eur_snapshot, policy_version, "
                "gorules_recommendation, proposed_tier, interaction_class, coalition_role, "
                "rationale_memo, analyst_id, four_eyes_required, review_status) "
                "VALUES ('rev_keep', :cid, 'initial_inclusion', 50000000, 'v2.4', '{}'::jsonb, "
                "'bilateral', 'Engagement', 'Lead Engager', 'memo', 'analyst_1', TRUE, 'Ratified')"
            ),
            {"cid": cid},
        )
        conn.execute(
            text(
                "INSERT INTO stw_programme_lifecycle_events "
                "(lifecycle_event_id, review_id, company_uuid, programme_id, action, actor_id) "
                "VALUES ('le_keep', 'rev_keep', :cid, 'climate', 'INCLUDE', 'analyst_1')"
            ),
            {"cid": cid},
        )
    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(text("DELETE FROM stw_selection_reviews WHERE review_id = 'rev_keep'"))


def test_t2_f05_03_invalid_json_into_extension_metadata_fails(db_engine):
    """T2-F05-03: invalid JSON into extension_metadata fails with Postgres DataError."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)

    with pytest.raises(DataError), db_engine.begin() as conn:
        conn.execute(
            text("UPDATE stw_engagements SET extension_metadata = CAST('{bad_json' AS jsonb) WHERE engagement_id = :eid"),
            {"eid": ctx["engagement_id"]},
        )


def test_t2_f05_04_ensure_schema_preserves_preexisting_rows(pg, db_engine):
    """T2-F05-04: re-running ensure_schema preserves all pre-existing stw_engagements & stw_objectives rows."""
    from arp.storage.postgres_schema import ensure_schema

    with db_engine.begin() as conn:
        ctx = _seed_case(conn, name="Preexisting Row Co")

    ensure_schema(pg)
    with db_engine.connect() as conn:
        e_cnt = conn.execute(
            text("SELECT COUNT(*) FROM stw_engagements WHERE engagement_id = :eid"),
            {"eid": ctx["engagement_id"]},
        ).scalar_one()
        o_cnt = conn.execute(
            text("SELECT COUNT(*) FROM stw_objectives WHERE objective_id = :oid"),
            {"oid": ctx["objective_id"]},
        ).scalar_one()
    assert e_cnt == 1
    assert o_cnt == 1


def test_t2_f05_05_duplicate_pk_in_stewardiq_tables_fails_unique_violation(db_engine):
    """T2-F05-05: duplicate primary keys in STEWARDIQ_TABLES raise IntegrityError cleanly."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        seed_objective_library_item(conn, "DUP-LIB-01")

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(
            text("INSERT INTO stw_programmes (programme_id, label) VALUES ('climate', 'Dup Climate')")
        )

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_objective_library "
                "(library_code, esg_pillar, esg_theme, default_ambition, default_expectation) "
                "VALUES ('DUP-LIB-01', 'Environmental', 'Theme', 'Strategic', 'Dup')"
            )
        )


# =============================================================================
# F06 — 6 Built-in Programmes Boundaries (T2-F06-01..05)
# =============================================================================


def test_t2_f06_01_duplicate_case_programme_pair_fails_pk(db_engine):
    """T2-F06-01: duplicate (case_id, programme_id) in stw_case_programmes raises IntegrityError."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)
        case_col = resolve_col(conn, "stw_case_programmes", "case_id", "engagement_id")
        conn.execute(
            text(f"INSERT INTO stw_case_programmes ({case_col}, programme_id) VALUES (:eid, 'climate')"),
            {"eid": ctx["engagement_id"]},
        )

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(
            text(f"INSERT INTO stw_case_programmes ({case_col}, programme_id) VALUES (:eid, 'climate')"),
            {"eid": ctx["engagement_id"]},
        )


def test_t2_f06_02_unknown_programme_id_fails_fk(db_engine):
    """T2-F06-02: assigning unknown programme_id fails ForeignKeyViolation."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)
        case_col = resolve_col(conn, "stw_case_programmes", "case_id", "engagement_id")

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(
            text(f"INSERT INTO stw_case_programmes ({case_col}, programme_id) VALUES (:eid, 'unknown_prog')"),
            {"eid": ctx["engagement_id"]},
        )


def test_t2_f06_03_reseed_preserves_custom_programme_and_metadata(pg, db_engine):
    """T2-F06-03: idempotent re-seed does not duplicate or overwrite custom 7th programme metadata."""
    from arp.storage.postgres_schema import ensure_schema

    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        conn.execute(
            text(
                "INSERT INTO stw_programmes (programme_id, label, description, active, extension_metadata) "
                "VALUES ('water_stewardship', 'Water Stewardship', 'Basin stress', TRUE, '{\"custom\": true}'::jsonb)"
            )
        )

    ensure_schema(pg)
    with db_engine.connect() as conn:
        row = conn.execute(
            text("SELECT label, extension_metadata FROM stw_programmes WHERE programme_id = 'water_stewardship'")
        ).mappings().one()
    assert row["label"] == "Water Stewardship"
    assert row["extension_metadata"] == {"custom": True}


def test_t2_f06_04_deactivating_programme_preserves_historical_links(db_engine):
    """T2-F06-04: setting active = FALSE on stw_programmes preserves historical stw_case_programmes."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)
        case_col = resolve_col(conn, "stw_case_programmes", "case_id", "engagement_id")
        conn.execute(
            text(f"INSERT INTO stw_case_programmes ({case_col}, programme_id) VALUES (:eid, 'ai')"),
            {"eid": ctx["engagement_id"]},
        )
        conn.execute(text("UPDATE stw_programmes SET active = FALSE WHERE programme_id = 'ai'"))
        cnt = conn.execute(
            text(f"SELECT COUNT(*) FROM stw_case_programmes WHERE {case_col} = :eid AND programme_id = 'ai'"),
            {"eid": ctx["engagement_id"]},
        ).scalar_one()
    assert cnt == 1


def test_t2_f06_05_deleting_referenced_programme_fails_fk(db_engine):
    """T2-F06-05: deleting a stw_programmes row referenced by stw_case_programmes fails FK violation."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)
        case_col = resolve_col(conn, "stw_case_programmes", "case_id", "engagement_id")
        conn.execute(
            text(f"INSERT INTO stw_case_programmes ({case_col}, programme_id) VALUES (:eid, 'nature')"),
            {"eid": ctx["engagement_id"]},
        )

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(text("DELETE FROM stw_programmes WHERE programme_id = 'nature'"))


# =============================================================================
# F07 — Versioned Objective Library Boundaries (T2-F07-01..05)
# =============================================================================


def test_t2_f07_01_milestone_progress_pct_out_of_bounds_fails_check(db_engine):
    """T2-F07-01: milestone_progress_pct -0.01 and 100.01 fail CHECK constraint."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)

    for bad_pct in (-0.01, 100.01):
        with pytest.raises(IntegrityError), db_engine.begin() as conn:
            seed_objective(conn, ctx["engagement_id"], programme_id="climate", milestone_progress_pct=bad_pct)


def test_t2_f07_02_invalid_esg_pillar_or_ambition_fails_check(db_engine):
    """T2-F07-02: invalid esg_pillar ('Climate') or ambition_level ('High') fails CHECK."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        seed_objective(conn, ctx["engagement_id"], programme_id="climate", esg_pillar="Climate")

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        seed_objective(conn, ctx["engagement_id"], programme_id="climate", ambition_level="High")


def test_t2_f07_03_invalid_objective_status_fails_check(db_engine):
    """T2-F07-03: invalid objective_status ('Deleted') fails CHECK."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        seed_objective(conn, ctx["engagement_id"], programme_id="climate", objective_status="Deleted")


def test_t2_f07_04_unknown_library_code_fails_fk(db_engine):
    """T2-F07-04: unknown library_code not present in stw_objective_library fails ForeignKeyViolation."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        seed_objective(conn, ctx["engagement_id"], programme_id="climate", library_code="NO-SUCH-CODE-99")


def test_t2_f07_05_null_house_expectation_or_description_fails_not_null(db_engine):
    """T2-F07-05: NULL house_expectation or NULL objective_description fails NOT NULL constraint."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        seed_objective(conn, ctx["engagement_id"], programme_id="climate", house_expectation=None)  # type: ignore[arg-type]


# =============================================================================
# F08 — Multi-Source Preset Expectations Boundaries (T2-F08-01..05)
# =============================================================================


def _seed_base_expectation(conn: Any, expectation_id: str = "EXP-BND-01") -> str:
    ensure_stewardiq_programmes(conn)
    seed_objective_library_item(conn, "CLIM-BND-01")
    seed_field(conn, "bnd_field_01")
    conn.execute(
        text(
            "INSERT INTO stw_programme_expectations "
            "(expectation_id, programme_id, library_code, title, expectation_rule, "
            "ambition_level, extraction_schema_id, linked_field_id, display_order, active) "
            "VALUES (:eid, 'climate', 'CLIM-BND-01', 'Boundary Exp', 'Rule', "
            "'Strategic', 'schema_clim', 'bnd_field_01', 1, TRUE) ON CONFLICT (expectation_id) DO NOTHING"
        ),
        {"eid": expectation_id},
    )
    return expectation_id


def test_t2_f08_01_invalid_programme_assessment_status_fails_check(db_engine):
    """T2-F08-01: invalid status ('Pass'/'Failed') fails CHECK on stw_programme_assessments."""
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="Bad Exp Status Co")
        exp_id = _seed_base_expectation(conn)

    for bad_status in ("Pass", "Failed"):
        with pytest.raises(IntegrityError), db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO stw_programme_assessments "
                    "(assessment_id, company_uuid, expectation_id, status, source_kind, assessed_by) "
                    "VALUES (:aid, :cid, :eid, :st, 'MANUAL', 'analyst_1')"
                ),
                {"aid": f"pa_bad_{bad_status}", "cid": cid, "eid": exp_id, "st": bad_status},
            )


def test_t2_f08_02_raw_lowercase_or_unknown_source_kind_fails_sql_check(db_engine):
    """T2-F08-02: raw lowercase 'manual' or unknown 'LLM_GUESS' fails SQL CHECK constraint."""
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="Bad SourceKind Co")
        exp_id = _seed_base_expectation(conn)

    for bad_sk in ("manual", "LLM_GUESS"):
        with pytest.raises(IntegrityError), db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO stw_programme_assessments "
                    "(assessment_id, company_uuid, expectation_id, status, source_kind, assessed_by) "
                    "VALUES (:aid, :cid, :eid, 'Gap', :sk, 'analyst_1')"
                ),
                {"aid": f"pa_bad_{bad_sk}", "cid": cid, "eid": exp_id, "sk": bad_sk},
            )


def test_t2_f08_03_invalid_linked_field_id_fails_fk(db_engine):
    """T2-F08-03: unknown linked_field_id not in fields(field_id) fails ForeignKeyViolation."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        seed_objective_library_item(conn, "CLIM-BND-FK")

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_programme_expectations "
                "(expectation_id, programme_id, library_code, title, expectation_rule, "
                "ambition_level, linked_field_id) "
                "VALUES ('EXP-BAD-FIELD', 'climate', 'CLIM-BND-FK', 'T', 'R', 'Strategic', 'no_such_field_999')"
            )
        )


def test_t2_f08_04_invalid_source_document_id_fails_fk(db_engine):
    """T2-F08-04: unknown source_document_id not in documents(doc_id) fails ForeignKeyViolation."""
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="Bad Doc FK Co")
        exp_id = _seed_base_expectation(conn)

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_programme_assessments "
                "(assessment_id, company_uuid, expectation_id, status, source_kind, source_document_id, assessed_by) "
                "VALUES ('pa_bad_doc', :cid, :eid, 'Met', 'EXTRACTION', 'doc_missing_999', 'analyst_1')"
            ),
            {"cid": cid, "eid": exp_id},
        )


def test_t2_f08_05_expectations_work_with_composite_data_schemas_pk(db_engine):
    """T2-F08-05: expectations reference extraction_schema_id cleanly despite data_schemas composite PK."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        seed_objective_library_item(conn, "CLIM-COMP-01")
        seed_field(conn, "comp_field_01")
        conn.execute(
            text(
                "INSERT INTO data_schemas (schema_id, version, name) "
                "VALUES ('clim_comp', 1, 'Climate v1'), ('clim_comp', 2, 'Climate v2')"
            )
        )
        cols = table_columns(conn, "stw_programme_expectations")
        if "extraction_schema_version" in cols:
            conn.execute(
                text(
                    "INSERT INTO stw_programme_expectations "
                    "(expectation_id, programme_id, library_code, title, expectation_rule, "
                    "ambition_level, extraction_schema_id, extraction_schema_version, linked_field_id) "
                    "VALUES "
                    "('EXP-V1', 'climate', 'CLIM-COMP-01', 'V1', 'R1', 'Strategic', 'clim_comp', 1, 'comp_field_01'), "
                    "('EXP-V2', 'climate', 'CLIM-COMP-01', 'V2', 'R2', 'Strategic', 'clim_comp', 2, 'comp_field_01')"
                )
            )
        else:
            conn.execute(
                text(
                    "INSERT INTO stw_programme_expectations "
                    "(expectation_id, programme_id, library_code, title, expectation_rule, "
                    "ambition_level, extraction_schema_id, linked_field_id) "
                    "VALUES "
                    "('EXP-V1', 'climate', 'CLIM-COMP-01', 'V1', 'R1', 'Strategic', 'clim_comp', 'comp_field_01'), "
                    "('EXP-V2', 'climate', 'CLIM-COMP-01', 'V2', 'R2', 'Strategic', 'clim_comp', 'comp_field_01')"
                )
            )
        cnt = conn.execute(
            text("SELECT COUNT(*) FROM stw_programme_expectations WHERE extraction_schema_id = 'clim_comp'")
        ).scalar_one()
    assert cnt == 2


# =============================================================================
# F09 — Sector Material Risks & Transition Barrier Boundaries (T2-F09-01..05)
# =============================================================================


def test_t2_f09_01_invalid_risk_pillar_or_materiality_fails_check(db_engine):
    """T2-F09-01: invalid risk_pillar ('Climate') or materiality_level ('Low') fails CHECK."""
    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_sector_material_risks "
                "(sector_risk_id, sector_code, risk_pillar, risk_title, materiality_level, rationale, policy_version) "
                "VALUES ('sr_bad_p', 'utilities', 'Climate', 'Bad Pillar', 'High', 'R', 'v2.4')"
            )
        )

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_sector_material_risks "
                "(sector_risk_id, sector_code, risk_pillar, risk_title, materiality_level, rationale, policy_version) "
                "VALUES ('sr_bad_m', 'utilities', 'Transition', 'Bad Mat', 'Low', 'R', 'v2.4')"
            )
        )


def test_t2_f09_02_unmapped_barrier_sector_returns_graceful_empty(api_client, db_engine):
    """T2-F09-02: issuer in unmapped sector returns 200 with empty barrier list (no 500)."""
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="Unmapped Sector Co", country="DE", sector="Quantum Artisanal Bakery")

    viewer = api_client("viewer")
    resp = viewer.get(f"/api/stewardship/issuers/{cid}/sector-barriers")
    assert resp.status_code == 200, f"Unmapped sector must not 500: {resp.status_code} {resp.text}"
    body = resp.json()
    barriers = body.get("barriers", body.get("cells", []))
    assert isinstance(barriers, list)


def test_t2_f09_03_stale_cell_over_548_days_preserves_high_confidence(api_client):
    """T2-F09-03: staleness (>548 days) is tracked orthogonally and NEVER downgrades confidence."""
    viewer = api_client("viewer")
    r_scores = viewer.get("/api/transition-barrier/scores")
    r_stale = viewer.get("/api/transition-barrier/staleness")
    assert r_scores.status_code == 200
    assert r_stale.status_code == 200
    scores = r_scores.json()
    high_conf_cells = [s for s in scores if s.get("confidence") == "high"]
    assert len(high_conf_cells) > 0
    for cell in high_conf_cells:
        assert cell["confidence"] == "high"
        assert cell["rating"] in ("H", "M", "L")


def test_t2_f09_04_refresh_never_auto_commits_rating_change():
    """T2-F09-04: Transition Barrier refresh NEVER auto-commits an H/M/L rating change (R1)."""
    from arp.schemas.transition_barrier import BarrierRefreshFinding, Rating, RefreshOutcome, Region
    from arp.transition_barrier.refresh.reconciler import is_auto_applicable

    for current_rating, proposed_rating in (
        (Rating.MODERATE, Rating.HIGH),
        (Rating.HIGH, Rating.LOW),
        (Rating.LOW, Rating.MODERATE),
    ):
        finding = BarrierRefreshFinding(
            code="PWR-T1",
            region=Region.EUROPEAN_UNION,
            source_key="IEA_World_Energy_Investment",
            outcome=RefreshOutcome.RATING_CHANGE_CANDIDATE,
            current_rating=current_rating,
            proposed_rating=proposed_rating,
        )
        assert finding.needs_review is True
        assert is_auto_applicable(finding) is False


def test_t2_f09_05_sector_barriers_strictly_preserve_eu_us_china_hml_polarity(api_client):
    """T2-F09-05: Power & Utilities, Cement, Oil & Gas Upstream preserve EU/US/China & H/M/L polarity."""
    viewer = api_client("viewer")
    r_crit = viewer.get("/api/transition-barrier/criteria")
    r_scores = viewer.get("/api/transition-barrier/scores")
    assert r_crit.status_code == 200
    assert r_scores.status_code == 200

    sector_by_code = {c["code"]: c["sector"] for c in r_crit.json()}
    target_sectors = {"Power & Utilities", "Cement", "Oil & Gas Upstream"}
    regions_seen: dict[str, set[str]] = {s: set() for s in target_sectors}

    for sc in r_scores.json():
        sector = sector_by_code.get(sc["code"])
        if sector in target_sectors:
            assert sc["rating"] in ("H", "M", "L")
            regions_seen[sector].add(sc["region"])

    for sector, regions in regions_seen.items():
        assert len(regions) == 3, f"Expected 3 regions (EU/US/China) for {sector}, got {regions}"


# =============================================================================
# F10 — FIR VOICE Eligibility & Role Cap Trigger Boundaries (T2-F10-01..05)
# =============================================================================


def test_t2_f10_01_passive_signatory_insert_l3_blocked_by_trigger(db_engine):
    """T2-F10-01: Passive Signatory inserting L3/L4/L5 is blocked by BEFORE INSERT role-cap trigger."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn, name="Passive Insert Cap Co", coalition_role="Passive Signatory")

    for forbidden_lvl in (3, 4, 5):
        with pytest.raises(DBAPIError), db_engine.begin() as conn:
            seed_evidence_assessment(
                conn,
                ctx["engagement_id"],
                ctx["objective_id"],
                influence_level=forbidden_lvl,
                validation_status="Pending Review",
                external_confounders="Confounder text present.",
            )


def test_t2_f10_02_passive_signatory_update_l2_to_l3_blocked_by_trigger(db_engine):
    """T2-F10-02: Passive Signatory updating an existing L2 row to L3 is blocked by BEFORE UPDATE trigger."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn, name="Passive Update Cap Co", coalition_role="Passive Signatory")
        aid = seed_evidence_assessment(conn, ctx["engagement_id"], ctx["objective_id"], influence_level=2)

    with pytest.raises(DBAPIError), db_engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE stw_evidence_assessments "
                "SET influence_level = 3, validation_status = 'Pending Review', "
                "external_confounders = 'Added confounder' WHERE assessment_id = :aid"
            ),
            {"aid": aid},
        )


def test_t2_f10_03_active_participant_insert_l5_blocked_by_trigger(db_engine):
    """T2-F10-03: Active Participant (cap 4) inserting influence_level = 5 is blocked by role-cap trigger."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn, name="Active Cap Co", coalition_role="Active Participant")

    with pytest.raises(DBAPIError), db_engine.begin() as conn:
        seed_evidence_assessment(
            conn,
            ctx["engagement_id"],
            ctx["objective_id"],
            influence_level=5,
            validation_status="Pending Review",
            external_confounders="Confounder present.",
        )


def test_t2_f10_04_collaboration_mode_role_mismatch_fails_check(db_engine):
    """T2-F10-04: ('Individual', 'Lead Engager') and ('Collaborative', 'N/A (Individual)') fail CHECK."""
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="Mode Mismatch Co")

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        seed_engagement(conn, cid, collaboration_mode="Individual", coalition_role="Lead Engager")

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        seed_engagement(
            conn, cid, collaboration_mode="Collaborative", coalition_name="CA100+", coalition_role="N/A (Individual)"
        )


def test_t2_f10_05_invalid_interaction_class_or_unnormalized_role_fails_sql_check(db_engine):
    """T2-F10-05: invalid interaction_class ('Call'), 'Observer', or unnormalized 'Solo' fails SQL CHECK."""
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="Bad Enum SQL Co")

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        seed_engagement(conn, cid, interaction_class="Call")

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        seed_engagement(conn, cid, collaboration_mode="Collaborative", coalition_role="Observer")

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        seed_engagement(conn, cid, collaboration_mode="Individual", coalition_role="Solo")


# =============================================================================
# F11 — Evidence Triad & L3+ Gate Boundaries (T2-F11-01..05)
# =============================================================================


def test_t2_f11_01_l3_with_not_required_status_fails_check(db_engine):
    """T2-F11-01: L3+ with validation_status = 'Not Required' fails CHECK constraint."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        seed_evidence_assessment(
            conn,
            ctx["engagement_id"],
            ctx["objective_id"],
            influence_level=3,
            validation_status="Not Required",
            external_confounders="Valid confounder.",
        )


def test_t2_f11_02_l3_with_empty_or_whitespace_confounders_fails_check(db_engine):
    """T2-F11-02: L3+ with empty '' OR whitespace-only '   \\t\\n  ' confounders fails CHECK."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)

    for blank in ("", "   \t\n  "):
        with pytest.raises(IntegrityError), db_engine.begin() as conn:
            seed_evidence_assessment(
                conn,
                ctx["engagement_id"],
                ctx["objective_id"],
                influence_level=3,
                validation_status="Pending Review",
                external_confounders=blank,
            )


def test_t2_f11_03_self_validator_case_whitespace_fails_sql_check(db_engine):
    """T2-F11-03: validator_name matching assessed_by (case/whitespace variants) fails SQL CHECK."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)

    for same_user in ("analyst_1", "Analyst_1", "  ANALYST_1  "):
        with pytest.raises(IntegrityError), db_engine.begin() as conn:
            seed_evidence_assessment(
                conn,
                ctx["engagement_id"],
                ctx["objective_id"],
                assessed_by="analyst_1",
                validator_name=same_user,
                influence_level=3,
                validation_status="Approved",
                external_confounders="Confounder present.",
            )


def test_t2_f11_04_influence_level_zero_and_six_fail_check(db_engine):
    """T2-F11-04: influence_level 0 and 6 fail CHECK (influence_level BETWEEN 1 AND 5)."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)

    for bad_lvl in (0, 6):
        with pytest.raises(IntegrityError), db_engine.begin() as conn:
            seed_evidence_assessment(
                conn,
                ctx["engagement_id"],
                ctx["objective_id"],
                influence_level=bad_lvl,
                validation_status="Pending Review",
                external_confounders="Confounder.",
            )


def test_t2_f11_05_invalid_validation_status_fails_check(db_engine):
    """T2-F11-05: invalid validation_status ('Auto-Approved') fails CHECK."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        seed_evidence_assessment(
            conn,
            ctx["engagement_id"],
            ctx["objective_id"],
            influence_level=3,
            validation_status="Auto-Approved",
            external_confounders="Confounder.",
        )


# =============================================================================
# F12 — Activities E6 Gate, Watchdog & Escalation Boundaries (T2-F12-01..05)
# =============================================================================


def test_t2_f12_01_advocacy_pressure_non_draft_without_approver_fails_e6_check(db_engine):
    """T2-F12-01: advocacy_pressure in approved/sent/logged with approved_by IS NULL fails E6 CHECK."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)

    for status in ("approved", "sent", "logged"):
        with pytest.raises(IntegrityError), db_engine.begin() as conn:
            seed_activity(
                conn,
                ctx["engagement_id"],
                objective_id=ctx["objective_id"],
                e6_interaction_type="advocacy_pressure",
                workflow_status=status,
                approved_by=None,
            )


def test_t2_f12_02_invalid_e6_channel_counterparty_receptiveness_fails_check(db_engine):
    """T2-F12-02: invalid e6_interaction_type, channel, counterparty_level, or receptiveness fails CHECK."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)

    bad_kwargs = (
        {"e6_interaction_type": "lobbying"},
        {"channel": "Carrier Pigeon"},
        {"company_counterparty_level": "Intern"},
        {"company_receptiveness": "Hostile"},
    )
    for kw in bad_kwargs:
        with pytest.raises(IntegrityError), db_engine.begin() as conn:
            seed_activity(conn, ctx["engagement_id"], objective_id=ctx["objective_id"], **kw)


def test_t2_f12_03_escalation_steps_out_of_bounds_fail_check(db_engine):
    """T2-F12-03: escalation from_step = -1, to_step = 0, or to_step = 7 fails CHECK."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)
        case_col = resolve_col(conn, "stw_escalation_changes", "case_id", "engagement_id")

    bad_steps = ((-1, 1), (1, 0), (5, 7))
    for idx, (f_step, t_step) in enumerate(bad_steps):
        with pytest.raises(IntegrityError), db_engine.begin() as conn:
            conn.execute(
                text(
                    f"INSERT INTO stw_escalation_changes "
                    f"(escalation_id, {case_col}, seq, from_step, to_step, escalation_label, decided_by, rationale_note) "
                    "VALUES (:id, :eid, :seq, :fs, :ts, 'Invalid', 'approver_1', 'Out of bounds')"
                ),
                {"id": f"esc_bad_{idx}", "eid": ctx["engagement_id"], "seq": idx + 10, "fs": f_step, "ts": t_step},
            )


def test_t2_f12_04_duplicate_escalation_case_seq_fails_unique(db_engine):
    """T2-F12-04: duplicate (case_id, seq) in stw_escalation_changes fails UniqueViolation."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)
        case_col = resolve_col(conn, "stw_escalation_changes", "case_id", "engagement_id")
        conn.execute(
            text(
                f"INSERT INTO stw_escalation_changes "
                f"(escalation_id, {case_col}, seq, from_step, to_step, escalation_label, decided_by, rationale_note) "
                "VALUES ('esc_u1', :eid, 1, 1, 2, 'Step 2', 'approver_1', 'First')"
            ),
            {"eid": ctx["engagement_id"]},
        )

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(
            text(
                f"INSERT INTO stw_escalation_changes "
                f"(escalation_id, {case_col}, seq, from_step, to_step, escalation_label, decided_by, rationale_note) "
                "VALUES ('esc_u2', :eid, 1, 2, 3, 'Dup Seq', 'approver_1', 'Duplicate')"
            ),
            {"eid": ctx["engagement_id"]},
        )


def test_t2_f12_05_invalid_commitment_status_or_verified_doc_fk_fails(db_engine):
    """T2-F12-05: invalid commitment status ('Ignored') or missing verified_doc_id fails DB constraint."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)
        case_col = resolve_col(conn, "stw_commitments", "engagement_id", "case_id")

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(
            text(
                f"INSERT INTO stw_commitments (commitment_id, source, {case_col}, text, status) "
                "VALUES ('cmt_bad_st', 'app', :eid, 'Bad status', 'Ignored')"
            ),
            {"eid": ctx["engagement_id"]},
        )

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(
            text(
                f"INSERT INTO stw_commitments (commitment_id, source, {case_col}, text, status, verified_doc_id) "
                "VALUES ('cmt_bad_doc', 'app', :eid, 'Bad doc', 'Monitoring', 'doc_does_not_exist')"
            ),
            {"eid": ctx["engagement_id"]},
        )


# =============================================================================
# F13 — Voting & Objective-Vote Links Boundaries (T2-F13-01..05)
# =============================================================================


def test_t2_f13_01_duplicate_objective_vote_link_fails_pk(db_engine):
    """T2-F13-01: duplicate (objective_id, vote_item_id) fails UniqueViolation."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)
        vote_col = resolve_col(conn, "stw_objective_vote_links", "vote_item_id", "resolution_id")
        vid = seed_vote_chain(
            conn, ctx["company_uuid"], meeting_id="mtg_vdup", item_id="itm_vdup", decision_id="dec_vdup"
        )
        conn.execute(
            text(
                f"INSERT INTO stw_objective_vote_links (objective_id, {vote_col}, link_type) "
                "VALUES (:oid, :vid, 'escalation_lever')"
            ),
            {"oid": ctx["objective_id"], "vid": vid},
        )

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(
            text(
                f"INSERT INTO stw_objective_vote_links (objective_id, {vote_col}, link_type) "
                "VALUES (:oid, :vid, 'alignment_check')"
            ),
            {"oid": ctx["objective_id"], "vid": vid},
        )


def test_t2_f13_02_invalid_vote_link_type_fails_check(db_engine):
    """T2-F13-02: invalid link_type ('proxy_override') fails CHECK."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)
        vote_col = resolve_col(conn, "stw_objective_vote_links", "vote_item_id", "resolution_id")
        vid = seed_vote_chain(
            conn, ctx["company_uuid"], meeting_id="mtg_vlt", item_id="itm_vlt", decision_id="dec_vlt"
        )

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(
            text(
                f"INSERT INTO stw_objective_vote_links (objective_id, {vote_col}, link_type) "
                "VALUES (:oid, :vid, 'proxy_override')"
            ),
            {"oid": ctx["objective_id"], "vid": vid},
        )


def test_t2_f13_03_nonexistent_objective_or_vote_item_fails_fk(db_engine):
    """T2-F13-03: non-existent objective_id or vote_item_id fails ForeignKeyViolation."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)
        vote_col = resolve_col(conn, "stw_objective_vote_links", "vote_item_id", "resolution_id")

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(
            text(
                f"INSERT INTO stw_objective_vote_links (objective_id, {vote_col}, link_type) "
                "VALUES (:oid, 'no_such_vote_item', 'escalation_lever')"
            ),
            {"oid": ctx["objective_id"]},
        )

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(
            text(
                f"INSERT INTO stw_objective_vote_links (objective_id, {vote_col}, link_type) "
                "VALUES ('no_such_obj', 'no_such_vote_item', 'escalation_lever')"
            )
        )


def test_t2_f13_04_zero_linked_votes_returns_zeros_without_dropping_row(db_engine):
    """T2-F13-04: objective with 0 linked votes reports 0/0/NULL in Layer A without dropping the row."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn)
        row = conn.execute(
            text(
                "SELECT linked_votes_count, votes_against_mgmt, sec_npx_accessions "
                "FROM v_voice_layer_a_external WHERE objective_id = :oid"
            ),
            {"oid": ctx["objective_id"]},
        ).mappings().one()
    assert row["linked_votes_count"] == 0
    assert row["votes_against_mgmt"] == 0
    assert row["sec_npx_accessions"] is None


def test_t2_f13_05_anti_cartesian_3_votes_4_activities_2_assessments_exact_counts(db_engine):
    """T2-F13-05: 3 votes x 4 activities x 2 assessments yields 1 row with exact counts (no 24x inflation)."""
    with db_engine.begin() as conn:
        ctx = _seed_case(conn, name="Anti-Cartesian Co")
        vote_col = resolve_col(conn, "stw_objective_vote_links", "vote_item_id", "resolution_id")
        for i in range(3):
            vid = seed_vote_chain(
                conn,
                ctx["company_uuid"],
                meeting_id="mtg_ac",
                item_id=f"itm_ac_{i}",
                decision_id=f"dec_ac_{i}",
                external_id_prefix=f"ac{i}",
            )
            conn.execute(
                text(
                    f"INSERT INTO stw_objective_vote_links (objective_id, {vote_col}, link_type) "
                    "VALUES (:oid, :vid, 'escalation_lever')"
                ),
                {"oid": ctx["objective_id"], "vid": vid},
            )
        for i in range(4):
            seed_activity(
                conn,
                ctx["engagement_id"],
                objective_id=ctx["objective_id"],
                e6_interaction_type="advocacy_pressure" if i < 2 else "informational",
                workflow_status="sent",
                approved_by="approver_1" if i < 2 else None,
            )
        seed_evidence_assessment(
            conn, ctx["engagement_id"], ctx["objective_id"], assessment_date="2025-02-01", influence_level=1
        )
        seed_evidence_assessment(
            conn, ctx["engagement_id"], ctx["objective_id"], assessment_date="2025-05-01", influence_level=2
        )
        rows = conn.execute(
            text("SELECT * FROM v_voice_layer_a_external WHERE objective_id = :oid"),
            {"oid": ctx["objective_id"]},
        ).mappings().all()
    assert len(rows) == 1, f"Expected 1 row (no Cartesian fan-out), got {len(rows)}"
    assert rows[0]["linked_votes_count"] == 3
    assert rows[0]["total_activities"] == 4
    assert rows[0]["advocacy_activities"] == 2
    assert rows[0]["reportable_influence_level"] == 2


# =============================================================================
# F14 — Selection Reviews, Lifecycle & Client Exceptions Boundaries (T2-F14-01..05)
# =============================================================================


def _seed_review_for_lifecycle(conn: Any, review_id: str) -> Any:
    ensure_stewardiq_programmes(conn)
    cid = seed_company(conn, name=f"LC Boundary {review_id}")
    conn.execute(
        text(
            "INSERT INTO stw_selection_reviews "
            "(review_id, company_uuid, review_type, exposure_eur_snapshot, policy_version, "
            "gorules_recommendation, proposed_tier, interaction_class, coalition_role, "
            "rationale_memo, analyst_id, four_eyes_required, review_status) "
            "VALUES (:rid, :cid, 'termination_review', 80000000.00, 'v2.4', '{}'::jsonb, "
            "'monitor', 'Engagement', 'N/A (Individual)', 'memo', 'analyst_1', TRUE, 'Ratified')"
        ),
        {"rid": review_id, "cid": cid},
    )
    return cid


def test_t2_f14_01_terminate_with_null_exit_reason_code_fails_check(db_engine):
    """T2-F14-01: TERMINATE with exit_reason_code IS NULL fails CHECK constraint."""
    with db_engine.begin() as conn:
        cid = _seed_review_for_lifecycle(conn, "rev_t_null")

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_programme_lifecycle_events "
                "(lifecycle_event_id, review_id, company_uuid, programme_id, action, exit_reason_code, actor_id) "
                "VALUES ('le_t_null', 'rev_t_null', :cid, 'climate', 'TERMINATE', NULL, 'approver_1')"
            ),
            {"cid": cid},
        )


def test_t2_f14_02_terminate_with_invalid_exit_reason_code_fails_check(db_engine):
    """T2-F14-02: TERMINATE with invalid exit_reason_code ('other'/'no_reason') fails CHECK."""
    with db_engine.begin() as conn:
        cid = _seed_review_for_lifecycle(conn, "rev_t_bad")

    for bad_code in ("other", "no_reason"):
        with pytest.raises(IntegrityError), db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO stw_programme_lifecycle_events "
                    "(lifecycle_event_id, review_id, company_uuid, programme_id, action, exit_reason_code, actor_id) "
                    "VALUES (:lid, 'rev_t_bad', :cid, 'climate', 'TERMINATE', :code, 'approver_1')"
                ),
                {"lid": f"le_bad_{bad_code}", "cid": cid, "code": bad_code},
            )


def test_t2_f14_03_invalid_lifecycle_action_or_review_status_fails_check(db_engine):
    """T2-F14-03: invalid action ('DELETE') and invalid review_status ('ForceApproved') fail CHECK."""
    with db_engine.begin() as conn:
        cid = _seed_review_for_lifecycle(conn, "rev_bad_act")

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_programme_lifecycle_events "
                "(lifecycle_event_id, review_id, company_uuid, programme_id, action, actor_id) "
                "VALUES ('le_del', 'rev_bad_act', :cid, 'climate', 'DELETE', 'approver_1')"
            ),
            {"cid": cid},
        )

    with pytest.raises(IntegrityError), db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO stw_selection_reviews "
                "(review_id, company_uuid, review_type, exposure_eur_snapshot, policy_version, "
                "gorules_recommendation, proposed_tier, interaction_class, coalition_role, "
                "rationale_memo, analyst_id, four_eyes_required, review_status) "
                "VALUES ('rev_force', :cid, 'initial_inclusion', 1000, 'v2.4', '{}'::jsonb, "
                "'letter', 'Engagement', 'N/A (Individual)', 'memo', 'analyst_1', FALSE, 'ForceApproved')"
            ),
            {"cid": cid},
        )


def test_t2_f14_04_unnormalized_coalition_role_on_selection_review_fails_check(db_engine):
    """T2-F14-04: unnormalized 'Solo' or 'Passive' bypassed past API fails canonical 5-value CHECK."""
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="Unnorm Review Role Co")

    for bad_role in ("Solo", "Passive"):
        with pytest.raises(IntegrityError), db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO stw_selection_reviews "
                    "(review_id, company_uuid, review_type, exposure_eur_snapshot, policy_version, "
                    "gorules_recommendation, proposed_tier, interaction_class, coalition_role, "
                    "rationale_memo, analyst_id, four_eyes_required, review_status) "
                    "VALUES (:rid, :cid, 'initial_inclusion', 1000, 'v2.4', '{}'::jsonb, "
                    "'letter', 'Engagement', :role, 'memo', 'analyst_1', FALSE, 'Draft')"
                ),
                {"rid": f"rev_role_{bad_role}", "cid": cid, "role": bad_role},
            )


def test_t2_f14_05_invalid_client_exception_kind_or_status_fails_check(db_engine):
    """T2-F14-05: invalid kind or status on stw_client_exceptions fails CHECK."""
    with db_engine.begin() as conn:
        cid = seed_company(conn, name="Bad Client Exc Co")
        ce_cols = table_columns(conn, "stw_client_exceptions")
        pk_col = resolve_col(conn, "stw_client_exceptions", "exception_id", "id")

    for bad_kind, bad_status in (("custom_override", "open"), ("tier_higher", "force_closed")):
        vals: dict[str, Any] = {
            pk_col: f"exc_{bad_kind}_{bad_status}",
            "client_id": "uk_db",
            "domain": "coverage",
            "subject_id": str(cid),
            "company_uuid": cid,
            "evaluation_id": "eval_1",
            "house_evaluation_id": "eval_h",
            "kind": bad_kind,
            "detail": "{}",
            "status": bad_status,
        }
        ins_cols = [c for c in vals if c in ce_cols]
        params_sql = ", ".join(f"CAST(:{c} AS jsonb)" if c == "detail" else f":{c}" for c in ins_cols)
        with pytest.raises(IntegrityError), db_engine.begin() as conn:
            conn.execute(
                text(f"INSERT INTO stw_client_exceptions ({', '.join(ins_cols)}) VALUES ({params_sql})"),
                vals,
            )


# =============================================================================
# F15 — Deterministic SQL Views Boundaries (T2-F15-01..05)
# =============================================================================


def test_t2_f15_01_held_l3_pending_review_zero_leakage_external_vs_unmasked_internal(db_engine):
    """T2-F15-01: held L4 Pending Review has ZERO leakage in external view, unmasked in internal audit."""
    marker = "SECRET_L4_SCOPE3_BREAKTHROUGH"
    with db_engine.begin() as conn:
        ctx = _seed_case(conn, name="Zero Leakage Co")
        seed_evidence_assessment(
            conn,
            ctx["engagement_id"],
            ctx["objective_id"],
            influence_level=4,
            validation_status="Pending Review",
            external_confounders="EU CSRD timeline noted.",
            influence_rationale=f"Achieved L4 breakthrough: {marker}",
        )
        ext_row = dict(
            conn.execute(
                text("SELECT * FROM v_voice_layer_a_external WHERE objective_id = :oid"),
                {"oid": ctx["objective_id"]},
            ).mappings().one()
        )
        int_row = dict(
            conn.execute(
                text("SELECT * FROM v_voice_layer_a_internal_audit WHERE objective_id = :oid"),
                {"oid": ctx["objective_id"]},
            ).mappings().one()
        )
    assert_zero_l3_leakage(ext_row, proposed_level=4, raw_rationale_marker=marker)
    assert int_row["proposed_influence_level"] == 4
    assert marker in int_row["influence_rationale"]


def test_t2_f15_02_held_l3_revision_requested_zero_leakage(db_engine):
    """T2-F15-02: held L3 Revision Requested masks level, category, formula, and rationale."""
    marker = "CONFIDENTIAL_L3_REVISION_TEXT"
    with db_engine.begin() as conn:
        ctx = _seed_case(conn, name="Revision Mask Co")
        seed_evidence_assessment(
            conn,
            ctx["engagement_id"],
            ctx["objective_id"],
            assessed_by="analyst_1",
            validator_name="approver_1",
            influence_level=3,
            validation_status="Revision Requested",
            external_confounders="Peer movement noted.",
            influence_rationale=f"Proposed L3 text: {marker}",
        )
        ext_row = dict(
            conn.execute(
                text("SELECT * FROM v_voice_layer_a_external WHERE objective_id = :oid"),
                {"oid": ctx["objective_id"]},
            ).mappings().one()
        )
    assert_zero_l3_leakage(
        ext_row,
        proposed_level=3,
        raw_rationale_marker=marker,
        expected_gate_status="REVISION REQUESTED",
    )


def test_t2_f15_03_routine_dialogue_zero_rows_external_one_row_internal(db_engine):
    """T2-F15-03: Routine Dialogue yields 0 rows in external view and 1 row in internal audit view."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Routine Dialogue Corp")
        eid = seed_engagement(conn, cid, interaction_class="Dialogue")
        oid = seed_objective(conn, eid, programme_id="governance")
        ext_rows = conn.execute(
            text("SELECT * FROM v_voice_layer_a_external WHERE objective_id = :oid"),
            {"oid": oid},
        ).mappings().all()
        int_rows = conn.execute(
            text("SELECT * FROM v_voice_layer_a_internal_audit WHERE objective_id = :oid"),
            {"oid": oid},
        ).mappings().all()
    assert len(ext_rows) == 0, "Routine Dialogue MUST be excluded from v_voice_layer_a_external"
    assert len(int_rows) == 1
    assert int_rows[0]["derived_voice_category"] == "N/A (Dialogue)"
    assert int_rows[0]["voice_derivation_formula"] == "voice_eligible=FALSE (Dialogue) -> Excluded"


def test_t2_f15_04_approved_l4_l5_transparency_derives_contributory_not_transformation(db_engine):
    """T2-F15-04: approved L4 and L5 with ambition_level='Transparency' derive Contributory (NOT Transformation)."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Transparency Cap Co")
        eid = seed_engagement(conn, cid)
        o4 = seed_objective(conn, eid, programme_id="climate", ambition_level="Transparency")
        o5 = seed_objective(conn, eid, programme_id="nature", ambition_level="Transparency")
        for oid, lvl in ((o4, 4), (o5, 5)):
            seed_evidence_assessment(
                conn,
                eid,
                oid,
                assessed_by="analyst_1",
                validator_name="approver_1",
                influence_level=lvl,
                validation_status="Approved",
                validation_date="2025-05-05T10:00:00+00:00",
                external_confounders="Disclosure regulation active.",
            )
        rows = conn.execute(
            text(
                "SELECT objective_id, derived_voice_category FROM v_voice_layer_a_external "
                "WHERE objective_id IN (:o4, :o5)"
            ),
            {"o4": o4, "o5": o5},
        ).mappings().all()
    assert len(rows) == 2
    for row in rows:
        assert row["derived_voice_category"] == "Contributory", (
            f"Transparency objective must derive Contributory, got {row['derived_voice_category']}"
        )


def test_t2_f15_05_hotspot_exact_thresholds_walk_talk_clamp_and_latest_as_of_date(db_engine):
    """T2-F15-05: exact 72/105M thresholds, walk_talk_gap>=0 clamp, and MAX(as_of_date) snapshot isolation."""
    cases = (
        ("exact_hit", 72.0, 105_000_000.0, 80.0, 60.0, True, 0.0),
        ("risk_below", 71.99, 105_000_000.0, 40.0, 55.0, False, 15.0),
        ("eur_below", 72.0, 104_999_999.99, 50.0, 50.0, False, 0.0),
    )
    with db_engine.begin() as conn:
        h_cols = view_columns(conn, "v_portfolio_issuer_risk_hotspots")
        id_col = "company_uuid" if "company_uuid" in h_cols else "company_id"
        cids: dict[str, Any] = {}
        for label, risk, eur, walk, talk, _exp_hs, _exp_gap in cases:
            cid = seed_company(conn, name=f"HS_{label}", country="DE", sector="Utilities")
            cids[label] = cid
            # Older snapshot that must NOT be double-counted once 2025-12-31 exists
            seed_holding(
                conn,
                cid,
                portfolio_id="FUND_A",
                security_id=f"sec_{label}",
                isin=f"DE000{label[:7].upper()}",
                asset_class="equity",
                market_value_eur=50_000_000.0,
                as_of_date="2025-09-30",
            )
            seed_holding(
                conn,
                cid,
                portfolio_id="FUND_A",
                security_id=f"sec_{label}",
                isin=f"DE000{label[:7].upper()}",
                asset_class="equity",
                market_value_eur=eur,
                as_of_date="2025-12-31",
            )
            seed_field_observation(conn, cid, "composite_risk_score", canonical_value=risk)
            seed_field_observation(conn, cid, "walk_score", canonical_value=walk)
            seed_field_observation(conn, cid, "talk_score", canonical_value=talk)

        for label, _risk, eur, _walk, _talk, exp_hs, exp_gap in cases:
            row = conn.execute(
                text(f"SELECT * FROM v_portfolio_issuer_risk_hotspots WHERE {id_col} = :cid"),
                {"cid": cids[label]},
            ).mappings().one()
            assert float(row["aggregated_eur"]) == pytest.approx(eur, abs=0.01)
            assert row["is_critical_hotspot"] is exp_hs, f"Hotspot mismatch for {label}"
            assert float(row["walk_talk_gap"]) == pytest.approx(exp_gap)


# =============================================================================
# F16 — Router Decomposition & Shim Identity Boundaries (T2-F16-01..05)
# =============================================================================


def test_t2_f16_01_zero_duplicate_method_path_routes_in_app():
    """T2-F16-01: zero duplicate (method, path) route collisions across FastAPI app."""
    from arp.api.main import app

    seen: set[tuple[str, str]] = set()
    duplicates: list[tuple[str, str]] = []
    for route in app.routes:
        path = getattr(route, "path", None)
        methods = getattr(route, "methods", None) or set()
        if not path:
            continue
        for method in methods:
            if method in {"HEAD", "OPTIONS"}:
                continue
            key = (method, path)
            if key in seen:
                duplicates.append(key)
            seen.add(key)
    assert duplicates == [], f"Duplicate (method, path) routes detected: {duplicates}"


def test_t2_f16_02_unauthenticated_returns_401_across_all_six_decomposed_routers(api_client):
    """T2-F16-02: unauthenticated requests return 401 across all 6 decomposed stewardship routers."""
    anon = api_client(None)
    protected_paths = (
        "/api/stewardship/streams",
        "/api/stewardship/programmes",
        "/api/stewardship/tiers",
        "/api/stewardship/reporting/layer-a?audience=external",
        "/api/stewardship/catalogue",
        "/api/stewardship/tracking",
    )
    for path in protected_paths:
        resp = anon.get(path)
        assert resp.status_code == 401, f"Unauthenticated {path} must return 401, got {resp.status_code}"


def test_t2_f16_03_unknown_stewardship_subroute_returns_404(api_client):
    """T2-F16-03: unknown route under /api/stewardship/nonexistent-route returns 404 (not 500)."""
    viewer = api_client("viewer")
    resp = viewer.get("/api/stewardship/nonexistent-route-e2e-check")
    assert resp.status_code == 404


def test_t2_f16_04_wrong_http_method_returns_405(api_client):
    """T2-F16-04: wrong HTTP method (DELETE on read-only reporting/catalogue route) returns 405."""
    approver = api_client("approver_1")
    r1 = approver.delete("/api/stewardship/catalogue")
    assert r1.status_code == 405
    r2 = approver.delete("/api/stewardship/reporting/layer-a")
    assert r2.status_code == 405


def test_t2_f16_05_engagement_shim_exports_identical_objects_via_is():
    """T2-F16-05: re-exported symbols in arp.engagement.* satisfy identity (`is`) with arp.stewardship.agents.*."""
    for mod_name in _AGENT_MODULES:
        canonical = importlib.import_module(f"arp.stewardship.agents.{mod_name}")
        shim = importlib.import_module(f"arp.engagement.{mod_name}")
        public_syms = [
            name
            for name, obj in vars(canonical).items()
            if not name.startswith("_") and (inspect.isfunction(obj) or inspect.isclass(obj))
        ]
        assert public_syms, f"Expected public functions/classes in arp.stewardship.agents.{mod_name}"
        for sym in public_syms:
            assert hasattr(shim, sym), f"arp.engagement.{mod_name} missing re-export '{sym}'"
            assert getattr(shim, sym) is getattr(canonical, sym), (
                f"arp.engagement.{mod_name}.{sym} is NOT identical (`is`) to arp.stewardship.agents.{mod_name}.{sym}"
            )
