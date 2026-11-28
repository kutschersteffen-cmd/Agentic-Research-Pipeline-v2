"""StewardIQ E2E Tier 2 — Milestone M3 Boundary, Corner & Negative Tests (F22–F28, 35 tests).

Strictly opaque-box, requirement-driven boundary & governance-rejection tests covering:
- F22: Lifecycle exit-code validation, Analyst/Four-Eyes blocks, Overlay conflicts, Coalition role aliases & 'model' guard
- F23: Zero-action guard, Bilateral capacity overflow, Stage/Unstage isolation, Empty batch, R5 EUR strictness
- F24: Last-programme delete guard (422), Unknown UUID (404) & LATAM region (422), R8 polarity lock, Idempotent re-enroll, Stale barriers
- F25: Coalition role-cap blocks (Passive L3+, Active L5), L3+ confounders/Not Required/self-approval blocks, E6 gate, Ballot override 403, Dialogue capture 0 commitments
- F26: Triage self-ratify, double-ratify, invalid mode (422), viewer/'model' (403), unknown evidence (404)
- F27: Retired tier keys / malformed JDM (422), self-activation block, analyst/viewer activate (403), extreme simulation bounds, unactivated draft isolation
- F28: Unauthenticated 401, invalid HTTP methods 405, malformed UUID 422, viewer 403 across all M3 mutations, R5 EUR zero-leakage
"""

from __future__ import annotations

import json
import math
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text

from tests.e2e_stewardiq._helpers import (
    assert_no_non_eur_currency,
    assert_openapi_path_registered,
    ensure_stewardiq_programmes,
    has_table,
    resolve_col,
    seed_barrier_fact,
    seed_company,
    seed_document,
    seed_engagement,
    seed_evidence_assessment,
    seed_field_observation,
    seed_holding,
    seed_objective,
    seed_objective_library_item,
    seed_vote_chain,
    table_columns,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier2]

RETIRED_TIER_KEYS: tuple[str, ...] = (
    "priority_bilateral",
    "scaled_baseline",
    "systemic",
    "thematic_collaborative",
)


def _insert_dynamic(conn: Any, table_name: str, values: dict[str, Any], *, on_conflict_do_nothing: bool = False) -> None:
    cols = table_columns(conn, table_name)
    present = [c for c in values if c in cols]
    assert present, f"No matching columns for {table_name}; available={sorted(cols)}"
    suffix = " ON CONFLICT DO NOTHING" if on_conflict_do_nothing else ""
    conn.execute(
        text(
            f"INSERT INTO {table_name} ({', '.join(present)}) "
            f"VALUES ({', '.join(':' + c for c in present)}){suffix}"
        ),
        values,
    )


def _seed_boundary_issuer(
    conn: Any,
    *,
    name: str = "Boundary Issuer AG",
    isin: str = "DE0007777001",
    eur: float = 130_000_000.0,
    composite: float = 80.0,
    tier: str = "bilateral",
    coalition_role: str = "Lead Engager",
    programmes: tuple[str, ...] = ("climate",),
    interaction_class: str = "Engagement",
) -> dict[str, Any]:
    ensure_stewardiq_programmes(conn)
    seed_objective_library_item(conn, "CLIM-STRAT-01", esg_pillar="Environmental", esg_theme="Net Zero")
    cid = seed_company(conn, name=name, country="DE", sector="Utilities", isin=isin)
    doc_id = seed_document(conn, cid, title=f"{name} Annual Report 2025")
    seed_holding(
        conn,
        cid,
        portfolio_id="fund_m3_b",
        security_id=f"sec_{isin}",
        isin=isin,
        asset_class="equity",
        market_value_eur=eur,
        as_of_date="2025-12-31",
    )
    seed_field_observation(conn, cid, "climate_carbon_intensity", canonical_value=380.0)
    seed_field_observation(conn, cid, "financed_emissions_factor", canonical_value=2.0)
    seed_field_observation(conn, cid, "walk_score", canonical_value=45.0)
    seed_field_observation(conn, cid, "talk_score", canonical_value=75.0)
    seed_field_observation(conn, cid, "composite_risk_score", canonical_value=composite)

    mode = "Individual" if coalition_role == "N/A (Individual)" else "Collaborative"
    cname = None if mode == "Individual" else "Climate Action 100+"
    eid = seed_engagement(
        conn,
        cid,
        interaction_class=interaction_class,
        collaboration_mode=mode,
        coalition_name=cname,
        coalition_role=coalition_role,
        coverage_tier=tier,
        current_escalation_step=2,
    )
    if has_table(conn, "stw_case_programmes"):
        case_fk = resolve_col(conn, "stw_case_programmes", "case_id", "engagement_id")
        for prog in programmes:
            _insert_dynamic(
                conn,
                "stw_case_programmes",
                {case_fk: eid, "programme_id": prog},
                on_conflict_do_nothing=True,
            )
    oid = seed_objective(conn, eid, programme_id=programmes[0] if programmes else "climate", library_code="CLIM-STRAT-01")
    return {"company_uuid": cid, "doc_id": doc_id, "engagement_id": eid, "objective_id": oid}


def _valid_jdm_graph(tier_value: str = "bilateral") -> dict[str, Any]:
    return {
        "contentType": "application/vnd.gorules.decision",
        "nodes": [
            {"id": "input", "type": "inputNode", "name": "request", "position": {"x": 50, "y": 100}},
            {
                "id": "tbl",
                "type": "decisionTableNode",
                "name": "Tiering",
                "position": {"x": 260, "y": 100},
                "content": {
                    "hitPolicy": "first",
                    "inputs": [{"id": "in1", "field": "exposure_eur", "name": "Exposure EUR"}],
                    "outputs": [{"id": "out1", "field": "tier", "name": "Tier"}],
                    "rules": [{"_id": "r1", "in1": "", "out1": f"'{tier_value}'"}],
                },
            },
            {"id": "output", "type": "outputNode", "name": "response", "position": {"x": 500, "y": 100}},
        ],
        "edges": [
            {"id": "e1", "sourceId": "input", "targetId": "tbl"},
            {"id": "e2", "sourceId": "tbl", "targetId": "output"},
        ],
    }


def _register_model_user(e2e_env: dict[str, Any], token: str = "tok_e2e_model_forbidden") -> str:
    """Append a forbidden 'model' principal into the temporary e2e_users.json to test runtime rejection."""
    users_file = e2e_env["users_file"]
    data = json.loads(users_file.read_text(encoding="utf-8"))
    data["users"].append(
        {
            "token": token,
            "user_id": "model",
            "name": "Forbidden Model Actor",
            "role": "approver",
            "roles": ["snapshot_reader", "holdings_reader"],
        }
    )
    users_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
    from arp.api.auth import load_users

    if hasattr(load_users, "cache_clear"):
        load_users.cache_clear()
    return token


# =============================================================================
# F22 — Selection Lifecycle & Expectations Boundary Cases (T2-F22-01..05)
# =============================================================================


def test_t2_f22_01_terminate_missing_or_invalid_exit_reason_code_422(api_client, db_engine):
    """T2-F22-01: TERMINATE with missing or invalid exit_reason_code returns 422."""
    with db_engine.begin() as conn:
        seeded = _seed_boundary_issuer(conn, programmes=("climate", "nature"))
    cuuid = str(seeded["company_uuid"])
    approver = api_client("approver_1")

    for bad_exit in (None, "", "other_reason"):
        resp = approver.post(
            f"/api/stewardship/lifecycle/{cuuid}/ratify",
            json={
                "review_type": "termination_review",
                "proposed_tier": "bilateral",
                "interaction_class": "Engagement",
                "coalition_role": "Lead Engager",
                "rationale_memo": "Attempt terminate without valid exit code.",
                "actions": [{"programme_id": "nature", "action": "TERMINATE", "exit_reason_code": bad_exit}],
            },
        )
        assert resp.status_code == 422, f"Expected 422 for exit_reason_code={bad_exit!r}, got {resp.status_code}"


def test_t2_f22_02_analyst_bilateral_include_and_terminate_blocked_or_pending_four_eyes(api_client, db_engine):
    """T2-F22-02: Analyst Bilateral INCLUDE / TERMINATE is blocked (403) or held in Pending_Four_Eyes (never Ratified)."""
    with db_engine.begin() as conn:
        seeded = _seed_boundary_issuer(conn, programmes=("climate",))
    cuuid = str(seeded["company_uuid"])
    analyst = api_client("analyst_1")

    r_inc = analyst.post(
        f"/api/stewardship/lifecycle/{cuuid}/ratify",
        json={
            "review_type": "initial_inclusion",
            "proposed_tier": "bilateral",
            "interaction_class": "Engagement",
            "coalition_role": "Lead Engager",
            "rationale_memo": "Analyst attempting direct Bilateral INCLUDE.",
            "actions": [{"programme_id": "nature", "action": "INCLUDE"}],
        },
    )
    if r_inc.status_code != 403:
        assert r_inc.status_code in (200, 201, 202)
        assert r_inc.json().get("review_status") == "Pending_Four_Eyes"

    r_term = analyst.post(
        f"/api/stewardship/lifecycle/{cuuid}/ratify",
        json={
            "review_type": "termination_review",
            "proposed_tier": "bilateral",
            "interaction_class": "Engagement",
            "coalition_role": "Lead Engager",
            "rationale_memo": "Analyst attempting direct TERMINATE.",
            "actions": [{"programme_id": "climate", "action": "TERMINATE", "exit_reason_code": "objectives_met"}],
        },
    )
    if r_term.status_code != 403:
        assert r_term.status_code in (200, 201, 202)
        assert r_term.json().get("review_status") == "Pending_Four_Eyes"

    with db_engine.connect() as conn:
        case_fk = resolve_col(conn, "stw_case_programmes", "case_id", "engagement_id")
        progs = set(
            conn.execute(
                text(f"SELECT programme_id FROM stw_case_programmes WHERE {case_fk} = :eid"),
                {"eid": seeded["engagement_id"]},
            ).scalars().all()
        )
    assert progs == {"climate"}, f"Unratified analyst actions must not mutate live stw_case_programmes: {progs}"


def test_t2_f22_03_self_ratification_case_whitespace_and_body_spoofing_blocked(api_client, db_engine):
    """T2-F22-03: Approver self-ratification (incl. mixed-case/whitespace user_id and body spoofing) is blocked."""
    with db_engine.begin() as conn:
        seeded = _seed_boundary_issuer(conn, programmes=("climate",))
    cuuid = str(seeded["company_uuid"])

    mixed = api_client("mixed_approver")
    r_stage = mixed.put(
        f"/api/stewardship/lifecycle/{cuuid}/stage",
        json={
            "review_type": "initial_inclusion",
            "proposed_tier": "bilateral",
            "interaction_class": "Engagement",
            "coalition_role": "Lead Engager",
            "rationale_memo": "Staged by mixed_approver for self-ratification boundary test.",
            "actions": [{"programme_id": "nature", "action": "INCLUDE"}],
        },
    )
    assert r_stage.status_code in (200, 201)

    r_self = mixed.post(
        "/api/stewardship/lifecycle/batch-ratify",
        json={
            "company_uuids": [cuuid],
            "ratified_by": "approver_2",
            "validator_id": "approver_2",
        },
    )
    assert r_self.status_code in (403, 409, 422), (
        f"Self-ratification with body spoofing must be rejected, got {r_self.status_code} {r_self.text}"
    )


def test_t2_f22_04_overlay_conflict_flags_norm_violations_and_critical_hotspot(api_client, db_engine):
    """T2-F22-04: Terminating climate on Critical Hot-Spot (>=105M & composite>=72) triggers overlay conflict flags."""
    with db_engine.begin() as conn:
        seeded = _seed_boundary_issuer(
            conn,
            name="Critical Hotspot Utility AG",
            eur=185_000_000.0,
            composite=82.0,
            programmes=("climate", "norm_violations"),
            isin="DE0007777004",
        )
        seed_field_observation(conn, seeded["company_uuid"], "norm_violation_severity", canonical_value=5.0)
    cuuid = str(seeded["company_uuid"])

    analyst = api_client("analyst_1")
    r_stage = analyst.put(
        f"/api/stewardship/lifecycle/{cuuid}/stage",
        json={
            "review_type": "termination_review",
            "proposed_tier": "bilateral",
            "interaction_class": "Engagement",
            "coalition_role": "Lead Engager",
            "rationale_memo": "Testing overlay conflict guard on critical hot-spot climate exit.",
            "actions": [
                {"programme_id": "climate", "action": "TERMINATE", "exit_reason_code": "unresponsive_exhausted"},
            ],
        },
    )
    assert r_stage.status_code in (200, 201)
    flags = r_stage.json().get("overlay_conflict_flags") or r_stage.json().get("overlay_conflicts")
    assert isinstance(flags, list) and len(flags) >= 1, (
        f"Expected non-empty overlay_conflict_flags for Critical Climate Hot-Spot termination, got {r_stage.json()}"
    )


def test_t2_f22_05_coalition_role_alias_normalization_invalid_422_and_model_blocked(api_client, db_engine, e2e_env):
    """T2-F22-05: Alias roles normalize to canonical enum; 'Observer' returns 422; 'model' actor is blocked."""
    with db_engine.begin() as conn:
        seeded = _seed_boundary_issuer(conn, tier="letter", eur=60_000_000.0, isin="DE0007777005")
    cuuid = str(seeded["company_uuid"])

    analyst = api_client("analyst_1")
    for alias, expected in (
        ("Solo", "N/A (Individual)"),
        ("Lead", "Lead Engager"),
        ("Supporting", "Active Participant"),
    ):
        resp = analyst.put(
            f"/api/stewardship/lifecycle/{cuuid}/stage",
            json={
                "review_type": "periodic_continuation",
                "proposed_tier": "letter",
                "interaction_class": "Engagement",
                "coalition_role": alias,
                "rationale_memo": f"Alias check for {alias}.",
                "actions": [{"programme_id": "climate", "action": "CONTINUE"}],
            },
        )
        assert resp.status_code in (200, 201), f"Alias {alias!r} failed: {resp.status_code} {resp.text}"
        assert resp.json().get("coalition_role") == expected

    r_bad = analyst.put(
        f"/api/stewardship/lifecycle/{cuuid}/stage",
        json={
            "review_type": "periodic_continuation",
            "proposed_tier": "letter",
            "interaction_class": "Engagement",
            "coalition_role": "Observer",
            "rationale_memo": "Invalid role check.",
            "actions": [{"programme_id": "climate", "action": "CONTINUE"}],
        },
    )
    assert r_bad.status_code == 422

    model_tok = _register_model_user(e2e_env)
    model_client = api_client(model_tok)
    r_model = model_client.post(
        f"/api/stewardship/lifecycle/{cuuid}/ratify",
        json={
            "review_type": "periodic_continuation",
            "proposed_tier": "letter",
            "interaction_class": "Engagement",
            "coalition_role": "N/A (Individual)",
            "rationale_memo": "Model actor must never ratify.",
            "actions": [{"programme_id": "climate", "action": "CONTINUE"}],
        },
    )
    assert r_model.status_code in (401, 403), f"'model' actor must be blocked, got {r_model.status_code}"


# =============================================================================
# F23 — Selection Workbench Backend Boundary Cases (T2-F23-01..05)
# =============================================================================


def test_t2_f23_01_zero_action_lifecycle_ratify_rejected_422(api_client, db_engine):
    """T2-F23-01: Ratifying a lifecycle review with zero INCLUDE/CONTINUE/TERMINATE actions returns 422."""
    with db_engine.begin() as conn:
        seeded = _seed_boundary_issuer(conn, tier="letter", isin="DE0007777011")
    cuuid = str(seeded["company_uuid"])

    analyst = api_client("analyst_1")
    resp = analyst.post(
        f"/api/stewardship/lifecycle/{cuuid}/ratify",
        json={
            "review_type": "periodic_continuation",
            "proposed_tier": "letter",
            "interaction_class": "Engagement",
            "coalition_role": "N/A (Individual)",
            "rationale_memo": "Empty actions list must fail.",
            "actions": [],
        },
    )
    assert resp.status_code in (400, 422)


def test_t2_f23_02_bilateral_capacity_overflow_flagged_in_capacity_preview(api_client, db_engine):
    """T2-F23-02: Staging Bilateral reviews past max_slots flags capacity overflow cleanly."""
    analyst = api_client("analyst_1")
    r_init = analyst.get("/api/stewardship/lifecycle/capacity")
    assert r_init.status_code == 200, f"Initial capacity fetch failed: {r_init.status_code} {r_init.text}"
    max_slots = int(r_init.json().get("max_slots", r_init.json().get("max_bilateral_slots", 10)))

    with db_engine.begin() as conn:
        for idx in range(max_slots):
            _seed_boundary_issuer(
                conn,
                name=f"Bilateral Filled Co {idx}",
                isin=f"DE00077780{idx:02d}",
                tier="bilateral",
            )
        extra = _seed_boundary_issuer(
            conn,
            name="Bilateral Overflow Candidate",
            isin="DE0007778099",
            tier="letter",
        )

    r_stage = analyst.put(
        f"/api/stewardship/lifecycle/{extra['company_uuid']}/stage",
        json={
            "review_type": "initial_inclusion",
            "proposed_tier": "bilateral",
            "interaction_class": "Engagement",
            "coalition_role": "Lead Engager",
            "rationale_memo": "Trigger bilateral capacity overflow check.",
            "actions": [{"programme_id": "nature", "action": "INCLUDE"}],
        },
    )
    assert r_stage.status_code in (200, 201)

    r_cap = analyst.get("/api/stewardship/lifecycle/capacity")
    assert r_cap.status_code == 200
    cap = r_cap.json()
    proj = int(cap.get("proj_bilateral", cap.get("projected_bilateral", 0)))
    assert proj > max_slots, f"Expected projected bilateral {proj} > max_slots {max_slots}"
    assert cap.get("is_over_capacity") is True or cap.get("over_capacity") is True


def test_t2_f23_03_staging_and_unstaging_leaves_live_engagements_untouched(api_client, db_engine):
    """T2-F23-03: Staging then unstaging a lifecycle review leaves live engagements & programmes untouched."""
    with db_engine.begin() as conn:
        seeded = _seed_boundary_issuer(conn, tier="letter", programmes=("climate",), isin="DE0007777013")
    cuuid = str(seeded["company_uuid"])
    analyst = api_client("analyst_1")

    r_stage = analyst.put(
        f"/api/stewardship/lifecycle/{cuuid}/stage",
        json={
            "review_type": "initial_inclusion",
            "proposed_tier": "bilateral",
            "interaction_class": "Engagement",
            "coalition_role": "Lead Engager",
            "rationale_memo": "Temporary stage to be unstaged.",
            "actions": [{"programme_id": "nature", "action": "INCLUDE"}],
        },
    )
    assert r_stage.status_code in (200, 201)

    r_unstage = analyst.delete(f"/api/stewardship/lifecycle/{cuuid}/stage")
    assert r_unstage.status_code in (200, 204)

    with db_engine.connect() as conn:
        tier_now = conn.execute(
            text("SELECT coverage_tier FROM stw_engagements WHERE engagement_id = :eid"),
            {"eid": seeded["engagement_id"]},
        ).scalar_one()
        case_fk = resolve_col(conn, "stw_case_programmes", "case_id", "engagement_id")
        progs_now = set(
            conn.execute(
                text(f"SELECT programme_id FROM stw_case_programmes WHERE {case_fk} = :eid"),
                {"eid": seeded["engagement_id"]},
            ).scalars().all()
        )
    assert tier_now == "letter"
    assert progs_now == {"climate"}


def test_t2_f23_04_empty_batch_ratify_handled_cleanly(api_client, db_engine):
    """T2-F23-04: Empty batch-ratify payload returns 422/400 or safe zero-item no-op (never 500)."""
    approver = api_client("approver_1")
    resp = approver.post("/api/stewardship/lifecycle/batch-ratify", json={"company_uuids": []})
    assert resp.status_code in (200, 400, 422), f"Unexpected status on empty batch-ratify: {resp.status_code} {resp.text}"
    if resp.status_code == 200:
        ratified = resp.json().get("ratified", resp.json().get("count", 0))
        assert ratified == 0 or ratified == []


def test_t2_f23_05_r5_strict_eur_across_lifecycle_and_capacity_payloads(api_client, db_engine):
    """T2-F23-05: Strict R5 zero '$'/'£' currency audit across lifecycle candidates, dossier, and capacity."""
    with db_engine.begin() as conn:
        seeded = _seed_boundary_issuer(conn, isin="DE0007777015")
    analyst = api_client("analyst_1")
    for url in (
        "/api/stewardship/lifecycle/candidates",
        f"/api/stewardship/lifecycle/{seeded['company_uuid']}/dossier",
        "/api/stewardship/lifecycle/capacity",
    ):
        resp = analyst.get(url)
        assert resp.status_code == 200, f"GET {url} failed: {resp.status_code} {resp.text}"
        assert_no_non_eur_currency(resp.json())


# =============================================================================
# F24 — War-Room, Barriers & Drawers Boundary Cases (T2-F24-01..05)
# =============================================================================


def test_t2_f24_01_delete_last_active_programme_rejected_422(api_client, db_engine):
    """T2-F24-01: DELETE .../programmes/{prog} on the last remaining active programme returns 422."""
    with db_engine.begin() as conn:
        seeded = _seed_boundary_issuer(conn, programmes=("climate",), isin="DE0007777021")

    approver = api_client("approver_1")
    resp = approver.delete(f"/api/stewardship/issuers/{seeded['company_uuid']}/programmes/climate")
    assert resp.status_code == 422, f"Expected 422 when removing last active programme, got {resp.status_code} {resp.text}"


def test_t2_f24_02_unknown_company_uuid_404_and_invalid_region_latam_422(api_client, db_engine):
    """T2-F24-02: Unknown company_uuid returns 404; unsupported region='LATAM' returns 422."""
    with db_engine.begin() as conn:
        seeded = _seed_boundary_issuer(conn, isin="DE0007777022")

    viewer = api_client("viewer")
    assert_openapi_path_registered(viewer, "/api/stewardship/issuers/{company_uuid}/warroom", method="get")
    assert_openapi_path_registered(viewer, "/api/stewardship/issuers/{company_uuid}/sector-barriers", method="get")
    unknown_id = str(uuid.uuid4())
    assert viewer.get(f"/api/stewardship/issuers/{unknown_id}/warroom").status_code == 404
    assert viewer.get(f"/api/stewardship/issuers/{unknown_id}/sector-barriers").status_code == 404

    r_latam = viewer.get(
        f"/api/stewardship/issuers/{seeded['company_uuid']}/sector-barriers",
        params={"region": "LATAM"},
    )
    assert r_latam.status_code == 422


def test_t2_f24_03_r8_polarity_inversion_guard_eu_us_china(api_client, db_engine):
    """T2-F24-03: Sector barriers strictly preserve R8 H/M/L feasibility polarity across EU, US, and China."""
    with db_engine.begin() as conn:
        seeded = _seed_boundary_issuer(conn, isin="DE0007777023")
        if has_table(conn, "stw_sector_material_risks"):
            _insert_dynamic(
                conn,
                "stw_sector_material_risks",
                {
                    "sector_risk_id": "sr_util_r8_t2",
                    "sector_code": "utilities",
                    "risk_pillar": "Transition",
                    "risk_title": "Thermal generation stranding risk",
                    "materiality_level": "Critical",
                    "rationale": "EU ETS tightening and grid decarbonisation.",
                    "linked_barrier_sector": "Power & Utilities",
                    "policy_version": "v2.4",
                },
                on_conflict_do_nothing=True,
            )
        if has_table(conn, "barrier_facts"):
            for code, region, fact_name, val in (
                ("PWR-R1", "European Union", "price", 85.0),
                ("PWR-R1", "United States", "price", 32.0),
                ("PWR-R1", "China", "price", 12.0),
            ):
                seed_barrier_fact(
                    conn,
                    code=code,
                    region=region,
                    fact=fact_name,
                    value=val,
                    unit="tCO2",
                    quote=f"Verified {code} policy feasibility fact for {region}.",
                )

    viewer = api_client("viewer")
    for reg in ("EU", "US", "China"):
        resp = viewer.get(f"/api/stewardship/issuers/{seeded['company_uuid']}/sector-barriers", params={"region": reg})
        assert resp.status_code == 200
        text_body = json.dumps(resp.json())
        assert any(f'"{r}"' in text_body for r in ("H", "M", "L")), f"Expected H/M/L barrier rating for {reg}"
        assert "High Barrier (H)" not in text_body
        assert "Low Barrier (L)" not in text_body
        assert "L = High Feasibility" not in text_body
        assert "h = high barrier" not in text_body.lower()
        assert "l = low barrier" not in text_body.lower()


def test_t2_f24_04_idempotent_reenroll_existing_programme_no_duplicates(api_client, db_engine):
    """T2-F24-04: Re-enrolling an already-active programme is idempotent (no duplicate links or objectives)."""
    with db_engine.begin() as conn:
        seeded = _seed_boundary_issuer(conn, programmes=("climate",), isin="DE0007777024")
    cuuid = str(seeded["company_uuid"])

    approver = api_client("approver_1")
    r1 = approver.post(f"/api/stewardship/issuers/{cuuid}/programmes/climate")
    r2 = approver.post(f"/api/stewardship/issuers/{cuuid}/programmes/climate")
    assert r1.status_code in (200, 201) and r2.status_code in (200, 201)

    with db_engine.connect() as conn:
        case_fk = resolve_col(conn, "stw_case_programmes", "case_id", "engagement_id")
        link_count = conn.execute(
            text(
                f"SELECT COUNT(*) FROM stw_case_programmes "
                f"WHERE {case_fk} = :eid AND programme_id = 'climate'"
            ),
            {"eid": seeded["engagement_id"]},
        ).scalar_one()
        obj_count = conn.execute(
            text(
                "SELECT COUNT(*) FROM stw_objectives "
                "WHERE engagement_id = :eid AND library_code = 'CLIM-STRAT-01'"
            ),
            {"eid": seeded["engagement_id"]},
        ).scalar_one()
    assert link_count == 1
    assert obj_count == 1


def test_t2_f24_05_stale_barrier_facts_over_548d_preserves_confidence_orthogonally(api_client, db_engine):
    """T2-F24-05: Stale barrier_facts (>548 days old) flag staleness while preserving confidence='high'."""
    old_ts = (datetime.now(UTC) - timedelta(days=620)).isoformat()
    with db_engine.begin() as conn:
        seeded = _seed_boundary_issuer(conn, isin="DE0007777025")
        if has_table(conn, "stw_sector_material_risks"):
            _insert_dynamic(
                conn,
                "stw_sector_material_risks",
                {
                    "sector_risk_id": "sr_util_stale_t2",
                    "sector_code": "utilities",
                    "risk_pillar": "Transition",
                    "risk_title": "Utility grid storage readiness",
                    "materiality_level": "High",
                    "rationale": "EU utility transition benchmark.",
                    "linked_barrier_sector": "Power & Utilities",
                    "policy_version": "v2.4",
                },
                on_conflict_do_nothing=True,
            )
        if has_table(conn, "barrier_facts"):
            bf_id = seed_barrier_fact(
                conn,
                code="PWR-T1",
                region="European Union",
                fact="re_lcoe",
                value=42.0,
                unit="MWh",
                quote="Historical EU utility solar LCOE benchmark.",
            )
            conn.execute(
                text("UPDATE barrier_facts SET entered_at = :entered_at WHERE id = :fid"),
                {"entered_at": old_ts, "fid": bf_id},
            )

    viewer = api_client("viewer")
    resp = viewer.get(f"/api/stewardship/issuers/{seeded['company_uuid']}/sector-barriers", params={"region": "EU"})
    assert resp.status_code == 200
    body_str = json.dumps(resp.json()).lower()
    assert '"high"' in body_str, "Stale barrier must retain confidence='high' orthogonally"
    assert '"is_stale": true' in body_str or '"stale": true' in body_str


# =============================================================================
# F25 — War-Room Action Workbench & Composers Boundary Cases (T2-F25-01..05)
# =============================================================================


def test_t2_f25_01_passive_signatory_l3_and_active_participant_l5_blocked(api_client, db_engine):
    """T2-F25-01: Passive Signatory L3+ and Active Participant L5 are rejected (422 / DB role-cap trigger)."""
    with db_engine.begin() as conn:
        passive = _seed_boundary_issuer(conn, name="Passive Co", coalition_role="Passive Signatory", isin="DE0007777031")
        active = _seed_boundary_issuer(conn, name="Active Co", coalition_role="Active Participant", isin="DE0007777032")

    analyst = api_client("analyst_1")
    r_pass = analyst.post(
        "/api/stewardship/voice/assessments",
        json={
            "case_id": passive["engagement_id"],
            "objective_id": passive["objective_id"],
            "assessment_date": "2025-04-12",
            "investor_described_outputs": "Signed collaborative letter.",
            "verifiable_outcomes": "Issuer published update.",
            "external_confounders": "Sector peer pressure and regulation.",
            "supporting_artifact_ref": "Letter p.1",
            "influence_level": 3,
            "influence_rationale": "Should be blocked by Passive Signatory cap <= 2.",
        },
    )
    assert r_pass.status_code in (400, 422), f"Passive Signatory L3 must be blocked, got {r_pass.status_code}"

    r_act = analyst.post(
        "/api/stewardship/voice/assessments",
        json={
            "case_id": active["engagement_id"],
            "objective_id": active["objective_id"],
            "assessment_date": "2025-04-12",
            "investor_described_outputs": "Co-presented technical brief.",
            "verifiable_outcomes": "Issuer revised strategy.",
            "external_confounders": "Regulatory carbon pricing.",
            "supporting_artifact_ref": "Minutes p.3",
            "influence_level": 5,
            "influence_rationale": "Should be blocked by Active Participant cap <= 4.",
        },
    )
    assert r_act.status_code in (400, 422), f"Active Participant L5 must be blocked, got {r_act.status_code}"


def test_t2_f25_02_l3_plus_whitespace_confounders_not_required_and_self_approval_blocked(api_client, db_engine):
    """T2-F25-02: L3+ whitespace confounders, validation_status='Not Required', and self-approval are all blocked."""
    with db_engine.begin() as conn:
        seeded = _seed_boundary_issuer(conn, coalition_role="Lead Engager", isin="DE0007777033")

    analyst = api_client("analyst_1")
    r_ws = analyst.post(
        "/api/stewardship/voice/assessments",
        json={
            "case_id": seeded["engagement_id"],
            "objective_id": seeded["objective_id"],
            "assessment_date": "2025-04-12",
            "investor_described_outputs": "Board call.",
            "verifiable_outcomes": "Target updated.",
            "external_confounders": "   \t\n  ",
            "supporting_artifact_ref": "AR p.10",
            "influence_level": 4,
            "influence_rationale": "Blank confounders must fail.",
        },
    )
    assert r_ws.status_code == 422

    r_nr = analyst.post(
        "/api/stewardship/voice/assessments",
        json={
            "case_id": seeded["engagement_id"],
            "objective_id": seeded["objective_id"],
            "assessment_date": "2025-04-12",
            "investor_described_outputs": "Board call.",
            "verifiable_outcomes": "Target updated.",
            "external_confounders": "EU ETS policy shift.",
            "supporting_artifact_ref": "AR p.10",
            "influence_level": 3,
            "validation_status": "Not Required",
            "influence_rationale": "Not Required on L3+ must fail.",
        },
    )
    assert r_nr.status_code == 422

    approver = api_client("approver_1")
    r_ok = approver.post(
        "/api/stewardship/voice/assessments",
        json={
            "case_id": seeded["engagement_id"],
            "objective_id": seeded["objective_id"],
            "assessment_date": "2025-04-12",
            "investor_described_outputs": "Board call.",
            "verifiable_outcomes": "Target updated.",
            "external_confounders": "EU ETS policy shift.",
            "supporting_artifact_ref": "AR p.10",
            "influence_level": 4,
            "influence_rationale": "Submitted by approver_1 for self-validation test.",
        },
    )
    assert r_ok.status_code in (200, 201)
    aid = r_ok.json()["assessment_id"]
    r_self = approver.post(
        f"/api/stewardship/voice/{aid}/validate",
        json={"decision": "Approved", "validator_comment": "Self approval must fail."},
    )
    assert r_self.status_code in (403, 409, 422)


def test_t2_f25_03_e6_advocacy_pressure_without_approver_blocked(api_client, db_engine):
    """T2-F25-03: Analyst cannot send/approve E6 advocacy_pressure email directly without Approver Four-Eyes."""
    with db_engine.begin() as conn:
        seeded = _seed_boundary_issuer(conn, isin="DE0007777034")
    cuuid = str(seeded["company_uuid"])

    analyst = api_client("analyst_1")
    for forbidden_status in ("approved", "sent"):
        resp = analyst.post(
            f"/api/stewardship/issuers/{cuuid}/outreach-email/ratify",
            json={
                "e6_interaction_type": "advocacy_pressure",
                "workflow_status": forbidden_status,
                "subject": "Unauthorized E6 Advocacy Letter",
                "body": "Must be blocked without approver Four-Eyes.",
            },
        )
        assert resp.status_code in (403, 422), (
            f"Analyst direct E6 {forbidden_status!r} must be blocked, got {resp.status_code}"
        )


def test_t2_f25_04_non_approver_ballot_override_forbidden_403(api_client, db_engine):
    """T2-F25-04: analyst and viewer attempting AGM ballot override receive 403 and vote_decisions stays unchanged."""
    with db_engine.begin() as conn:
        seeded = _seed_boundary_issuer(conn, isin="DE0007777035")
        item_id = seed_vote_chain(
            conn,
            seeded["company_uuid"],
            meeting_id="mtg_t2_04",
            item_id="itm_t2_04",
            decision_id="dec_t2_04",
            vote="FOR",
            against_management=False,
        )

    for role in ("viewer", "analyst_1"):
        client = api_client(role)
        resp = client.post(
            f"/api/stewardship/issuers/{seeded['company_uuid']}/ballots/{item_id}/override",
            json={"vote": "AGAINST", "vote_rationale": "Unauthorized override."},
        )
        assert resp.status_code == 403, f"Expected 403 for {role} ballot override, got {resp.status_code}"

    with db_engine.connect() as conn:
        current_vote = conn.execute(
            text("SELECT vote FROM vote_decisions WHERE decision_id = 'dec_t2_04'")
        ).scalar_one()
    assert current_vote == "FOR"


def test_t2_f25_05_zero_form_capture_dialogue_creates_zero_watchdog_commitments(api_client, db_engine):
    """T2-F25-05: Zero-Form Capture with interaction_class='Dialogue' creates 0 Watchdog commitments."""
    with db_engine.begin() as conn:
        seeded = _seed_boundary_issuer(
            conn,
            name="Dialogue Only SA",
            interaction_class="Dialogue",
            coalition_role="N/A (Individual)",
            isin="DE0007777036",
        )

    analyst = api_client("analyst_1")
    resp = analyst.post(
        "/api/stewardship/capture/commit",
        json={
            "company_uuid": str(seeded["company_uuid"]),
            "case_id": seeded["engagement_id"],
            "objective_id": seeded["objective_id"],
            "interaction_class": "Dialogue",
            "e6_interaction_type": "informational",
            "channel": "PM Voice Capture",
            "company_counterparty_level": "Investor Relations",
            "company_receptiveness": "Medium - Neutral / Cautious",
            "summary": "Routine Q2 IR check-in call.",
            "commitment_text": "Mentioned general sustainability report timeline.",
        },
    )
    assert resp.status_code in (200, 201), f"Dialogue capture failed: {resp.status_code} {resp.text}"

    with db_engine.connect() as conn:
        case_fk = resolve_col(conn, "stw_commitments", "engagement_id", "case_id")
        cmt_count = conn.execute(
            text(f"SELECT COUNT(*) FROM stw_commitments WHERE {case_fk} = :eid"),
            {"eid": seeded["engagement_id"]},
        ).scalar_one()
        voice_elig = conn.execute(
            text("SELECT voice_eligible FROM stw_engagements WHERE engagement_id = :eid"),
            {"eid": seeded["engagement_id"]},
        ).scalar_one()
    assert voice_elig is False
    assert cmt_count == 0, "Routine Dialogue capture MUST NOT auto-create Watchdog commitments"


# =============================================================================
# F26 — Triage Inbox & Evidence Drawer Boundary Cases (T2-F26-01..05)
# =============================================================================


def _seed_single_triage_voice(conn: Any, *, assessed_by: str = "approver_1") -> dict[str, Any]:
    seeded = _seed_boundary_issuer(conn, isin=f"DE0007779{uuid.uuid4().hex[:3].upper()}")
    ev_id = seed_evidence_assessment(
        conn,
        seeded["engagement_id"],
        seeded["objective_id"],
        assessed_by=assessed_by,
        influence_level=4,
        external_confounders="EU ETS tailwinds and regulation.",
        validation_status="Pending Review",
        grounded_document_id=seeded["doc_id"],
    )
    return {**seeded, "assessment_id": ev_id}


def test_t2_f26_01_triage_self_ratification_rejected(api_client, db_engine):
    """T2-F26-01: Approver self-ratification on Triage item is rejected (403/422) and item stays pending."""
    with db_engine.begin() as conn:
        _seed_single_triage_voice(conn, assessed_by="approver_1")

    approver_1 = api_client("approver_1")
    r_list = approver_1.get("/api/stewardship/triage", params={"status": "pending"})
    assert r_list.status_code == 200
    items = r_list.json().get("items") or r_list.json().get("triage") or r_list.json()
    voice_item = next(i for i in items if "voice" in str(i.get("category", i.get("kind", ""))).lower())

    r_self = approver_1.post(
        f"/api/stewardship/triage/{voice_item['id']}/ratify",
        json={"mode": "primary", "rationale": "Self ratification must fail."},
    )
    assert r_self.status_code in (403, 409, 422)


def test_t2_f26_02_triage_double_ratify_rejected_409_or_idempotent_no_duplicate_escalation(api_client, db_engine):
    """T2-F26-02: Double-ratifying an already-ratified Triage item returns 409 and never duplicates audit/events."""
    with db_engine.begin() as conn:
        seeded = _seed_single_triage_voice(conn, assessed_by="analyst_1")

    approver_1 = api_client("approver_1")
    r_list = approver_1.get("/api/stewardship/triage", params={"status": "pending"})
    assert r_list.status_code == 200
    items = r_list.json().get("items") or r_list.json().get("triage") or r_list.json()
    voice_item = next(i for i in items if "voice" in str(i.get("category", i.get("kind", ""))).lower())

    r_first = approver_1.post(
        f"/api/stewardship/triage/{voice_item['id']}/ratify",
        json={"mode": "primary", "rationale": "First valid Four-Eyes approval."},
    )
    assert r_first.status_code == 200

    r_second = approver_1.post(
        f"/api/stewardship/triage/{voice_item['id']}/ratify",
        json={"mode": "primary", "rationale": "Duplicate submission must be rejected."},
    )
    assert r_second.status_code in (400, 409, 422)

    with db_engine.connect() as conn:
        ev_count = conn.execute(
            text(
                "SELECT COUNT(*) FROM stw_validation_events "
                "WHERE assessment_id = :aid AND to_status = 'Approved'"
            ),
            {"aid": seeded["assessment_id"]},
        ).scalar_one()
    assert ev_count == 1


def test_t2_f26_03_triage_ratify_invalid_mode_422(api_client, db_engine):
    """T2-F26-03: Invalid mode on POST /api/stewardship/triage/{id}/ratify returns 422."""
    with db_engine.begin() as conn:
        _seed_single_triage_voice(conn, assessed_by="analyst_1")

    approver_1 = api_client("approver_1")
    r_list = approver_1.get("/api/stewardship/triage", params={"status": "pending"})
    assert r_list.status_code == 200
    items = r_list.json().get("items") or r_list.json().get("triage") or r_list.json()
    voice_item = next(i for i in items if "voice" in str(i.get("category", i.get("kind", ""))).lower())

    resp = approver_1.post(
        f"/api/stewardship/triage/{voice_item['id']}/ratify",
        json={"mode": "force_override", "rationale": "Invalid mode test."},
    )
    assert resp.status_code == 422


def test_t2_f26_04_triage_ratify_viewer_and_model_rejected_403(api_client, db_engine, e2e_env):
    """T2-F26-04: viewer and reserved 'model' principal are rejected (403/401) on triage ratify."""
    with db_engine.begin() as conn:
        _seed_single_triage_voice(conn, assessed_by="analyst_1")

    approver_1 = api_client("approver_1")
    r_list = approver_1.get("/api/stewardship/triage", params={"status": "pending"})
    assert r_list.status_code == 200
    items = r_list.json().get("items") or r_list.json().get("triage") or r_list.json()
    item_id = items[0]["id"]

    viewer = api_client("viewer")
    assert viewer.post(f"/api/stewardship/triage/{item_id}/ratify", json={"mode": "primary", "rationale": "x"}).status_code == 403

    model_tok = _register_model_user(e2e_env, token="tok_e2e_model_triage")
    model_client = api_client(model_tok)
    r_model = model_client.post(f"/api/stewardship/triage/{item_id}/ratify", json={"mode": "primary", "rationale": "x"})
    assert r_model.status_code in (401, 403)


def test_t2_f26_05_unknown_evidence_id_returns_404(api_client, db_engine):
    """T2-F26-05: GET /api/evidence/nonexistent returns 404 (only when /api/evidence/{evidence_id} is mounted)."""
    viewer = api_client("viewer")
    assert_openapi_path_registered(viewer, "/api/evidence/{evidence_id}", method="get")
    resp = viewer.get("/api/evidence/nonexistent-evidence-id-999")
    assert resp.status_code == 404


# =============================================================================
# F27 — Policy Simulator & Activation Boundary Cases (T2-F27-01..05)
# =============================================================================


def test_t2_f27_01_stage_draft_retired_tier_keys_and_malformed_json_rejected_422(api_client, db_engine):
    """T2-F27-01: Staging JDM with retired tier keys or malformed graph JSON returns 422 with zero rows inserted."""
    analyst = api_client("analyst_1")
    for retired in RETIRED_TIER_KEYS:
        resp = analyst.post(
            "/api/stewardship/policies/stage-draft",
            json={
                "policy_id": "coverage_policy",
                "version": f"v-bad-{retired}",
                "domain": "coverage",
                "graph_json": _valid_jdm_graph(tier_value=retired),
            },
        )
        assert resp.status_code == 422, f"Retired tier key {retired!r} must be rejected 422, got {resp.status_code}"

    r_malformed = analyst.post(
        "/api/stewardship/policies/stage-draft",
        json={
            "policy_id": "coverage_policy",
            "version": "v-malformed",
            "domain": "coverage",
            "graph_json": {"not_nodes": "invalid"},
        },
    )
    assert r_malformed.status_code == 422


def test_t2_f27_02_policy_self_activation_blocked(api_client, db_engine):
    """T2-F27-02: Approver cannot activate a policy draft they saved themselves (Four-Eyes violation)."""
    approver_1 = api_client("approver_1")
    r_stage = approver_1.post(
        "/api/stewardship/policies/stage-draft",
        json={
            "policy_id": "coverage_policy",
            "version": "v2.5-self-rc1",
            "domain": "coverage",
            "graph_json": _valid_jdm_graph("bilateral"),
        },
    )
    assert r_stage.status_code in (200, 201)
    draft_id = r_stage.json().get("policy_version_id") or r_stage.json().get("id") or "coverage_policy"

    r_self = approver_1.post(f"/api/stewardship/policies/{draft_id}/activate", json={"version": "v2.5-self-rc1"})
    assert r_self.status_code in (403, 409, 422)


def test_t2_f27_03_analyst_and_viewer_policy_activate_403(api_client, db_engine):
    """T2-F27-03: analyst and viewer attempting to activate a staged policy receive 403."""
    analyst = api_client("analyst_1")
    r_stage = analyst.post(
        "/api/stewardship/policies/stage-draft",
        json={
            "policy_id": "coverage_policy",
            "version": "v2.5-rbac-rc1",
            "domain": "coverage",
            "graph_json": _valid_jdm_graph("bilateral"),
        },
    )
    assert r_stage.status_code in (200, 201)
    draft_id = r_stage.json().get("policy_version_id") or r_stage.json().get("id") or "coverage_policy"

    for role in ("analyst_1", "analyst_2", "viewer"):
        client = api_client(role)
        resp = client.post(f"/api/stewardship/policies/{draft_id}/activate", json={"version": "v2.5-rbac-rc1"})
        assert resp.status_code == 403, f"Expected 403 for {role} policy activate, got {resp.status_code}"


def test_t2_f27_04_simulate_boundary_parameter_extremes_preserve_universe_total(api_client, db_engine):
    """T2-F27-04: Extreme simulation params preserve bilateral+letter+monitor == universe_size, zero NaN/negative."""
    with db_engine.begin() as conn:
        _seed_boundary_issuer(conn, name="Issuer Min", eur=10_000_000.0, isin="DE0007777041")
        _seed_boundary_issuer(conn, name="Issuer Mid", eur=60_000_000.0, isin="DE0007777042")
        _seed_boundary_issuer(conn, name="Issuer Max", eur=200_000_000.0, isin="DE0007777043")

    analyst = api_client("analyst_1")
    extreme_cases = (
        {"bilateral_aum_threshold_eur": 25_000_000, "stalled_sla_days": 30, "walk_talk_gap_trigger": 10},
        {"bilateral_aum_threshold_eur": 150_000_000, "stalled_sla_days": 90, "walk_talk_gap_trigger": 45},
    )
    for params in extreme_cases:
        resp = analyst.post("/api/stewardship/policies/simulate", json=params)
        assert resp.status_code == 200, f"Simulate extreme {params} failed: {resp.status_code} {resp.text}"
        body = resp.json()
        sim_dist = body.get("sim_distribution") or (body.get("distribution") or {}).get("sim") or {}
        counts = [int(sim_dist.get(k, 0)) for k in ("bilateral", "letter", "monitor")]
        assert all(c >= 0 for c in counts)
        assert sum(counts) == 3
        kpis = body.get("kpis", body)
        for key in ("tiers_flipped", "new_triggers", "ballots_flipped", "team_capacity_hours_delta"):
            assert math.isfinite(float(kpis[key]))


def test_t2_f27_05_unstaged_unactivated_draft_never_mutates_live_selection_workbench(api_client, db_engine):
    """T2-F27-05: Staging v2.5-rc-unactivated without activation never mutates live Selection Workbench."""
    with db_engine.begin() as conn:
        _seed_boundary_issuer(conn, name="Stable Issuer AG", eur=60_000_000.0, tier="letter", isin="DE0007777045")

    analyst = api_client("analyst_1")
    before = analyst.get("/api/stewardship/lifecycle/candidates").json()
    before_active = analyst.get("/api/stewardship/policies/active").json()

    r_stage = analyst.post(
        "/api/stewardship/policies/stage-draft",
        json={
            "policy_id": "coverage_policy",
            "version": "v2.5-rc-unactivated",
            "domain": "coverage",
            "graph_json": _valid_jdm_graph("bilateral"),
        },
    )
    assert r_stage.status_code in (200, 201)

    after = analyst.get("/api/stewardship/lifecycle/candidates").json()
    after_active = analyst.get("/api/stewardship/policies/active").json()
    assert after_active.get("version") == before_active.get("version")
    assert "v2.5-rc-unactivated" not in json.dumps(after)
    assert after == before


# =============================================================================
# F28 — M3 Auth, Methods, Malformed UUID & EUR Audit Boundaries (T2-F28-01..05)
# =============================================================================


def test_t2_f28_01_unauthenticated_401_across_all_m3_endpoints(api_client):
    """T2-F28-01: Unauthenticated requests receive 401 across all new M3 endpoints."""
    anon = api_client(None)
    sample_uuid = str(uuid.uuid4())
    assert anon.get("/api/stewardship/triage").status_code == 401
    assert anon.get("/api/stewardship/studio/summary").status_code == 401
    assert anon.get("/api/stewardship/lifecycle/candidates").status_code == 401
    assert anon.get(f"/api/stewardship/issuers/{sample_uuid}/warroom").status_code == 401
    assert anon.post("/api/stewardship/policies/simulate", json={}).status_code == 401
    assert anon.post("/api/stewardship/capture/extract", json={"raw_text": "test"}).status_code == 401


def test_t2_f28_02_invalid_http_methods_405_on_readonly_m3_endpoints(api_client):
    """T2-F28-02: Invalid HTTP method (DELETE) returns 405 on read-only M3 endpoints."""
    approver = api_client("approver_1")
    for path in (
        "/api/stewardship/triage",
        "/api/stewardship/studio/summary",
        "/api/stewardship/audit-log",
        "/api/stewardship/lifecycle/candidates",
    ):
        resp = approver.delete(path)
        assert resp.status_code == 405, f"Expected 405 for DELETE {path}, got {resp.status_code}"


def test_t2_f28_03_malformed_uuid_422_on_warroom_and_lifecycle_dossier(api_client):
    """T2-F28-03: Malformed non-UUID path param returns 422/400 cleanly (never 500)."""
    viewer = api_client("viewer")
    r_wr = viewer.get("/api/stewardship/issuers/not-a-uuid/warroom")
    r_dos = viewer.get("/api/stewardship/lifecycle/not-a-uuid/dossier")
    assert r_wr.status_code in (400, 422), f"Malformed warroom UUID returned {r_wr.status_code}"
    assert r_dos.status_code in (400, 422), f"Malformed dossier UUID returned {r_dos.status_code}"


def test_t2_f28_04_viewer_forbidden_403_on_all_mutating_m3_endpoints(api_client, db_engine):
    """T2-F28-04: viewer receives 403 Forbidden across all mutating M3 endpoints."""
    with db_engine.begin() as conn:
        seeded = _seed_boundary_issuer(conn, isin="DE0007777054")
    cuuid = str(seeded["company_uuid"])
    viewer = api_client("viewer")

    checks = (
        viewer.put(f"/api/stewardship/lifecycle/{cuuid}/stage", json={"actions": []}),
        viewer.post(f"/api/stewardship/lifecycle/{cuuid}/ratify", json={"actions": []}),
        viewer.post("/api/stewardship/lifecycle/batch-ratify", json={"company_uuids": [cuuid]}),
        viewer.post("/api/stewardship/voice/assessments", json={}),
        viewer.post("/api/stewardship/capture/commit", json={}),
        viewer.post("/api/stewardship/policies/stage-draft", json={"policy_id": "p", "version": "v1", "graph_json": {}}),
        viewer.post("/api/stewardship/policies/coverage_policy/activate", json={"version": "v1"}),
        viewer.post("/api/stewardship/triage/item-1/ratify", json={"mode": "primary", "rationale": "no"}),
    )
    for resp in checks:
        assert resp.status_code == 403, f"viewer mutation must return 403, got {resp.status_code} {resp.text}"


def test_t2_f28_05_zero_non_eur_currency_leakage_across_all_m3_responses(api_client, db_engine):
    """T2-F28-05: Strict R5 zero '$'/'£' currency audit across all M3 API responses."""
    with db_engine.begin() as conn:
        seeded = _seed_boundary_issuer(conn, isin="DE0007777055")
    cuuid = str(seeded["company_uuid"])
    analyst = api_client("analyst_1")

    responses = (
        analyst.get("/api/stewardship/triage"),
        analyst.get("/api/stewardship/studio/summary"),
        analyst.get("/api/stewardship/lifecycle/candidates"),
        analyst.get(f"/api/stewardship/lifecycle/{cuuid}/dossier"),
        analyst.get("/api/stewardship/lifecycle/capacity"),
        analyst.get(f"/api/stewardship/issuers/{cuuid}/warroom"),
        analyst.post("/api/stewardship/policies/simulate", json={"bilateral_aum_threshold_eur": 50_000_000}),
    )
    for resp in responses:
        assert resp.status_code == 200, f"M3 EUR audit endpoint failed: {resp.status_code} {resp.text}"
        assert_no_non_eur_currency(resp.json())
