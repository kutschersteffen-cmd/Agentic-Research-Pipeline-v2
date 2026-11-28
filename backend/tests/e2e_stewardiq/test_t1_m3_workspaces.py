"""StewardIQ E2E Tier 1 — Milestone M3 Workspaces, Lifecycle & Policy Suite (F22–F28, 35 happy-path tests).

Strictly opaque-box, requirement-driven tests covering:
- F22: Backend Selection Lifecycle & Multi-Source Preset Expectations API (R1, R5, R7)
- F23: Backend Lifecycle Contracts powering Workspace 3 `SelectionWorkbench.tsx` (R1, R5, R7)
- F24: Backend 360° Issuer War-Room, Sector Barriers (R8) & History Drawers (R4, R8)
- F25: Issuer War-Room 5-Tab Action Workbench & Composers — Watchdog, VOICE, AGM Shield, Briefing/E6/Sparring, Capture (R1, R7, E6)
- F26: Triage Inbox (6 Checkpoint Categories), Evidence Grounding Drawer, Studio Summary & Audit Log (R1, R2)
- F27: Policy Simulator, Python `zen-engine==2.0.2` Lockstep Determinism & Live Policy-to-Selection Sync (R1, R2)
- F28: 7-Workspace Backend/OpenAPI Consolidation & Sync Contract
"""

from __future__ import annotations

import importlib
import importlib.metadata
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text

from tests.e2e_stewardiq._helpers import (
    BUILTIN_PROGRAMMES,
    assert_no_non_eur_currency,
    ensure_stewardiq_programmes,
    has_table,
    resolve_col,
    seed_activity,
    seed_barrier_fact,
    seed_commitment,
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

pytestmark = [pytest.mark.e2e, pytest.mark.tier1]

BACKEND_DIR = Path(__file__).resolve().parents[2]

CANONICAL_JDM_GRAPH: dict[str, Any] = {
    "contentType": "application/vnd.gorules.decision",
    "nodes": [
        {"id": "input", "type": "inputNode", "name": "request", "position": {"x": 50, "y": 100}},
        {
            "id": "tier_table",
            "type": "decisionTableNode",
            "name": "Stewardship Tiering",
            "position": {"x": 280, "y": 100},
            "content": {
                "hitPolicy": "first",
                "inputs": [
                    {"id": "in_eur", "field": "exposure_eur", "name": "Exposure EUR"},
                    {"id": "in_gap", "field": "walk_talk_gap", "name": "Walk Talk Gap"},
                ],
                "outputs": [
                    {"id": "out_tier", "field": "tier", "name": "Tier"},
                    {"id": "out_chair", "field": "chair_vote_flag", "name": "Chair Vote Flag"},
                ],
                "rules": [
                    {"_id": "r1", "in_eur": ">= 50000000", "in_gap": ">= 20", "out_tier": "'bilateral'", "out_chair": "true"},
                    {"_id": "r2", "in_eur": ">= 25000000", "in_gap": "", "out_tier": "'letter'", "out_chair": "false"},
                    {"_id": "r3", "in_eur": "", "in_gap": "", "out_tier": "'monitor'", "out_chair": "false"},
                ],
            },
        },
        {"id": "output", "type": "outputNode", "name": "response", "position": {"x": 540, "y": 100}},
    ],
    "edges": [
        {"id": "e1", "sourceId": "input", "targetId": "tier_table"},
        {"id": "e2", "sourceId": "tier_table", "targetId": "output"},
    ],
}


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


def _seed_m3_expectations(conn: Any) -> dict[str, str]:
    """Seed built-in programmes, objective library entries, and preset expectations."""
    ensure_stewardiq_programmes(conn)
    exp_map = {
        "climate": ("EXP-CLIM-01", "CLIM-STRAT-01", "Environmental", "SBTi 2030 Net Zero Plan"),
        "nature": ("EXP-NAT-01", "NAT-OPER-01", "Environmental", "TNFD Nature Impact Disclosure"),
        "governance": ("EXP-GOV-01", "GOV-OPER-01", "Governance", "Board Climate Committee"),
        "ai": ("EXP-AI-01", "AI-TRAN-01", "Governance", "AI Safety & Risk Oversight"),
        "supply_chain": ("EXP-SUP-01", "SUP-OPER-01", "Social", "Human Rights Due Diligence"),
        "norm_violations": ("EXP-NORM-01", "NORM-STRAT-01", "Social", "UNGC Remediation Plan"),
    }
    for prog_id, (exp_id, lib_code, pillar, title) in exp_map.items():
        seed_objective_library_item(conn, lib_code, esg_pillar=pillar, esg_theme=title)
        if has_table(conn, "stw_programme_expectations"):
            _insert_dynamic(
                conn,
                "stw_programme_expectations",
                {
                    "expectation_id": exp_id,
                    "programme_id": prog_id,
                    "library_code": lib_code,
                    "title": title,
                    "expectation_rule": f"Verify issuer discloses {title}",
                    "ambition_level": "Strategic",
                    "display_order": 1,
                    "active": True,
                },
                on_conflict_do_nothing=True,
            )
    return {prog: vals[0] for prog, vals in exp_map.items()}


def _seed_m3_issuer(
    conn: Any,
    *,
    name: str = "RWE AG",
    country: str = "DE",
    sector: str = "Utilities",
    lei: str = "529900GB7KCA94ACC940",
    isin: str = "DE0007037129",
    eur: float = 185_000_000.0,
    tier: str = "bilateral",
    esc_step: int = 2,
    programmes: tuple[str, ...] = ("climate",),
    gap_climate: str = "Gap",
    gap_nature: str = "No Data",
    coalition_role: str = "Lead Engager",
    portfolio_id: str = "fund_eu_core",
) -> dict[str, Any]:
    """Seed a comprehensive canonical issuer with holdings, risk metrics, engagement, objectives & expectations."""
    exp_ids = _seed_m3_expectations(conn)
    cid = seed_company(conn, name=name, country=country, sector=sector, lei=lei, isin=isin)
    doc_id = seed_document(conn, cid, title=f"{name} Integrated Annual Report 2025")
    seed_holding(
        conn,
        cid,
        portfolio_id=portfolio_id,
        security_id=f"sec_{isin}",
        isin=isin,
        asset_class="equity",
        market_value_eur=eur,
        as_of_date="2025-12-31",
    )
    seed_field_observation(conn, cid, "climate_carbon_intensity", canonical_value=410.0)
    seed_field_observation(conn, cid, "financed_emissions_factor", canonical_value=2.25)
    seed_field_observation(conn, cid, "walk_score", canonical_value=48.0)
    seed_field_observation(conn, cid, "talk_score", canonical_value=76.0)
    seed_field_observation(conn, cid, "composite_risk_score", canonical_value=82.0)

    mode = "Individual" if coalition_role == "N/A (Individual)" else "Collaborative"
    cname = None if mode == "Individual" else "Climate Action 100+"
    eid = seed_engagement(
        conn,
        cid,
        collaboration_mode=mode,
        coalition_name=cname,
        coalition_role=coalition_role,
        coverage_tier=tier,
        current_escalation_step=esc_step,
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

    if has_table(conn, "stw_programme_assessments"):
        _insert_dynamic(
            conn,
            "stw_programme_assessments",
            {
                "assessment_id": f"pa_clim_{cid.hex[:8]}",
                "company_uuid": cid,
                "expectation_id": exp_ids["climate"],
                "status": gap_climate,
                "source_kind": "EXTRACTION",
                "observed_value": "Coal phase-out capex split incomplete",
                "source_document_id": doc_id,
                "assessed_by": "analyst_1",
            },
            on_conflict_do_nothing=True,
        )
        _insert_dynamic(
            conn,
            "stw_programme_assessments",
            {
                "assessment_id": f"pa_nat_{cid.hex[:8]}",
                "company_uuid": cid,
                "expectation_id": exp_ids["nature"],
                "status": gap_nature,
                "source_kind": "MANUAL",
                "observed_value": "Pending filing extraction" if gap_nature == "No Data" else "TNFD gap identified",
                "assessed_by": "analyst_1",
            },
            on_conflict_do_nothing=True,
        )

    if has_table(conn, "stw_sector_material_risks"):
        _insert_dynamic(
            conn,
            "stw_sector_material_risks",
            {
                "sector_risk_id": f"sr_{sector.lower()[:6]}_clim",
                "sector_code": sector.lower(),
                "risk_pillar": "Transition",
                "risk_title": "Lignite & thermal generation stranding risk",
                "materiality_level": "Critical",
                "rationale": "EU ETS tightening and grid decarbonisation mandate.",
                "linked_barrier_sector": "Power & Utilities",
                "policy_version": "v2.4",
            },
            on_conflict_do_nothing=True,
        )

    if has_table(conn, "barrier_facts"):
        for code, region, fact_name, val, unit in (
            ("PWR-T1", "European Union", "re_lcoe", 42.0, "MWh"),
            ("PWR-R1", "United States", "price", 35.0, "tCO2"),
            ("PWR-D1", "China", "ppa_gw", 18.5, "GW"),
        ):
            seed_barrier_fact(
                conn,
                code=code,
                region=region,
                fact=fact_name,
                value=val,
                unit=unit,
                quote=f"Verified {code} regional feasibility data for {region}.",
            )

    return {
        "company_uuid": cid,
        "doc_id": doc_id,
        "engagement_id": eid,
        "objective_id": oid,
        "expectation_ids": exp_ids,
    }


def _list_from_payload(payload: Any, *keys: str) -> list[Any]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for k in keys:
            val = payload.get(k)
            if isinstance(val, list):
                return val
    raise AssertionError(f"Expected list under one of {keys}, got {type(payload)}: {payload!r:.200}")


# =============================================================================
# F22 — Backend Selection Lifecycle & Preset Expectations API (T1-F22-01..05)
# =============================================================================


def test_t1_f22_01_lifecycle_candidates_queue_min_eur_min_gap(api_client, db_engine):
    """T1-F22-01: GET /api/stewardship/lifecycle/candidates filters by queue=inclusion, min_eur, min_gap in EUR."""
    with db_engine.begin() as conn:
        _seed_m3_issuer(conn, name="RWE AG", eur=185_000_000.0, gap_nature="Gap", isin="DE0007037129")
        _seed_m3_issuer(
            conn,
            name="Small Aligned Co",
            eur=15_000_000.0,
            tier="monitor",
            programmes=(),
            gap_climate="Met",
            gap_nature="Met",
            lei="52990000000000000002",
            isin="DE0009999002",
        )

    analyst = api_client("analyst")
    resp = analyst.get(
        "/api/stewardship/lifecycle/candidates",
        params={"queue": "inclusion", "min_eur": 100, "min_gap": 50},
    )
    assert resp.status_code == 200, f"candidates failed: {resp.status_code} {resp.text}"
    body = resp.json()
    assert_no_non_eur_currency(body)
    items = _list_from_payload(body, "candidates", "items", "issuers")
    assert len(items) >= 1
    for item in items:
        exp_eur = float(item.get("exposure_eur", item.get("aggregated_eur", 0)))
        assert exp_eur >= 100_000_000.0 or exp_eur >= 100.0


def test_t1_f22_02_lifecycle_dossier_returns_6_step_payload(api_client, db_engine):
    """T1-F22-02: GET /api/stewardship/lifecycle/{uuid}/dossier returns full 6-step dossier."""
    with db_engine.begin() as conn:
        seeded = _seed_m3_issuer(conn)

    analyst = api_client("analyst")
    resp = analyst.get(f"/api/stewardship/lifecycle/{seeded['company_uuid']}/dossier")
    assert resp.status_code == 200, f"dossier failed: {resp.status_code} {resp.text}"
    body = resp.json()
    assert_no_non_eur_currency(body)
    assert "gorules_recommendation" in body or "policy_proposal" in body
    assert "policy_version" in body
    assert "programmes" in body or "programme_expectations" in body or "expectations" in body
    assert "barriers" in body or "sector_barriers" in body or "barrier_facts" in body
    assert "overlay_conflict_flags" in body or "overlay_conflicts" in body
    assert "lifecycle_history" in body or "history" in body


def test_t1_f22_03_multi_source_expectations_shared_across_selection_and_warroom(api_client, db_engine):
    """T1-F22-03: EXTRACTION, PROVIDER, and MANUAL assessments share one store across Selection & War-Room."""
    with db_engine.begin() as conn:
        seeded = _seed_m3_issuer(conn)
    cuuid = str(seeded["company_uuid"])
    exp_nat = seeded["expectation_ids"]["nature"]

    analyst = api_client("analyst")
    for source_kind, status, obs in (
        ("extraction", "Gap", "Extracted from FY25 Sustainability Report"),
        ("provider", "Partial", "ESG provider TNFD score 42/100"),
        ("manual", "Gap", "Analyst verified missing biodiversity capex breakdown"),
    ):
        resp = analyst.post(
            f"/api/stewardship/issuers/{cuuid}/programmes/nature/assessments",
            json={
                "expectation_id": exp_nat,
                "status": status,
                "source_kind": source_kind,
                "observed_value": obs,
            },
        )
        assert resp.status_code in (200, 201), f"Assessment {source_kind} failed: {resp.status_code} {resp.text}"

    with db_engine.connect() as conn:
        kinds = set(
            conn.execute(
                text(
                    "SELECT source_kind FROM stw_programme_assessments "
                    "WHERE company_uuid = :cid AND expectation_id = :eid"
                ),
                {"cid": seeded["company_uuid"], "eid": exp_nat},
            ).scalars().all()
        )
    assert {"EXTRACTION", "PROVIDER", "MANUAL"}.issubset(kinds), f"Expected uppercase canonical source_kinds, got {kinds}"

    r_dossier = analyst.get(f"/api/stewardship/lifecycle/{cuuid}/dossier")
    r_drawer = analyst.get(f"/api/stewardship/issuers/{cuuid}/programmes/nature/expectations")
    assert r_dossier.status_code == 200 and r_drawer.status_code == 200
    assert "Analyst verified missing biodiversity capex breakdown" in json.dumps(r_drawer.json())
    assert "Analyst verified missing biodiversity capex breakdown" in json.dumps(r_dossier.json())


def test_t1_f22_04_analyst_ratifies_letter_continue_directly(api_client, db_engine):
    """T1-F22-04: Analyst directly ratifies Letter-tier CONTINUE review and appends immutable lifecycle event."""
    with db_engine.begin() as conn:
        seeded = _seed_m3_issuer(conn, name="Siemens Energy AG", tier="letter", isin="DE000ENER6Y0", eur=55_000_000.0)
    cuuid = str(seeded["company_uuid"])

    analyst = api_client("analyst")
    resp = analyst.post(
        f"/api/stewardship/lifecycle/{cuuid}/ratify",
        json={
            "review_type": "periodic_continuation",
            "proposed_tier": "letter",
            "interaction_class": "Engagement",
            "coalition_role": "N/A (Individual)",
            "rationale_memo": "Continue Letter climate monitoring after Q2 progress update.",
            "actions": [{"programme_id": "climate", "action": "CONTINUE"}],
        },
    )
    assert resp.status_code in (200, 201), f"Letter CONTINUE ratify failed: {resp.status_code} {resp.text}"
    body = resp.json()
    assert body.get("review_status") == "Ratified"

    with db_engine.connect() as conn:
        events = conn.execute(
            text(
                "SELECT action, actor_id FROM stw_programme_lifecycle_events "
                "WHERE company_uuid = :cid ORDER BY effective_at DESC"
            ),
            {"cid": seeded["company_uuid"]},
        ).mappings().all()
    assert any(e["action"] == "CONTINUE" and e["actor_id"] == "analyst_1" for e in events)


def test_t1_f22_05_approver_four_eyes_batch_ratify_bilateral_include_and_terminate(api_client, db_engine):
    """T1-F22-05: Analyst stages Bilateral INCLUDE + TERMINATE(objectives_met); Approver batch-ratifies with archival."""
    with db_engine.begin() as conn:
        issuer_a = _seed_m3_issuer(conn, name="Heidelberg Materials AG", tier="letter", eur=110_000_000.0, isin="DE0006047004")
        issuer_b = _seed_m3_issuer(
            conn,
            name="Orsted A/S",
            tier="bilateral",
            eur=125_000_000.0,
            programmes=("climate", "nature"),
            lei="W9NG6WMZIYEU8VEDOG48",
            isin="DK0060094928",
        )

    analyst = api_client("analyst")
    r_stage_a = analyst.put(
        f"/api/stewardship/lifecycle/{issuer_a['company_uuid']}/stage",
        json={
            "review_type": "initial_inclusion",
            "proposed_tier": "bilateral",
            "interaction_class": "Engagement",
            "coalition_role": "Lead Engager",
            "rationale_memo": "Promote Heidelberg Materials to Bilateral on Nature & Climate.",
            "actions": [{"programme_id": "nature", "action": "INCLUDE"}],
        },
    )
    r_stage_b = analyst.put(
        f"/api/stewardship/lifecycle/{issuer_b['company_uuid']}/stage",
        json={
            "review_type": "termination_review",
            "proposed_tier": "bilateral",
            "interaction_class": "Engagement",
            "coalition_role": "Lead Engager",
            "rationale_memo": "Orsted achieved all Nature milestones; graduate cleanly.",
            "actions": [
                {"programme_id": "nature", "action": "TERMINATE", "exit_reason_code": "objectives_met"},
            ],
        },
    )
    assert r_stage_a.status_code in (200, 201), f"Stage A failed: {r_stage_a.status_code} {r_stage_a.text}"
    assert r_stage_b.status_code in (200, 201), f"Stage B failed: {r_stage_b.status_code} {r_stage_b.text}"

    approver = api_client("approver_1")
    r_batch = approver.post(
        "/api/stewardship/lifecycle/batch-ratify",
        json={"company_uuids": [str(issuer_a["company_uuid"]), str(issuer_b["company_uuid"])]},
    )
    assert r_batch.status_code == 200, f"batch-ratify failed: {r_batch.status_code} {r_batch.text}"

    with db_engine.connect() as conn:
        term_events = conn.execute(
            text(
                "SELECT action, exit_reason_code, validator_id FROM stw_programme_lifecycle_events "
                "WHERE company_uuid = :cid AND action = 'TERMINATE'"
            ),
            {"cid": issuer_b["company_uuid"]},
        ).mappings().all()
        eng_still_exists = conn.execute(
            text("SELECT COUNT(*) FROM stw_engagements WHERE company_uuid = :cid"),
            {"cid": issuer_b["company_uuid"]},
        ).scalar_one()
    assert len(term_events) >= 1
    assert term_events[0]["exit_reason_code"] == "objectives_met"
    assert term_events[0]["validator_id"] == "approver_1"
    assert eng_still_exists >= 1, "R7 zero survivorship bias: terminated engagement must be archived, never hard-deleted"


# =============================================================================
# F23 — Backend Lifecycle Contracts for Selection Workbench (T1-F23-01..05)
# =============================================================================


def test_t1_f23_01_lifecycle_candidates_all_6_queues(api_client, db_engine):
    """T1-F23-01: GET /api/stewardship/lifecycle/candidates supports all 6 canonical queues."""
    with db_engine.begin() as conn:
        _seed_m3_issuer(conn)

    analyst = api_client("analyst")
    for queue in ("all", "inclusion", "continuation", "termination", "drifted", "staged"):
        resp = analyst.get("/api/stewardship/lifecycle/candidates", params={"queue": queue})
        assert resp.status_code == 200, f"queue={queue} failed: {resp.status_code} {resp.text}"
        assert_no_non_eur_currency(resp.json())


def test_t1_f23_02_lifecycle_capacity_and_emissions_delta_preview(api_client, db_engine):
    """T1-F23-02: GET /api/stewardship/lifecycle/capacity computes live Bilateral slots & emissions-covered delta."""
    with db_engine.begin() as conn:
        issuer = _seed_m3_issuer(conn, name="Heidelberg Materials AG", tier="letter", eur=110_000_000.0, isin="DE0006047004")

    analyst = api_client("analyst")
    r_before = analyst.get("/api/stewardship/lifecycle/capacity")
    assert r_before.status_code == 200, f"capacity before failed: {r_before.status_code} {r_before.text}"
    before = r_before.json()

    r_stage = analyst.put(
        f"/api/stewardship/lifecycle/{issuer['company_uuid']}/stage",
        json={
            "review_type": "initial_inclusion",
            "proposed_tier": "bilateral",
            "interaction_class": "Engagement",
            "coalition_role": "Lead Engager",
            "rationale_memo": "Promote to Bilateral for capacity delta verification.",
            "actions": [{"programme_id": "climate", "action": "INCLUDE"}],
        },
    )
    assert r_stage.status_code in (200, 201)

    r_after = analyst.get("/api/stewardship/lifecycle/capacity")
    assert r_after.status_code == 200
    after = r_after.json()
    assert_no_non_eur_currency(after)
    proj_before = int(before.get("proj_bilateral", before.get("projected_bilateral", before.get("base_bilateral", 0))))
    proj_after = int(after.get("proj_bilateral", after.get("projected_bilateral", 0)))
    assert proj_after == proj_before + 1


def test_t1_f23_03_lifecycle_gorules_recommendation_diff_is_drifted(api_client, db_engine):
    """T1-F23-03: Lifecycle candidate payload exposes GoRules recommendation diff (`is_drifted`)."""
    with db_engine.begin() as conn:
        seeded = _seed_m3_issuer(conn, name="Drifted Issuer AG", tier="monitor", eur=195_000_000.0, isin="DE0008888001")

    analyst = api_client("analyst")
    resp = analyst.get("/api/stewardship/lifecycle/candidates", params={"queue": "all"})
    assert resp.status_code == 200
    items = _list_from_payload(resp.json(), "candidates", "items", "issuers")
    match = next(
        (i for i in items if str(i.get("company_uuid", i.get("company_id", ""))) == str(seeded["company_uuid"])),
        None,
    )
    assert match is not None
    assert "is_drifted" in match
    assert isinstance(match["is_drifted"], bool)


def test_t1_f23_04_lifecycle_four_eyes_requirement_flag_classification(api_client, db_engine):
    """T1-F23-04: Four-Eyes requirement flag is True for Bilateral INCLUDE/TERMINATE and False for Letter CONTINUE."""
    with db_engine.begin() as conn:
        seeded = _seed_m3_issuer(conn, tier="letter", eur=60_000_000.0)
    cuuid = str(seeded["company_uuid"])

    analyst = api_client("analyst")
    r_letter = analyst.put(
        f"/api/stewardship/lifecycle/{cuuid}/stage",
        json={
            "review_type": "periodic_continuation",
            "proposed_tier": "letter",
            "interaction_class": "Engagement",
            "coalition_role": "N/A (Individual)",
            "rationale_memo": "Routine Letter continuation.",
            "actions": [{"programme_id": "climate", "action": "CONTINUE"}],
        },
    )
    assert r_letter.status_code in (200, 201)
    assert r_letter.json().get("four_eyes_required") is False

    r_bilat = analyst.put(
        f"/api/stewardship/lifecycle/{cuuid}/stage",
        json={
            "review_type": "initial_inclusion",
            "proposed_tier": "bilateral",
            "interaction_class": "Engagement",
            "coalition_role": "Lead Engager",
            "rationale_memo": "Promote to Bilateral on Nature.",
            "actions": [{"programme_id": "nature", "action": "INCLUDE"}],
        },
    )
    assert r_bilat.status_code in (200, 201)
    assert r_bilat.json().get("four_eyes_required") is True


def test_t1_f23_05_smart_objective_promotion_and_immutable_lifecycle_history(api_client, db_engine):
    """T1-F23-05: Ratifying INCLUDE promotes checked expectations into stw_objectives & appends lifecycle history."""
    with db_engine.begin() as conn:
        seeded = _seed_m3_issuer(conn, name="Promote Smart AG", tier="bilateral", programmes=("climate",), isin="DE0008888005")
    cuuid = str(seeded["company_uuid"])
    exp_nat = seeded["expectation_ids"]["nature"]

    analyst = api_client("analyst")
    r_stage = analyst.put(
        f"/api/stewardship/lifecycle/{cuuid}/stage",
        json={
            "review_type": "initial_inclusion",
            "proposed_tier": "bilateral",
            "interaction_class": "Engagement",
            "coalition_role": "Lead Engager",
            "rationale_memo": "Include Nature and promote TNFD objective.",
            "actions": [
                {
                    "programme_id": "nature",
                    "action": "INCLUDE",
                    "promoted_expectation_ids": [exp_nat],
                }
            ],
        },
    )
    assert r_stage.status_code in (200, 201)

    approver = api_client("approver_1")
    r_rat = approver.post("/api/stewardship/lifecycle/batch-ratify", json={"company_uuids": [cuuid]})
    assert r_rat.status_code == 200

    with db_engine.connect() as conn:
        objs = conn.execute(
            text("SELECT programme_id, library_code FROM stw_objectives WHERE engagement_id = :eid"),
            {"eid": seeded["engagement_id"]},
        ).mappings().all()
        hist = conn.execute(
            text("SELECT action, promoted_expectation_ids FROM stw_programme_lifecycle_events WHERE company_uuid = :cid"),
            {"cid": seeded["company_uuid"]},
        ).mappings().all()
    assert any(o["programme_id"] == "nature" for o in objs)
    assert any(h["action"] == "INCLUDE" and exp_nat in (h["promoted_expectation_ids"] or []) for h in hist)


# =============================================================================
# F24 — Backend 360° Issuer War-Room, Barriers & Drawers (T1-F24-01..05)
# =============================================================================


def test_t1_f24_01_warroom_360_payload_canonical_uuid(api_client, db_engine):
    """T1-F24-01: GET /api/stewardship/issuers/{uuid}/warroom returns full 360° canonical UUID payload."""
    with db_engine.begin() as conn:
        seeded = _seed_m3_issuer(conn)

    viewer = api_client("viewer")
    resp = viewer.get(f"/api/stewardship/issuers/{seeded['company_uuid']}/warroom")
    assert resp.status_code == 200, f"warroom failed: {resp.status_code} {resp.text}"
    body = resp.json()
    assert_no_non_eur_currency(body)
    assert str(body.get("company_uuid", body.get("company_id"))) == str(seeded["company_uuid"])
    assert body.get("voice_eligible") is True
    assert body.get("coalition_role") == "Lead Engager"
    assert int(body.get("max_allowed_influence", 0)) == 5
    assert 1 <= int(body.get("current_escalation_step", 0)) <= 6
    progs = body.get("programmes") or body.get("programme_chips")
    assert isinstance(progs, (list, dict)) and len(progs) >= len(BUILTIN_PROGRAMMES)


def test_t1_f24_02_sector_barriers_eu_us_china_preserves_r8_polarity(api_client, db_engine):
    """T1-F24-02: GET .../sector-barriers?region=EU|US|China preserves R8 H=High / L=Low feasibility polarity."""
    with db_engine.begin() as conn:
        seeded = _seed_m3_issuer(conn)

    viewer = api_client("viewer")
    expected_ratings = {"EU": "L", "US": "M", "China": "H"}
    for region, expected_rating in expected_ratings.items():
        resp = viewer.get(
            f"/api/stewardship/issuers/{seeded['company_uuid']}/sector-barriers",
            params={"region": region},
        )
        assert resp.status_code == 200, f"sector-barriers region={region} failed: {resp.status_code} {resp.text}"
        body = resp.json()
        serialized = json.dumps(body)
        assert expected_rating in serialized
        assert "High Barrier (H)" not in serialized and "Low Barrier (L)" not in serialized


def test_t1_f24_03_candidate_programme_discover_extract_and_enroll(api_client, db_engine):
    """T1-F24-03: Candidate programme discover-filings -> extract -> enroll adds stw_case_programmes & objectives."""
    with db_engine.begin() as conn:
        seeded = _seed_m3_issuer(conn, programmes=("climate",), gap_nature="No Data")
    cuuid = str(seeded["company_uuid"])

    analyst = api_client("analyst")
    r_disc = analyst.post(f"/api/stewardship/issuers/{cuuid}/programmes/nature/discover-filings")
    assert r_disc.status_code in (200, 201), f"discover-filings failed: {r_disc.status_code} {r_disc.text}"

    r_ext = analyst.post(f"/api/stewardship/issuers/{cuuid}/programmes/nature/extract")
    assert r_ext.status_code in (200, 201), f"extract failed: {r_ext.status_code} {r_ext.text}"

    approver = api_client("approver_1")
    r_enr = approver.post(f"/api/stewardship/issuers/{cuuid}/programmes/nature")
    assert r_enr.status_code in (200, 201), f"enroll failed: {r_enr.status_code} {r_enr.text}"

    with db_engine.connect() as conn:
        case_fk = resolve_col(conn, "stw_case_programmes", "case_id", "engagement_id")
        enrolled = conn.execute(
            text(f"SELECT programme_id FROM stw_case_programmes WHERE {case_fk} = :eid"),
            {"eid": seeded["engagement_id"]},
        ).scalars().all()
    assert "nature" in enrolled


def test_t1_f24_04_issuer_history_all_4_tabs(api_client, db_engine):
    """T1-F24-04: GET /api/stewardship/issuers/{uuid}/history supports all, dialogue, vote, and escalation tabs."""
    with db_engine.begin() as conn:
        seeded = _seed_m3_issuer(conn)
        seed_activity(conn, seeded["engagement_id"], objective_id=seeded["objective_id"], channel="1-on-1 Meeting")
        item_id = seed_vote_chain(
            conn,
            seeded["company_uuid"],
            meeting_id="mtg_m3_01",
            item_id="itm_m3_01",
            decision_id="dec_m3_01",
            sec_npx_accession="0001438934-25-002318",
        )
        if has_table(conn, "stw_objective_vote_links"):
            item_col = resolve_col(conn, "stw_objective_vote_links", "vote_item_id", "resolution_id")
            _insert_dynamic(
                conn,
                "stw_objective_vote_links",
                {"objective_id": seeded["objective_id"], item_col: item_id, "link_type": "escalation_lever"},
                on_conflict_do_nothing=True,
            )
        if has_table(conn, "stw_escalation_changes"):
            case_fk = resolve_col(conn, "stw_escalation_changes", "case_id", "engagement_id")
            _insert_dynamic(
                conn,
                "stw_escalation_changes",
                {
                    "escalation_id": "esc_m3_01",
                    case_fk: seeded["engagement_id"],
                    "seq": 1,
                    "from_step": 1,
                    "to_step": 2,
                    "escalation_label": "Senior Management Warning",
                    "decided_by": "approver_1",
                    "rationale_note": "Lignite capex target missed.",
                },
                on_conflict_do_nothing=True,
            )

    viewer = api_client("viewer")
    for kind in ("all", "dialogue", "vote", "escalation"):
        resp = viewer.get(f"/api/stewardship/issuers/{seeded['company_uuid']}/history", params={"kind": kind})
        assert resp.status_code == 200, f"history kind={kind} failed: {resp.status_code} {resp.text}"
        records = _list_from_payload(resp.json(), "records", "items", "events", "history")
        assert len(records) >= 1, f"Expected >= 1 record in history tab {kind!r}"


def test_t1_f24_05_openapi_exposes_warroom_and_drawer_routes(api_client):
    """T1-F24-05: OpenAPI schema exposes War-Room, sector-barriers, programme drawer, and history routes."""
    viewer = api_client("viewer")
    resp = viewer.get("/openapi.json")
    assert resp.status_code == 200
    paths = resp.json().get("paths", {})
    required = (
        ("get", "/api/stewardship/issuers/{company_uuid}/warroom"),
        ("get", "/api/stewardship/issuers/{company_uuid}/sector-barriers"),
        ("get", "/api/stewardship/issuers/{company_uuid}/history"),
        ("get", "/api/stewardship/issuers/{company_uuid}/programmes/{programme_id}/expectations"),
        ("post", "/api/stewardship/issuers/{company_uuid}/programmes/{programme_id}"),
    )
    for method, path in required:
        assert path in paths, f"OpenAPI missing War-Room path {path!r}"
        assert method in paths[path], f"OpenAPI path {path!r} missing method {method.upper()}"


# =============================================================================
# F25 — War-Room 5-Tab Action Workbench & Composers (T1-F25-01..05)
# =============================================================================


def test_t1_f25_01_watchdog_tab_and_verified_commitments(api_client, db_engine):
    """T1-F25-01: 3-Part Watchdog returns verified stw_commitments with doc/XBRL provenance."""
    with db_engine.begin() as conn:
        seeded = _seed_m3_issuer(conn)
        seed_commitment(
            conn,
            seeded["engagement_id"],
            commitment_id="cmt_wd_01",
            objective_id=seeded["objective_id"],
            text_value="Publish lignite phase-out CapEx split in FY25 ESEF filing",
            status="Broken",
            watchdog_verdict="Missing lignite CapEx breakdown in FY25 ESEF Note 12",
            verified_doc_id=seeded["doc_id"],
            verified_xbrl_tag="ifrs-full:CapitalExpenditureCoalGeneration",
            verified_by="analyst_1",
        )

    viewer = api_client("viewer")
    resp = viewer.get(f"/api/stewardship/issuers/{seeded['company_uuid']}/warroom")
    assert resp.status_code == 200
    body = resp.json()
    assert "watchdog" in body or "commitments" in body
    serialized = json.dumps(body)
    assert "ifrs-full:CapitalExpenditureCoalGeneration" in serialized or "cmt_wd_01" in serialized


def test_t1_f25_02_voice_triad_and_approver_l4_validation(api_client, db_engine):
    """T1-F25-02: Analyst submits L4 VOICE Triad + confounders; distinct Approver validates Approved."""
    with db_engine.begin() as conn:
        seeded = _seed_m3_issuer(conn, coalition_role="Lead Engager")

    analyst = api_client("analyst_1")
    r_create = analyst.post(
        "/api/stewardship/voice/assessments",
        json={
            "case_id": seeded["engagement_id"],
            "objective_id": seeded["objective_id"],
            "assessment_date": "2025-04-10",
            "investor_described_outputs": "Presented coal phase-out CapEx bridge to CFO and Audit Chair.",
            "company_acknowledgment": "CFO confirmed investor input shaped FY26 CapEx disclosure format.",
            "verifiable_outcomes": "FY25 Annual Report p.48 publishes audited transition CapEx table.",
            "external_confounders": "EU ETS carbon price increase and German coal exit legislation.",
            "supporting_artifact_ref": "FY25 Annual Report p.48",
            "grounded_document_id": seeded["doc_id"],
            "influence_level": 4,
            "influence_rationale": "Verified L4 investor influence backed by Board acknowledgement.",
        },
    )
    assert r_create.status_code in (200, 201), f"VOICE create failed: {r_create.status_code} {r_create.text}"
    created = r_create.json()
    assessment_id = created["assessment_id"]
    assert created["validation_status"] == "Pending Review"

    approver = api_client("approver_1")
    r_val = approver.post(
        f"/api/stewardship/voice/{assessment_id}/validate",
        json={"decision": "Approved", "validator_comment": "Triad and confounders verified."},
    )
    assert r_val.status_code == 200, f"VOICE validate failed: {r_val.status_code} {r_val.text}"
    validated = r_val.json()
    assert validated["validation_status"] == "Approved"
    assert validated["validator_name"] == "approver_1"

    with db_engine.connect() as conn:
        ev_count = conn.execute(
            text("SELECT COUNT(*) FROM stw_validation_events WHERE assessment_id = :aid AND to_status = 'Approved'"),
            {"aid": assessment_id},
        ).scalar_one()
    assert ev_count >= 1


def test_t1_f25_03_agm_conflict_shield_ballot_override(api_client, db_engine):
    """T1-F25-03: Approver overrides AGM Conflict Shield ballot FOR -> AGAINST with Four-Eyes rationale."""
    with db_engine.begin() as conn:
        seeded = _seed_m3_issuer(conn, esc_step=3)
        item_id = seed_vote_chain(
            conn,
            seeded["company_uuid"],
            meeting_id="mtg_cs_01",
            item_id="itm_cs_01",
            decision_id="dec_cs_01",
            vote="FOR",
            against_management=False,
        )

    approver = api_client("approver_1")
    resp = approver.post(
        f"/api/stewardship/issuers/{seeded['company_uuid']}/ballots/{item_id}/override",
        json={
            "vote": "AGAINST",
            "vote_rationale": "Escalation Step 3 active; climate CapEx commitment broken.",
        },
    )
    assert resp.status_code == 200, f"ballot override failed: {resp.status_code} {resp.text}"
    body = resp.json()
    assert body.get("vote") == "AGAINST"
    assert body.get("override_flag") is True
    assert body.get("decided_by") == "approver_1"


def test_t1_f25_04_analyst_briefing_e6_outreach_email_and_sparring(api_client, db_engine):
    """T1-F25-04: Briefing export, E6 advocacy_pressure email Four-Eyes ratify, and Red-Team Sparring."""
    with db_engine.begin() as conn:
        seeded = _seed_m3_issuer(conn)
    cuuid = str(seeded["company_uuid"])

    analyst = api_client("analyst_1")
    r_brief = analyst.post(f"/api/stewardship/issuers/{cuuid}/briefing/export", json={"format": "pdf"})
    assert r_brief.status_code == 200, f"briefing export failed: {r_brief.status_code} {r_brief.text}"
    assert r_brief.content.startswith(b"%PDF") or len(r_brief.content) > 64

    r_draft = analyst.post(
        f"/api/stewardship/issuers/{cuuid}/outreach-email/ratify",
        json={
            "e6_interaction_type": "advocacy_pressure",
            "workflow_status": "draft",
            "subject": "Board Climate CapEx Follow-Up",
            "body": "Requesting disclosure of FY26 lignite transition CapEx allocation.",
        },
    )
    assert r_draft.status_code in (200, 201), f"E6 draft failed: {r_draft.status_code} {r_draft.text}"
    activity_id = r_draft.json().get("activity_id")

    approver = api_client("approver_1")
    r_approve = approver.post(
        f"/api/stewardship/issuers/{cuuid}/outreach-email/ratify",
        json={
            "activity_id": activity_id,
            "e6_interaction_type": "advocacy_pressure",
            "workflow_status": "approved",
            "subject": "Board Climate CapEx Follow-Up",
            "body": "Requesting disclosure of FY26 lignite transition CapEx allocation.",
        },
    )
    assert r_approve.status_code == 200, f"E6 approver ratify failed: {r_approve.status_code} {r_approve.text}"
    assert r_approve.json().get("approved_by") == "approver_1"

    r_spar = analyst.post(
        f"/api/stewardship/issuers/{cuuid}/sparring",
        json={"prompt": "Challenge our request for binding 2030 lignite CapEx targets."},
    )
    assert r_spar.status_code == 200, f"sparring failed: {r_spar.status_code} {r_spar.text}"
    spar = r_spar.json()
    assert spar.get("pushback") or spar.get("response") or spar.get("reply")
    assert spar.get("coach_tip") is not None


def test_t1_f25_05_zero_form_capture_extract_and_commit_engagement(api_client, db_engine):
    """T1-F25-05: Zero-Form Capture extract -> commit (Engagement) creates activity & Watchdog commitment."""
    with db_engine.begin() as conn:
        seeded = _seed_m3_issuer(conn)

    analyst = api_client("analyst_1")
    r_ext = analyst.post(
        "/api/stewardship/capture/extract",
        json={
            "company_uuid": str(seeded["company_uuid"]),
            "source_type": "voice_memo",
            "raw_text": (
                "Just got off a 1-on-1 call with the CFO of RWE AG. He was constructive and "
                "committed to publish the 2030 lignite CapEx split before Q3 earnings."
            ),
        },
    )
    assert r_ext.status_code == 200, f"capture extract failed: {r_ext.status_code} {r_ext.text}"
    draft = r_ext.json()
    assert draft.get("interaction_class") in ("Engagement", "Dialogue")

    r_com = analyst.post(
        "/api/stewardship/capture/commit",
        json={
            "company_uuid": str(seeded["company_uuid"]),
            "case_id": seeded["engagement_id"],
            "objective_id": seeded["objective_id"],
            "interaction_class": "Engagement",
            "e6_interaction_type": "informational",
            "channel": "PM Voice Capture",
            "company_counterparty_level": "C-Suite / Executive",
            "company_receptiveness": "High - Constructive",
            "summary": "CFO committed to publish 2030 lignite CapEx split before Q3 earnings.",
            "commitment_text": "Publish 2030 lignite CapEx split before Q3 earnings.",
        },
    )
    assert r_com.status_code in (200, 201), f"capture commit failed: {r_com.status_code} {r_com.text}"

    with db_engine.connect() as conn:
        case_fk = resolve_col(conn, "stw_commitments", "engagement_id", "case_id")
        cmt_count = conn.execute(
            text(f"SELECT COUNT(*) FROM stw_commitments WHERE {case_fk} = :eid"),
            {"eid": seeded["engagement_id"]},
        ).scalar_one()
    assert cmt_count >= 1, "Zero-Form Capture for Engagement must auto-create a Watchdog stw_commitments row"


# =============================================================================
# F26 — Triage Inbox, Evidence Drawer, Summary & Audit Log (T1-F26-01..05)
# =============================================================================


def _seed_triage_fixtures(conn: Any) -> dict[str, Any]:
    """Seed fixtures producing all 6 Triage Inbox checkpoint categories."""
    seeded = _seed_m3_issuer(conn, name="RWE AG", esc_step=2)
    cid = seeded["company_uuid"]
    eid = seeded["engagement_id"]
    oid = seeded["objective_id"]
    doc_id = seeded["doc_id"]

    # 1. Broken Commitment
    seed_commitment(
        conn,
        eid,
        commitment_id="cmt_tr_01",
        objective_id=oid,
        text_value="Publish lignite CapEx breakdown",
        status="Broken",
        watchdog_verdict="Missed FY25 ESEF filing deadline",
        verified_doc_id=doc_id,
    )
    # 2. Proxy Conflict Shield
    item_id = seed_vote_chain(
        conn,
        cid,
        meeting_id="mtg_tr_01",
        item_id="itm_tr_01",
        decision_id="dec_tr_01",
        vote="FOR",
        against_management=False,
    )
    # 3. VOICE L3+ Validation
    ev_id = seed_evidence_assessment(
        conn,
        eid,
        oid,
        assessed_by="analyst_1",
        influence_level=4,
        external_confounders="EU ETS reform and power market tailwinds.",
        validation_status="Pending Review",
        grounded_document_id=doc_id,
    )
    # 4. E6 Outreach Approval
    e6_id = seed_activity(
        conn,
        eid,
        objective_id=oid,
        e6_interaction_type="advocacy_pressure",
        workflow_status="draft",
        approved_by=None,
        logged_by="analyst_1",
    )
    # 5. SLA Stall Trigger
    if has_table(conn, "stw_triggers"):
        _insert_dynamic(
            conn,
            "stw_triggers",
            {
                "trigger_id": "trig_sla_01",
                "company_uuid": cid,
                "kind": "sla_stall",
                "severity": "high",
                "status": "open",
                "detail": json.dumps({"days_stalled": 68}),
            },
            on_conflict_do_nothing=True,
        )
    # 6. PM Voice Capture
    seed_activity(
        conn,
        eid,
        objective_id=oid,
        channel="PM Voice Capture",
        e6_interaction_type="informational",
        workflow_status="draft",
        logged_by="analyst_1",
    )
    # Nordic Sovereign Client Exception
    if has_table(conn, "stw_client_exceptions"):
        _insert_dynamic(
            conn,
            "stw_client_exceptions",
            {
                "exception_id": "exc_nordic_01",
                "client_id": "nordic",
                "domain": "voting",
                "subject_id": item_id,
                "company_uuid": cid,
                "kind": "vote_inconsistent",
                "status": "open",
                "detail": json.dumps({"note": "Nordic Sovereign requires 5d pre-AGM pre-declaration"}),
            },
            on_conflict_do_nothing=True,
        )
    return {**seeded, "vote_item_id": item_id, "evidence_assessment_id": ev_id, "e6_activity_id": e6_id}


def test_t1_f26_01_triage_pending_returns_all_6_checkpoint_categories(api_client, db_engine):
    """T1-F26-01: GET /api/stewardship/triage?status=pending returns all 6 checkpoint categories."""
    with db_engine.begin() as conn:
        _seed_triage_fixtures(conn)

    approver = api_client("approver_1")
    resp = approver.get("/api/stewardship/triage", params={"status": "pending"})
    assert resp.status_code == 200, f"triage pending failed: {resp.status_code} {resp.text}"
    items = _list_from_payload(resp.json(), "items", "triage", "checkpoints")
    assert len(items) >= 6
    categories = {str(i.get("category", i.get("kind", i.get("type", "")))).lower() for i in items}
    for expected_token in ("broken", "proxy", "voice", "outreach", "sla", "capture"):
        assert any(expected_token in cat for cat in categories), (
            f"Missing Triage checkpoint category matching {expected_token!r}; found {categories}"
        )


def test_t1_f26_02_triage_ratify_step_escalation_and_voice_l3(api_client, db_engine):
    """T1-F26-02: POST /api/stewardship/triage/{id}/ratify advances Step 2->3 and validates VOICE L3+."""
    with db_engine.begin() as conn:
        fixtures = _seed_triage_fixtures(conn)

    approver = api_client("approver_1")
    r_list = approver.get("/api/stewardship/triage", params={"status": "pending"})
    assert r_list.status_code == 200
    items = _list_from_payload(r_list.json(), "items", "triage", "checkpoints")

    broken = next(i for i in items if "broken" in str(i.get("category", i.get("kind", ""))).lower())
    voice = next(i for i in items if "voice" in str(i.get("category", i.get("kind", ""))).lower())

    r_esc = approver.post(
        f"/api/stewardship/triage/{broken['id']}/ratify",
        json={"mode": "primary", "rationale": "Advance escalation to Step 3 on broken CapEx commitment."},
    )
    assert r_esc.status_code == 200, f"Triage escalation ratify failed: {r_esc.status_code} {r_esc.text}"

    r_v = approver.post(
        f"/api/stewardship/triage/{voice['id']}/ratify",
        json={"mode": "primary", "rationale": "Four-eyes approval of L4 VOICE triad."},
    )
    assert r_v.status_code == 200, f"Triage VOICE ratify failed: {r_v.status_code} {r_v.text}"

    with db_engine.connect() as conn:
        step = conn.execute(
            text("SELECT current_escalation_step FROM stw_engagements WHERE engagement_id = :eid"),
            {"eid": fixtures["engagement_id"]},
        ).scalar_one()
        v_stat = conn.execute(
            text("SELECT validation_status, validator_name FROM stw_evidence_assessments WHERE assessment_id = :aid"),
            {"aid": fixtures["evidence_assessment_id"]},
        ).mappings().one()
    assert int(step) >= 3
    assert v_stat["validation_status"] == "Approved"
    assert v_stat["validator_name"] == "approver_1"


def test_t1_f26_03_triage_proxy_only_and_mandate_overlay_filter(api_client, db_engine):
    """T1-F26-03: GET /api/stewardship/triage?proxy_only=true&mandate_id=nordic narrows to proxy items + overlay."""
    with db_engine.begin() as conn:
        _seed_triage_fixtures(conn)

    approver = api_client("approver_1")
    resp = approver.get("/api/stewardship/triage", params={"proxy_only": "true", "mandate_id": "nordic"})
    assert resp.status_code == 200, f"triage proxy_only failed: {resp.status_code} {resp.text}"
    items = _list_from_payload(resp.json(), "items", "triage", "checkpoints")
    assert len(items) >= 1
    for item in items:
        assert item.get("proxy_relevant") is True
    assert any(item.get("client_exception") or item.get("overlay_callout") for item in items)


def test_t1_f26_04_evidence_drawer_grounding_and_xbrl_metadata(api_client, db_engine):
    """T1-F26-04: GET /api/evidence/{id} returns doc_id, page, verbatim quote, grounding_status & XBRL metadata."""
    with db_engine.begin() as conn:
        seeded = _seed_m3_issuer(conn)

    viewer = api_client("viewer")
    resp = viewer.get(f"/api/evidence/{seeded['doc_id']}")
    assert resp.status_code == 200, f"GET /api/evidence failed: {resp.status_code} {resp.text}"
    body = resp.json()
    assert body.get("doc_id") == seeded["doc_id"]
    assert "page" in body
    assert "quote" in body or "verbatim_quote" in body or "text" in body
    assert "grounding_status" in body


def test_t1_f26_05_studio_summary_and_append_only_audit_log(api_client, db_engine):
    """T1-F26-05: GET /api/stewardship/studio/summary and GET /api/stewardship/audit-log return valid payloads."""
    with db_engine.begin() as conn:
        _seed_triage_fixtures(conn)

    viewer = api_client("viewer")
    r_sum = viewer.get("/api/stewardship/studio/summary")
    assert r_sum.status_code == 200, f"studio/summary failed: {r_sum.status_code} {r_sum.text}"
    summary = r_sum.json()
    assert "pending_triage_count" in summary
    assert int(summary["pending_triage_count"]) >= 1

    r_log = viewer.get("/api/stewardship/audit-log")
    assert r_log.status_code == 200, f"audit-log failed: {r_log.status_code} {r_log.text}"
    entries = _list_from_payload(r_log.json(), "entries", "events", "audit_log", "items")
    assert isinstance(entries, list)


# =============================================================================
# F27 — Policy Simulator, ZEN 2.0.2 & Live Policy Sync (T1-F27-01..05)
# =============================================================================


def test_t1_f27_01_policies_simulate_returns_4_eur_kpis_and_deltas(api_client, db_engine):
    """T1-F27-01: POST /api/stewardship/policies/simulate returns 4 EUR KPIs, distribution, and affected issuers."""
    with db_engine.begin() as conn:
        _seed_m3_issuer(conn, name="RWE AG", eur=185_000_000.0, tier="bilateral")
        _seed_m3_issuer(
            conn,
            name="Heidelberg Materials AG",
            eur=62_000_000.0,
            tier="letter",
            lei="LZ2C6E0W5W7LQMX5ZI37",
            isin="DE0006047004",
        )

    analyst = api_client("analyst_1")
    resp = analyst.post(
        "/api/stewardship/policies/simulate",
        json={
            "bilateral_aum_threshold_eur": 50_000_000,
            "stalled_sla_days": 45,
            "walk_talk_gap_trigger": 20,
            "auto_flag_chair_vote_step_3": True,
            "hard_capex_alignment_gate": True,
        },
    )
    assert resp.status_code == 200, f"policies/simulate failed: {resp.status_code} {resp.text}"
    body = resp.json()
    assert_no_non_eur_currency(body)
    kpis = body.get("kpis", body)
    for k in ("tiers_flipped", "new_triggers", "ballots_flipped", "team_capacity_hours_delta"):
        assert k in kpis, f"Missing Policy Simulator KPI {k!r}: {sorted(kpis.keys())}"
    assert "distribution" in body or ("base_distribution" in body and "sim_distribution" in body)
    assert "affected_issuers" in body or "deltas" in body


def test_t1_f27_02_python_zen_engine_202_exact_version_and_deterministic_eval():
    """T1-F27-02: Python zen-engine is pinned at exact 2.0.2 and evaluates canonical JDM deterministically."""
    version = importlib.metadata.version("zen-engine")
    assert version == "2.0.2", f"Expected zen-engine==2.0.2 lockstep, found {version!r}"

    zen = importlib.import_module("zen")
    engine = zen.ZenEngine()
    decision = engine.create_decision(CANONICAL_JDM_GRAPH)
    ctx_bilateral = {"exposure_eur": 62_000_000, "walk_talk_gap": 24}
    ctx_letter = {"exposure_eur": 30_000_000, "walk_talk_gap": 10}
    ctx_monitor = {"exposure_eur": 10_000_000, "walk_talk_gap": 5}

    out_1 = decision.evaluate(ctx_bilateral)["result"]
    out_2 = decision.evaluate(ctx_bilateral)["result"]
    assert out_1 == out_2 == {"tier": "bilateral", "chair_vote_flag": True}
    assert decision.evaluate(ctx_letter)["result"] == {"tier": "letter", "chair_vote_flag": False}
    assert decision.evaluate(ctx_monitor)["result"] == {"tier": "monitor", "chair_vote_flag": False}


def test_t1_f27_03_stage_draft_creates_immutable_rc_without_mutating_active(api_client, db_engine):
    """T1-F27-03: POST /api/stewardship/policies/stage-draft creates immutable rc without mutating live policy."""
    analyst = api_client("analyst_1")
    before_active = analyst.get("/api/stewardship/policies/active")
    assert before_active.status_code == 200
    before_ver = before_active.json().get("version")

    r_stage = analyst.post(
        "/api/stewardship/policies/stage-draft",
        json={
            "policy_id": "coverage_policy",
            "version": "v2.5-rc1",
            "domain": "coverage",
            "graph_json": CANONICAL_JDM_GRAPH,
        },
    )
    assert r_stage.status_code in (200, 201), f"stage-draft failed: {r_stage.status_code} {r_stage.text}"
    staged = r_stage.json()
    assert staged.get("is_active") is False
    assert staged.get("saved_by") == "analyst_1"

    after_active = analyst.get("/api/stewardship/policies/active")
    assert after_active.status_code == 200
    assert after_active.json().get("version") == before_ver


def test_t1_f27_04_approver_activate_refreshes_selection_workbench_drifted_queue(api_client, db_engine):
    """T1-F27-04: Approver Four-Eyes activation publishes draft and immediately refreshes Selection drifted queue."""
    with db_engine.begin() as conn:
        _seed_m3_issuer(conn, name="Heidelberg Materials AG", eur=62_000_000.0, tier="letter", isin="DE0006047004")

    analyst = api_client("analyst_1")
    r_stage = analyst.post(
        "/api/stewardship/policies/stage-draft",
        json={
            "policy_id": "coverage_policy",
            "version": "v2.5-rc2",
            "domain": "coverage",
            "graph_json": CANONICAL_JDM_GRAPH,
        },
    )
    assert r_stage.status_code in (200, 201)
    draft_id = r_stage.json().get("policy_version_id") or r_stage.json().get("id") or "coverage_policy"

    approver = api_client("approver_1")
    r_act = approver.post(
        f"/api/stewardship/policies/{draft_id}/activate",
        json={"version": "v2.5-rc2"},
    )
    assert r_act.status_code == 200, f"policy activate failed: {r_act.status_code} {r_act.text}"
    assert r_act.json().get("activated_by") == "approver_1"

    r_drift = approver.get("/api/stewardship/lifecycle/candidates", params={"queue": "drifted"})
    assert r_drift.status_code == 200
    body = r_drift.json()
    assert "v2.5-rc2" in json.dumps(body) or len(_list_from_payload(body, "candidates", "items", "issuers")) >= 1


def test_t1_f27_05_policies_active_and_versions_endpoints(api_client, db_engine):
    """T1-F27-05: GET /api/stewardship/policies/active and /versions return active policy & version history."""
    analyst = api_client("analyst_1")
    r_stage = analyst.post(
        "/api/stewardship/policies/stage-draft",
        json={
            "policy_id": "coverage_policy",
            "version": "v2.5-rc3",
            "domain": "coverage",
            "graph_json": CANONICAL_JDM_GRAPH,
        },
    )
    assert r_stage.status_code in (200, 201)

    r_active = analyst.get("/api/stewardship/policies/active")
    r_versions = analyst.get("/api/stewardship/policies/versions")
    assert r_active.status_code == 200
    assert r_versions.status_code == 200
    versions = _list_from_payload(r_versions.json(), "versions", "items", "policies")
    assert any(v.get("version") == "v2.5-rc3" for v in versions)


# =============================================================================
# F28 — 7-Workspace Backend & OpenAPI Consolidation Contract (T1-F28-01..05)
# =============================================================================


def test_t1_f28_01_openapi_exposes_all_7_stewardiq_workspace_endpoints(api_client):
    """T1-F28-01: OpenAPI contract exposes endpoints for all 7 consolidated StewardIQ workspaces."""
    viewer = api_client("viewer")
    resp = viewer.get("/openapi.json")
    assert resp.status_code == 200
    paths = resp.json().get("paths", {})
    workspace_routes = (
        "/api/stewardship/triage",
        "/api/portfolio/monitor",
        "/api/stewardship/lifecycle/candidates",
        "/api/stewardship/issuers/{company_uuid}/warroom",
        "/api/stewardship/policies/simulate",
        "/api/stewardship/mandates",
        "/api/stewardship/reporting/layer-a",
    )
    for route in workspace_routes:
        assert route in paths, f"OpenAPI missing StewardIQ workspace route {route!r}"


def test_t1_f28_02_preserved_voting_and_rfp_endpoints_remain_mounted(api_client):
    """T1-F28-02: Preserved Proxy Voting and RFP endpoints remain mounted alongside StewardIQ routes."""
    viewer = api_client("viewer")
    resp = viewer.get("/openapi.json")
    assert resp.status_code == 200
    paths = list(resp.json().get("paths", {}).keys())
    assert any("/voting" in p or "/vote" in p for p in paths), "Preserved Proxy Voting endpoints missing from OpenAPI"
    assert any("/rfp" in p for p in paths), "Preserved RFP endpoints missing from OpenAPI"


def test_t1_f28_03_zero_duplicate_openapi_method_path_routes(api_client):
    """T1-F28-03: Zero duplicate (method, path) routes exist across all mounted FastAPI routers."""
    from arp.api.main import app

    seen: set[tuple[str, str]] = set()
    duplicates: list[tuple[str, str]] = []
    for route in app.routes:
        path = getattr(route, "path", None)
        methods = getattr(route, "methods", None) or set()
        if not path:
            continue
        for method in methods:
            if method in ("HEAD", "OPTIONS"):
                continue
            key = (method.upper(), path)
            if key in seen:
                duplicates.append(key)
            seen.add(key)
    assert not duplicates, f"Duplicate (method, path) routes detected: {duplicates}"


def test_t1_f28_04_studio_summary_exposes_all_workspace_header_badges(api_client, db_engine):
    """T1-F28-04: GET /api/stewardship/studio/summary returns counters for global 7-workspace header badges."""
    viewer = api_client("viewer")
    resp = viewer.get("/api/stewardship/studio/summary")
    assert resp.status_code == 200
    body = resp.json()
    required_counters = (
        "pending_triage_count",
        "critical_hotspot_count",
        "selection_drift_or_staged_count",
        "proxy_peak_agm_count",
        "proxy_conflict_count",
    )
    for counter in required_counters:
        assert counter in body, f"studio/summary missing badge counter {counter!r}; keys={sorted(body.keys())}"
        assert isinstance(body[counter], int) and body[counter] >= 0


def test_t1_f28_05_export_openapi_check_in_sync():
    """T1-F28-05: `python scripts/export_openapi.py --check` exits 0 confirming openapi.json sync."""
    proc = subprocess.run(
        [sys.executable, "scripts/export_openapi.py", "--check"],
        cwd=str(BACKEND_DIR),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"export_openapi.py --check failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
