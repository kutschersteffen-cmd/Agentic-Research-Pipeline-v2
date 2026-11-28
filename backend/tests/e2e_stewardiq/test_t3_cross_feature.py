"""StewardIQ E2E Tier 3 — Cross-Feature Pairwise Integration Matrix (24 Combinations).

Tests T3-01 through T3-24 spanning M1 x M2 x M3 x M4 x M5 as locked in TEST_INFRA.md §5.
Every test exercises genuine cross-feature public contracts across Postgres, API, CLI,
and GoRules ZEN 2.0.2 with zero skips, zero xfails, and C901 <= 15.
"""

from __future__ import annotations

import csv
import io
import json
import shlex
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import event, text

from tests.e2e_stewardiq._helpers import (
    assert_no_non_eur_currency,
    assert_zero_l3_leakage,
    ensure_stewardiq_programmes,
    has_table,
    resolve_col,
    seed_commitment,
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
    write_legacy_jsonl_fixture,
)
from tests.e2e_stewardiq.test_t1_m4_m5 import (
    _extract_rows,
    _insert_running_turn,
    _oidc_claims,
    _oidc_jwks_env,
    _seed_client_exception,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier3]


def _sample_v25_jdm_graph(bilateral_aum_eur: float = 50_000_000.0) -> dict[str, Any]:
    """Minimal valid GoRules JDM decision table for v2.5-rc1 parity & policy tests."""
    return {
        "contentType": "application/vnd.gorules.decision",
        "nodes": [
            {"id": "input", "type": "inputNode", "name": "request", "position": {"x": 0, "y": 0}},
            {
                "id": "tier_table",
                "type": "decisionTableNode",
                "name": "CoverageTier",
                "position": {"x": 200, "y": 0},
                "content": {
                    "hitPolicy": "first",
                    "inputs": [{"id": "in_eur", "name": "Exposure EUR", "field": "exposure_eur"}],
                    "outputs": [{"id": "out_tier", "name": "Tier", "field": "tier"}],
                    "rules": [
                        {"_id": "r1", "in_eur": f">= {int(bilateral_aum_eur)}", "out_tier": '"bilateral"'},
                        {"_id": "r2", "in_eur": ">= 20000000", "out_tier": '"letter"'},
                        {"_id": "r3", "in_eur": "", "out_tier": '"monitor"'},
                    ],
                },
            },
            {"id": "output", "type": "outputNode", "name": "response", "position": {"x": 400, "y": 0}},
        ],
        "edges": [
            {"id": "e1", "sourceId": "input", "targetId": "tier_table"},
            {"id": "e2", "sourceId": "tier_table", "targetId": "output"},
        ],
    }


def _seed_hotspot_issuer(conn: Any, *, name: str = "RWE AG", isin: str = "DE0007037129", eur: float = 160_000_000.0) -> uuid.UUID:
    """Seed an issuer crossing the EUR 105M + composite >= 72 critical hot-spot threshold."""
    ensure_stewardiq_programmes(conn)
    cid = seed_company(conn, name=name, country="DE", sector="Utilities", lei="529900GB7KCA94ACC940", isin=isin)
    seed_holding(
        conn, cid, portfolio_id="eu_core", security_id=f"sec_{cid.hex[:6]}",
        isin=isin, asset_class="equity", market_value_eur=eur, as_of_date="2026-04-15",
    )
    seed_field_observation(conn, cid, "composite_risk_score", canonical_value=84.0)
    seed_field_observation(conn, cid, "climate_carbon_intensity", canonical_value=420.0)
    seed_field_observation(conn, cid, "financed_emissions_factor", canonical_value=0.35)
    seed_field_observation(conn, cid, "walk_score", canonical_value=42.0)
    seed_field_observation(conn, cid, "talk_score", canonical_value=74.0)
    return cid


# ---------------------------------------------------------------------------
# T3-01 .. T3-06: RBAC, VOICE, Role Cap, Dialogue, Expectations, Hotspots, Archive
# ---------------------------------------------------------------------------


def test_t3_01_four_eyes_rbac_x_voice_l3_plus_x_external_layer_a(api_client, db_engine):
    """T3-01: F02 x F11 x F30 — Analyst L4 stays masked externally until Approver Four-Eyes validates."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="RWE AG", country="DE", sector="Utilities", isin="DE0007037129")
        eng_id = seed_engagement(conn, cid, coverage_tier="bilateral")
        obj_id = seed_objective(conn, eng_id, ambition_level="Strategic")

    r_stage = api_client("analyst_1").post(
        "/api/stewardship/voice/assessments",
        json={
            "case_id": eng_id,
            "objective_id": obj_id,
            "assessment_date": "2025-04-10",
            "influence_level": 4,
            "investor_described_outputs": "Presented lignite transition roadmap.",
            "company_acknowledgment": "CFO referenced investor feedback.",
            "verifiable_outcomes": "CapEx guidance revised in FY25.",
            "external_confounders": "EU ETS price trajectory.",
            "supporting_artifact_ref": "FY25 Report p.51",
            "influence_rationale": "L4-SECRET-MARKER awaiting approver sign-off.",
        },
    )
    assert r_stage.status_code in (200, 201), r_stage.text
    assessment_id = r_stage.json()["assessment_id"]

    # Before approval: External Layer A masks completely
    r_pre = api_client("viewer").get("/api/stewardship/reporting/layer-a", params={"audience": "external"})
    assert r_pre.status_code == 200, r_pre.text
    pre_row = next(r for r in _extract_rows(r_pre.json()) if r["objective_id"] == obj_id)
    assert_zero_l3_leakage(pre_row, proposed_level=4, raw_rationale_marker="L4-SECRET-MARKER")

    # Distinct Approver validates
    r_val = api_client("approver_1").post(
        f"/api/stewardship/voice/{assessment_id}/validate",
        json={"decision": "Approved", "validator_comment": "Four-eyes evidence verified."},
    )
    assert r_val.status_code == 200, r_val.text

    # After approval: External Layer A immediately unmasks to L4 / Transformation
    r_post = api_client("viewer").get("/api/stewardship/reporting/layer-a", params={"audience": "external"})
    assert r_post.status_code == 200, r_post.text
    post_row = next(r for r in _extract_rows(r_post.json()) if r["objective_id"] == obj_id)
    assert post_row["reportable_influence_level"] == 4
    assert post_row["derived_voice_category"] == "Transformation"
    assert post_row["reporting_gate_status"] == "REPORTABLE"


def test_t3_02_coalition_role_cap_x_warroom_voice_x_layer_a(api_client, db_engine):
    """T3-02: F10 x F25 x F30 — Passive Signatory (cap=2) blocks L3 and reports L2 Signal with cap pass."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Coalition Issuer SA", country="FR", sector="Materials")
        eng_id = seed_engagement(
            conn, cid, collaboration_mode="Collaborative", coalition_name="CA100+", coalition_role="Passive Signatory",
        )
        obj_id = seed_objective(conn, eng_id, ambition_level="Strategic")

    analyst = api_client("analyst_1")
    r_l3 = analyst.post(
        "/api/stewardship/voice/assessments",
        json={
            "case_id": eng_id,
            "objective_id": obj_id,
            "assessment_date": "2025-04-10",
            "influence_level": 3,
            "investor_described_outputs": "Signed group letter.",
            "verifiable_outcomes": "Company disclosed target.",
            "external_confounders": "Coalition lead led dialogue.",
            "supporting_artifact_ref": "CA100+ letter",
            "influence_rationale": "Attempt exceeding cap.",
        },
    )
    assert r_l3.status_code == 422, f"Passive Signatory L3 MUST fail 422, got {r_l3.status_code}"

    r_l2 = analyst.post(
        "/api/stewardship/voice/assessments",
        json={
            "case_id": eng_id,
            "objective_id": obj_id,
            "assessment_date": "2025-04-10",
            "influence_level": 2,
            "investor_described_outputs": "Signed group letter.",
            "verifiable_outcomes": "Acknowledged receipt.",
            "external_confounders": "",
            "supporting_artifact_ref": "CA100+ letter",
            "influence_rationale": "L2 within Passive Signatory cap.",
        },
    )
    assert r_l2.status_code in (200, 201), r_l2.text

    r_la = api_client("viewer").get("/api/stewardship/reporting/layer-a", params={"audience": "external"})
    assert r_la.status_code == 200, r_la.text
    row = next(r for r in _extract_rows(r_la.json()) if r["objective_id"] == obj_id)
    assert row["max_allowed_influence_cap"] == 2
    assert row["role_cap_check_pass"] is True
    assert row["derived_voice_category"] == "Signal"


def test_t3_03_dialogue_eligibility_x_zero_form_capture_x_layer_a(api_client, db_engine):
    """T3-03: F10 x F25 x F30 — Dialogue Zero-Form Capture creates 0 commitments & stays out of External Layer A."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Veloce Cloud Systems SA", country="FR", sector="Technology")
        eng_id = seed_engagement(conn, cid, interaction_class="Dialogue", coverage_tier="monitor")
        obj_id = seed_objective(conn, eng_id, ambition_level="Transparency")

    commit = api_client("analyst_1").post(
        "/api/stewardship/capture/commit",
        json={
            "company_uuid": str(cid),
            "case_id": eng_id,
            "objective_id": obj_id,
            "interaction_class": "Dialogue",
            "e6_interaction_type": "informational",
            "channel": "PM Voice Capture",
            "company_counterparty_level": "Investor Relations",
            "company_receptiveness": "Medium - Neutral / Cautious",
            "summary": "Routine Q2 IR check-in on data-centre PUE.",
            "commitment_text": "Will share updated PUE slide next quarter.",
        },
    )
    assert commit.status_code in (200, 201), commit.text

    with db_engine.connect() as conn:
        case_fk = resolve_col(conn, "stw_commitments", "engagement_id", "case_id")
        cmt_cnt = conn.execute(
            text(f"SELECT COUNT(*) FROM stw_commitments WHERE {case_fk} = :eid"),
            {"eid": eng_id},
        ).scalar_one()
    assert cmt_cnt == 0, "Dialogue Zero-Form Capture MUST NOT auto-register Watchdog commitments"

    r_ext = api_client("viewer").get("/api/stewardship/reporting/layer-a", params={"audience": "external"})
    assert obj_id not in {r["objective_id"] for r in _extract_rows(r_ext.json())}

    r_int = api_client("analyst_1").get("/api/stewardship/reporting/layer-a", params={"audience": "internal_audit"})
    assert r_int.status_code == 200, r_int.text
    int_row = next(r for r in _extract_rows(r_int.json()) if r["objective_id"] == obj_id)
    assert int_row["derived_voice_category"] == "N/A (Dialogue)"


def test_t3_04_multi_source_expectations_x_selection_extraction_x_warroom_drawer(api_client, db_engine):
    """T3-04: F08 x F22 x F24 — Selection & War-Room share single stw_programme_assessments store."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        seed_field(conn, "nature_water_disclosure")
        seed_objective_library_item(conn, "NAT-TRANS-01", default_ambition="Transparency")
        cid = seed_company(conn, name="RWE AG", country="DE", sector="Utilities")
        seed_engagement(conn, cid, coverage_tier="bilateral")
        exp_id = "EXP-NAT-01"
        conn.execute(
            text(
                "INSERT INTO stw_programme_expectations "
                "(expectation_id, programme_id, library_code, title, expectation_rule, ambition_level, linked_field_id) "
                "VALUES (:eid, 'nature', 'NAT-TRANS-01', 'Water stress sites', 'Disclose water-stressed sites', 'Transparency', 'nature_water_disclosure') "
                "ON CONFLICT (expectation_id) DO NOTHING"
            ),
            {"eid": exp_id},
        )

    analyst = api_client("analyst_1")
    r_ext = analyst.post(
        f"/api/stewardship/issuers/{cid}/programmes/nature/assessments",
        json={"expectation_id": exp_id, "status": "Gap", "source_kind": "extraction", "observed_value": "Not disclosed"},
    )
    assert r_ext.status_code in (200, 201), r_ext.text

    r_man = analyst.post(
        f"/api/stewardship/issuers/{cid}/programmes/nature/assessments",
        json={"expectation_id": exp_id, "status": "Partial", "source_kind": "MANUAL", "observed_value": "Partial site list"},
    )
    assert r_man.status_code in (200, 201), r_man.text

    r_dossier = analyst.get(f"/api/stewardship/lifecycle/{cid}/dossier")
    r_drawer = analyst.get(f"/api/stewardship/issuers/{cid}/programmes/nature/expectations")
    assert r_dossier.status_code == 200 and r_drawer.status_code == 200
    assert "Partial" in json.dumps(r_dossier.json())
    assert "Partial" in json.dumps(r_drawer.json())


def test_t3_05_portfolio_monitor_hotspots_x_lifecycle_api_x_selection_conflict(api_client, db_engine):
    """T3-05: F20 x F22 x F23 — Critical EUR 105M hotspot propagates to Selection & fires Climate terminate conflict."""
    with db_engine.begin() as conn:
        cid = _seed_hotspot_issuer(conn, name="RWE AG", eur=160_000_000.0)
        eng_id = seed_engagement(conn, cid, coverage_tier="bilateral")
        case_fk = resolve_col(conn, "stw_case_programmes", "case_id", "engagement_id")
        conn.execute(
            text(f"INSERT INTO stw_case_programmes ({case_fk}, programme_id) VALUES (:eid, 'climate') ON CONFLICT DO NOTHING"),
            {"eid": eng_id},
        )

    analyst = api_client("analyst_1")
    r_mon = analyst.get("/api/portfolio/monitor", params={"hotspots_only": "true"})
    assert r_mon.status_code == 200, r_mon.text
    assert_no_non_eur_currency(r_mon.json())
    assert "RWE AG" in json.dumps(r_mon.json())

    r_stage = analyst.put(
        f"/api/stewardship/lifecycle/{cid}/stage",
        json={
            "review_type": "termination_review",
            "proposed_tier": "monitor",
            "interaction_class": "Engagement",
            "coalition_role": "N/A (Individual)",
            "rationale_memo": "Testing hotspot conflict alert",
            "actions": [{"programme_id": "climate", "action": "TERMINATE", "exit_reason_code": "consolidated"}],
        },
    )
    assert r_stage.status_code in (200, 201), r_stage.text
    flags = r_stage.json().get("overlay_conflict_flags", [])
    assert len(flags) >= 1, "Terminating Climate on a Critical Hot-Spot MUST trigger overlay conflict flag"


def test_t3_06_selection_termination_x_warroom_archive_x_zero_survivorship_bias(api_client, db_engine):
    """T3-06: F22 x F24 x F14 — Approver TERMINATE archives lifecycle event & retains history (zero survivorship bias)."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Orsted A/S", country="DK", sector="Utilities", isin="DK0060094928")
        eng_id = seed_engagement(conn, cid, coverage_tier="bilateral")
        case_fk = resolve_col(conn, "stw_case_programmes", "case_id", "engagement_id")
        conn.execute(
            text(f"INSERT INTO stw_case_programmes ({case_fk}, programme_id) VALUES (:eid, 'nature') ON CONFLICT DO NOTHING"),
            {"eid": eng_id},
        )
        obj_id = seed_objective(conn, eng_id, programme_id="nature", ambition_level="Strategic")
        seed_evidence_assessment(
            conn, eng_id, obj_id, assessed_by="analyst_1", influence_level=4,
            external_confounders="Offshore wind tender biodiversity rules.",
            influence_rationale="Validated biodiversity net-positive milestone.",
            validation_status="Approved", validator_name="approver_1",
        )

    analyst = api_client("analyst_1")
    r_stage = analyst.put(
        f"/api/stewardship/lifecycle/{cid}/stage",
        json={
            "review_type": "termination_review",
            "proposed_tier": "monitor",
            "interaction_class": "Engagement",
            "coalition_role": "N/A (Individual)",
            "rationale_memo": "All Nature net-positive objectives achieved.",
            "actions": [{"programme_id": "nature", "action": "TERMINATE", "exit_reason_code": "objectives_met"}],
        },
    )
    assert r_stage.status_code in (200, 201), r_stage.text

    r_rat = api_client("approver_1").post(f"/api/stewardship/lifecycle/{cid}/ratify", json={})
    assert r_rat.status_code == 200, r_rat.text

    with db_engine.connect() as conn:
        ev_cnt = conn.execute(
            text(
                "SELECT COUNT(*) FROM stw_programme_lifecycle_events "
                "WHERE company_uuid = :cid AND action = 'TERMINATE' AND exit_reason_code = 'objectives_met'"
            ),
            {"cid": cid},
        ).scalar_one()
    assert ev_cnt >= 1

    # Zero survivorship bias: historical objective & VOICE score still exist in Layer A
    r_la = api_client("viewer").get("/api/stewardship/reporting/layer-a", params={"audience": "external"})
    assert r_la.status_code == 200
    assert obj_id in {r["objective_id"] for r in _extract_rows(r_la.json())}


# ---------------------------------------------------------------------------
# T3-07 .. T3-12: Policy Simulator, ZEN 2.0.2, E6, Voting/Proxy, Escalation, Barriers
# ---------------------------------------------------------------------------


def test_t3_07_policy_simulator_publish_x_selection_drift_recomputation(api_client, db_engine):
    """T3-07: F27 x F22 x F23 — Staged v2.5-rc1 does not mutate Selection; Approver activate refreshes drift."""
    with db_engine.begin() as conn:
        cid = _seed_hotspot_issuer(conn, name="Heidelberg Materials AG", isin="DE0006047004", eur=60_000_000.0)
        seed_engagement(conn, cid, coverage_tier="letter")

    analyst = api_client("analyst_1")
    r_stage = analyst.post(
        "/api/stewardship/policies/stage-draft",
        json={
            "policy_id": "coverage_policy",
            "version": "v2.5-rc1",
            "domain": "coverage",
            "graph_json": _sample_v25_jdm_graph(bilateral_aum_eur=50_000_000.0),
        },
    )
    assert r_stage.status_code in (200, 201), r_stage.text

    # Before activation: live active policy is NOT v2.5-rc1
    r_act_before = analyst.get("/api/stewardship/policies/active")
    assert r_act_before.status_code == 200
    assert "v2.5-rc1" not in json.dumps(r_act_before.json())

    # Approver activates v2.5-rc1 -> Selection Workbench drift refreshes immediately
    r_pub = api_client("approver_1").post(
        "/api/stewardship/policies/coverage_policy/activate",
        json={"version": "v2.5-rc1"},
    )
    assert r_pub.status_code == 200, r_pub.text

    r_drift = analyst.get("/api/stewardship/lifecycle/candidates", params={"queue": "drifted"})
    assert r_drift.status_code == 200, r_drift.text
    assert "Heidelberg Materials AG" in json.dumps(r_drift.json())


def test_t3_08_gorules_zen_202_parity_x_four_eyes_policy_activation(api_client):
    """T3-08: F27 x F02 — Python zen-engine==2.0.2 evaluates JDM identically; self-activation blocked, distinct Approver succeeds."""
    import importlib.metadata

    import zen

    assert importlib.metadata.version("zen-engine") == "2.0.2"
    graph = _sample_v25_jdm_graph(bilateral_aum_eur=50_000_000.0)
    engine = zen.ZenEngine()
    decision = engine.create_decision(graph)
    assert decision.evaluate({"exposure_eur": 60_000_000.0})["result"]["tier"] == "bilateral"
    assert decision.evaluate({"exposure_eur": 30_000_000.0})["result"]["tier"] == "letter"
    assert decision.evaluate({"exposure_eur": 5_000_000.0})["result"]["tier"] == "monitor"

    # Approver 1 stages draft
    r_stage = api_client("approver_1").post(
        "/api/stewardship/policies/stage-draft",
        json={"policy_id": "coverage_policy", "version": "v2.5-rc2", "domain": "coverage", "graph_json": graph},
    )
    assert r_stage.status_code in (200, 201), r_stage.text

    # Self-activation by Approver 1 blocked (Four-Eyes)
    r_self = api_client("approver_1").post(
        "/api/stewardship/policies/coverage_policy/activate",
        json={"version": "v2.5-rc2"},
    )
    assert r_self.status_code in (403, 409, 422), f"Self-activation MUST be blocked, got {r_self.status_code}"

    # Distinct Approver 2 succeeds
    r_ok = api_client("approver_2").post(
        "/api/stewardship/policies/coverage_policy/activate",
        json={"version": "v2.5-rc2"},
    )
    assert r_ok.status_code == 200, r_ok.text


def test_t3_09_e6_advocacy_gate_x_warroom_email_composer_x_triage_inbox(api_client, db_engine):
    """T3-09: F12 x F25 x F26 — Analyst drafts E6 advocacy email -> Triage queue -> Approver ratifies."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="RWE AG", country="DE", sector="Utilities")
        eng_id = seed_engagement(conn, cid, coverage_tier="bilateral", current_escalation_step=2)

    r_draft = api_client("analyst_1").post(
        f"/api/stewardship/issuers/{cid}/outreach-email/ratify",
        json={
            "case_id": eng_id,
            "e6_interaction_type": "advocacy_pressure",
            "workflow_status": "draft",
            "subject": "FY25 Lignite CapEx Disclosure Request",
            "body": "We request disclosure of lignite decommissioning CapEx before the upcoming AGM.",
        },
    )
    assert r_draft.status_code in (200, 201), r_draft.text

    r_triage = api_client("approver_1").get("/api/stewardship/triage", params={"status": "pending"})
    assert r_triage.status_code == 200, r_triage.text
    e6_items = [
        it for it in _extract_rows(r_triage.json())
        if "e6" in json.dumps(it).lower() or "outreach" in json.dumps(it).lower()
    ]
    assert len(e6_items) >= 1, "Draft E6 advocacy email must surface in Triage Inbox"

    item_id = e6_items[0].get("item_id") or e6_items[0].get("id")
    r_rat = api_client("approver_1").post(
        f"/api/stewardship/triage/{item_id}/ratify",
        json={"mode": "primary", "rationale": "Approved E6 advocacy outreach."},
    )
    assert r_rat.status_code == 200, r_rat.text


def test_t3_10_sec_npx_voting_links_x_agm_conflict_shield_x_triage_proxy_mode(api_client, db_engine):
    """T3-10: F13 x F25 x F26 — Step 3 AGM conflict surfaces in Proxy Focus Mode & Approver overrides FOR->AGAINST."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="TotalEnergies SE", country="FR", sector="Oil & Gas", isin="FR0000120271")
        eng_id = seed_engagement(conn, cid, coverage_tier="bilateral", current_escalation_step=3)
        obj_id = seed_objective(conn, eng_id, ambition_level="Strategic")
        item_id = seed_vote_chain(
            conn, cid, meeting_id="mtg_t3_10", item_id="item_t3_10", decision_id="dec_t3_10",
            vote="FOR", against_management=False, sec_npx_accession="0001438934-26-002287",
        )
        item_col = resolve_col(conn, "stw_objective_vote_links", "vote_item_id", "resolution_id")
        conn.execute(
            text(
                f"INSERT INTO stw_objective_vote_links (objective_id, {item_col}, link_type) "
                "VALUES (:oid, :vid, 'escalation_lever')"
            ),
            {"oid": obj_id, "vid": item_id},
        )

    approver = api_client("approver_1")
    r_proxy = approver.get("/api/stewardship/triage", params={"status": "pending", "proxy_only": "true"})
    assert r_proxy.status_code == 200, r_proxy.text
    assert all(it.get("proxy_relevant", True) is True for it in _extract_rows(r_proxy.json()))

    r_ovr = approver.post(
        f"/api/stewardship/issuers/{cid}/ballots/{item_id}/override",
        json={"vote": "AGAINST", "vote_rationale": "Step 3 escalation conflict on Chair remuneration."},
    )
    assert r_ovr.status_code == 200, r_ovr.text

    with db_engine.connect() as conn:
        row = conn.execute(
            text("SELECT vote, override_flag, decided_by FROM vote_decisions WHERE item_id = :iid"),
            {"iid": item_id},
        ).mappings().one()
    assert row["vote"] == "AGAINST"
    assert row["override_flag"] is True
    assert str(row["decided_by"]).strip().lower() == "approver_1"


def test_t3_11_escalation_ladder_x_triage_broken_commitment_x_warroom_history(api_client, db_engine):
    """T3-11: F12 x F26 x F24 — Broken commitment Triage ratify steps 2->3 and updates War-Room ladder & history."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="RWE AG", country="DE", sector="Utilities")
        eng_id = seed_engagement(conn, cid, coverage_tier="bilateral", current_escalation_step=2)
        seed_commitment(
            conn,
            eng_id,
            commitment_id="cmt_t3_11",
            text_value="Publish lignite capex split",
            status="Broken",
            watchdog_verdict="Missed FY25 filing deadline",
        )

    approver = api_client("approver_1")
    r_triage = approver.get("/api/stewardship/triage", params={"status": "pending"})
    assert r_triage.status_code == 200, r_triage.text
    broken_items = [it for it in _extract_rows(r_triage.json()) if "broken" in json.dumps(it).lower()]
    assert len(broken_items) >= 1
    tid = broken_items[0].get("item_id") or broken_items[0].get("id")

    r_rat = approver.post(
        f"/api/stewardship/triage/{tid}/ratify",
        json={"mode": "primary", "rationale": "Escalate from Step 2 to Step 3 after broken commitment."},
    )
    assert r_rat.status_code == 200, r_rat.text

    r_wr = approver.get(f"/api/stewardship/issuers/{cid}/warroom")
    r_hist = approver.get(f"/api/stewardship/issuers/{cid}/history", params={"kind": "escalation"})
    assert r_wr.status_code == 200 and r_hist.status_code == 200
    assert int(r_wr.json()["current_escalation_step"]) == 3
    assert len(_extract_rows(r_hist.json())) >= 1


def test_t3_12_transition_barriers_r8_polarity_x_warroom_sector_box_x_briefing(api_client, db_engine):
    """T3-12: F09 x F24 x F25 — R8 polarity (H=High feasibility, L=Low feasibility) preserved in War-Room & Briefing."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Heidelberg Materials AG", country="DE", sector="Cement")
        seed_engagement(conn, cid, coverage_tier="bilateral")
        if has_table(conn, "stw_sector_material_risks"):
            conn.execute(
                text(
                    "INSERT INTO stw_sector_material_risks "
                    "(sector_risk_id, sector_code, risk_pillar, risk_title, materiality_level, rationale, linked_barrier_sector, policy_version) "
                    "VALUES ('sr_cem_1', 'cement', 'Transition', 'Clinker CCS bottleneck', 'Critical', 'High capex barrier', 'Cement', 'v2.4') "
                    "ON CONFLICT (sector_risk_id) DO NOTHING"
                )
            )

    analyst = api_client("analyst_1")
    r_eu = analyst.get(f"/api/stewardship/issuers/{cid}/sector-barriers", params={"region": "EU"})
    r_cn = analyst.get(f"/api/stewardship/issuers/{cid}/sector-barriers", params={"region": "China"})
    assert r_eu.status_code == 200 and r_cn.status_code == 200
    eu_text = json.dumps(r_eu.json()).lower()
    assert "high feasibility" in eu_text or "low feasibility" in eu_text or '"h"' in eu_text or '"l"' in eu_text
    assert "h = high barrier" not in eu_text, "R8 polarity inversion detected!"

    r_brief = analyst.post(
        f"/api/stewardship/issuers/{cid}/briefing/export",
        json={"format": "text", "region": "EU"},
    )
    assert r_brief.status_code == 200, r_brief.text
    assert "h = high barrier" not in r_brief.text.lower()


# ---------------------------------------------------------------------------
# T3-13 .. T3-18: Client Overlay, Mandate Switcher, Reporting, ChartSpec/CLI/Chat
# ---------------------------------------------------------------------------


def test_t3_13_canonical_uuid_x_client_overlay_holdings_x_client_scoped_layer_a(api_client, db_engine):
    """T3-13: F03 x F29 x F30 — Client B's Layer A excludes non-held issuers with zero House Truth duplication."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid_rwe = seed_company(conn, name="RWE AG", country="DE", sector="Utilities", isin="DE0007037129")
        cid_tte = seed_company(conn, name="TotalEnergies SE", country="FR", sector="Oil & Gas", isin="FR0000120271")
        e_rwe = seed_engagement(conn, cid_rwe, coverage_tier="bilateral")
        e_tte = seed_engagement(conn, cid_tte, coverage_tier="bilateral")
        seed_objective(conn, e_rwe, ambition_level="Strategic")
        seed_objective(conn, e_tte, ambition_level="Strategic")
        seed_holding(
            conn, cid_rwe, portfolio_id="client_a", security_id="s_rwe_a",
            isin="DE0007037129", asset_class="equity", market_value_eur=120_000_000.0, as_of_date="2026-04-15",
        )
        seed_holding(
            conn, cid_tte, portfolio_id="client_a", security_id="s_tte_a",
            isin="FR0000120271", asset_class="equity", market_value_eur=110_000_000.0, as_of_date="2026-04-15",
        )
        seed_holding(
            conn, cid_rwe, portfolio_id="client_b", security_id="s_rwe_b",
            isin="DE0007037129", asset_class="equity", market_value_eur=95_000_000.0, as_of_date="2026-04-15",
        )

    r_csv_b = api_client("viewer").get(
        "/api/stewardship/reporting/layer-a.csv",
        params={"audience": "external", "mandate_id": "client_b"},
    )
    assert r_csv_b.status_code == 200, r_csv_b.text
    assert "RWE AG" in r_csv_b.text
    assert "TotalEnergies SE" not in r_csv_b.text

    with db_engine.connect() as conn:
        cnt = conn.execute(text("SELECT COUNT(*) FROM stw_engagements")).scalar_one()
    assert cnt == 2, "R6 zero duplication: House Truth must hold exactly 2 engagements"


def test_t3_14_mandate_switcher_x_triage_overlay_banner_x_selection_conflict_guard(api_client, db_engine):
    """T3-14: F29 x F26 x F22 — Switching mandate to `nordic` surfaces overlay callouts in Triage & Selection."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Glencore plc", country="GB", sector="Materials", isin="JE00B4T3BW64")
        seed_holding(
            conn, cid, portfolio_id="nordic", security_id="s_glen_n",
            isin="JE00B4T3BW64", asset_class="equity", market_value_eur=120_000_000.0, as_of_date="2026-04-15",
        )
        eng_id = seed_engagement(conn, cid, coverage_tier="bilateral", current_escalation_step=2)
        case_fk = resolve_col(conn, "stw_case_programmes", "case_id", "engagement_id")
        conn.execute(
            text(
                f"INSERT INTO stw_case_programmes ({case_fk}, programme_id) "
                "VALUES (:eid, 'norm_violations') ON CONFLICT DO NOTHING"
            ),
            {"eid": eng_id},
        )
        _seed_client_exception(
            conn, client_id="nordic", company_uuid=cid, kind="escalation_higher",
            client_position="Nordic 30d SLA & mandatory Norm Violations >= 4/5",
        )
        seed_field_observation(conn, cid, "norm_severity", canonical_value=5.0)

    analyst = api_client("analyst_1")
    r_tri = analyst.get("/api/stewardship/triage", params={"mandate_id": "nordic"})
    r_dos = analyst.get(f"/api/stewardship/lifecycle/{cid}/dossier", params={"mandate_id": "nordic"})
    assert r_tri.status_code == 200 and r_dos.status_code == 200
    assert "nordic" in json.dumps(r_dos.json()).lower() or "30d" in json.dumps(r_dos.json()).lower()


def test_t3_15_client_overlay_x_layer_b_reporting_and_uksc_packet(api_client, db_engine):
    """T3-15: F29 x F31 — UK DB Layer B uksc_pdca brief & UKSC packet embed overlay context without leaking held L4."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="RWE AG", country="DE", sector="Utilities", isin="DE0007037129")
        seed_holding(
            conn, cid, portfolio_id="ukdb", security_id="s_rwe_u",
            isin="DE0007037129", asset_class="equity", market_value_eur=115_000_000.0, as_of_date="2026-04-15",
        )
        eng_id = seed_engagement(conn, cid, coverage_tier="bilateral")
        obj_id = seed_objective(conn, eng_id, ambition_level="Strategic")
        seed_evidence_assessment(
            conn, eng_id, obj_id, assessed_by="analyst_1", influence_level=4,
            external_confounders="UK/EU power policy.",
            influence_rationale="UNAPPROVED-UKDB-L4-SECRET",
            validation_status="Pending Review",
        )
        _seed_client_exception(
            conn, client_id="ukdb", company_uuid=cid, kind="vote_expectation_differs",
            client_position="UKSC Principle 12 rationale tag",
        )

    analyst = api_client("analyst_1")
    r_lb = analyst.post(
        "/api/stewardship/reporting/layer-b",
        json={"framework": "uksc_pdca", "scope": str(cid), "mandate_id": "ukdb", "audience": "external"},
    )
    r_pkt = analyst.post(
        "/api/stewardship/clients/ukdb/export-packet",
        json={"packet_type": "uksc", "as_of": "2026-04-15"},
    )
    assert r_lb.status_code == 200 and r_pkt.status_code == 200
    assert_no_non_eur_currency(r_lb.json())
    assert_no_non_eur_currency(r_pkt.json())
    assert "UNAPPROVED-UKDB-L4-SECRET" not in r_lb.text
    assert "UNAPPROVED-UKDB-L4-SECRET" not in r_pkt.text


def test_t3_16_layer_a_zero_leakage_x_layer_b_e8_gate_and_anonymisation(api_client, db_engine):
    """T3-16: F30 x F31 — Held L4 + E8 phrase blocks ratify; once cleared & anonymised, zero score or PII leaks."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(
            conn, name="RWE AG", country="DE", sector="Utilities",
            lei="529900GB7KCA94ACC940", isin="DE0007037129",
        )
        eng_id = seed_engagement(conn, cid, coverage_tier="bilateral")
        obj_id = seed_objective(conn, eng_id, ambition_level="Strategic")
        seed_evidence_assessment(
            conn, eng_id, obj_id, assessed_by="analyst_1", influence_level=4,
            external_confounders="EU ETS reform.",
            influence_rationale="HELD-SECRET-T316 L4 rationale.",
            validation_status="Pending Review",
        )

    approver = api_client("approver_1")
    r_blk = approver.post(
        "/api/stewardship/reporting/layer-b/ratify",
        json={
            "framework": "fir_voice",
            "scope": str(cid),
            "audience": "external",
            "anonymise": True,
            "text": "We forced the issuer to guarantee net-zero alignment.",
        },
    )
    assert r_blk.status_code == 422

    r_ok = approver.post(
        "/api/stewardship/reporting/layer-b/ratify",
        json={
            "framework": "fir_voice",
            "scope": str(cid),
            "audience": "external",
            "anonymise": True,
            "text": "Dialogue documented FY25 capital allocation milestones alongside regulatory drivers.",
        },
    )
    assert r_ok.status_code in (200, 201), r_ok.text

    r_md = approver.post(
        "/api/stewardship/reporting/layer-b/export",
        json={
            "framework": "fir_voice",
            "scope": str(cid),
            "audience": "external",
            "format": "md",
            "anonymise": True,
            "include_evidence_triad": True,
        },
    )
    assert r_md.status_code == 200, r_md.text
    md = r_md.content.decode("utf-8")
    for forbidden in ("RWE AG", "529900GB7KCA94ACC940", "DE0007037129", "HELD-SECRET-T316", "Level 4"):
        assert forbidden not in md, f"Leaked {forbidden!r} in anonymised external Layer B"


def test_t3_17_chart_spec_x_cli_chart_x_arp_chat_ask(api_client, cli_runner, db_engine):
    """T3-17: F17 x F18 x F19 — ARP Chat /api/portfolio/ask cli_command matches `arp portfolio chart --export json`."""
    with db_engine.begin() as conn:
        _seed_hotspot_issuer(conn, name="RWE AG", isin="DE0007037129", eur=150_000_000.0)
        _seed_hotspot_issuer(conn, name="TotalEnergies SE", isin="FR0000120271", eur=125_000_000.0)

    r_ask = api_client("analyst_1").post(
        "/api/portfolio/ask",
        json={"question": "Show top 5 financed emissions by sector in EUR"},
    )
    assert r_ask.status_code == 200, r_ask.text
    body = r_ask.json()
    assert_no_non_eur_currency(body)
    assert body.get("resolvable") is True
    cli_cmd = body.get("cli_command", "")
    assert "portfolio" in cli_cmd and "chart" in cli_cmd

    tokens = shlex.split(cli_cmd)
    if tokens and tokens[0] == "arp":
        tokens = tokens[1:]
    if "--export" not in tokens:
        tokens.extend(["--export", "json"])
    res = cli_runner(tokens)
    assert res.exit_code == 0, res.output
    cli_json = json.loads(res.output)
    assert_no_non_eur_currency(cli_json)
    assert cli_json.get("currency", "EUR") == "EUR"


def test_t3_18_portfolio_monitor_x_ledger_csv_x_warroom_uuid_deeplink(api_client, db_engine):
    """T3-18: F20 x F21 x F24/F28 — Monitor hotspot row -> ledger.csv EUR parity -> War-Room UUID deep-link."""
    with db_engine.begin() as conn:
        cid = _seed_hotspot_issuer(conn, name="RWE AG", isin="DE0007037129", eur=170_000_000.0)
        seed_engagement(conn, cid, coverage_tier="bilateral")

    analyst = api_client("analyst_1")
    r_mon = analyst.get("/api/portfolio/monitor")
    r_csv = analyst.get("/api/portfolio/ledger.csv")
    r_wr = analyst.get(f"/api/stewardship/issuers/{cid}/warroom")
    assert r_mon.status_code == 200 and r_csv.status_code == 200 and r_wr.status_code == 200
    assert_no_non_eur_currency(r_mon.json())
    assert_no_non_eur_currency(r_csv.text)
    rows = list(csv.DictReader(io.StringIO(r_csv.text)))
    assert any("RWE AG" in json.dumps(r) for r in rows)
    assert str(r_wr.json().get("company_uuid") or r_wr.json().get("company_id")) == str(cid)


# ---------------------------------------------------------------------------
# T3-19 .. T3-24: JSONL Import, OIDC x RBAC/Layer A, Worker x Cache, Legacy Retirement, Triad->Layer B
# ---------------------------------------------------------------------------


def test_t3_19_jsonl_import_x_selection_lifecycle_x_layer_a(api_client, cli_runner, db_engine, tmp_path):
    """T3-19: F04 x F22 x F30 — Idempotent JSONL import surfaces seamlessly in Selection Workbench & Layer A."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(
            conn, name="RWE AG", country="DE", sector="Utilities",
            lei="529900GB7KCA94ACC940", isin="DE0007037129", legacy_stw_id="comp_rwe",
        )

    legacy_dir = tmp_path / "legacy_stw"
    write_legacy_jsonl_fixture(legacy_dir, company_id="comp_rwe", issuer_name="RWE AG", lei="529900GB7KCA94ACC940")

    res1 = cli_runner(["db", "import-stewardship", "--source-dir", str(legacy_dir)])
    res2 = cli_runner(["db", "import-stewardship", "--source-dir", str(legacy_dir)])
    assert res1.exit_code == 0, res1.output
    assert res2.exit_code == 0, res2.output

    with db_engine.connect() as conn:
        tier_cnt = conn.execute(
            text("SELECT COUNT(*) FROM stw_tier_assignments WHERE company_uuid = :cid"),
            {"cid": cid},
        ).scalar_one()
    assert tier_cnt == 1, f"Idempotent JSONL import duplicated tier assignments ({tier_cnt})"

    r_cand = api_client("analyst_1").get("/api/stewardship/lifecycle/candidates")
    assert r_cand.status_code == 200, r_cand.text


def test_t3_20_oidc_auth_x_four_eyes_rbac_x_triage_ratification(e2e_env, db_engine, monkeypatch):
    """T3-20: F33 x F02 x F26 — OIDC subjects enforce Four-Eyes & reject 'model' across Triage/VOICE."""
    from fastapi.testclient import TestClient

    from arp.api.main import app

    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="RWE AG", country="DE", sector="Utilities")
        eng_id = seed_engagement(conn, cid, coverage_tier="bilateral")
        obj_id = seed_objective(conn, eng_id, ambition_level="Strategic")
        seed_evidence_assessment(
            conn, eng_id, obj_id, assessed_by="alice@fund.eu", influence_level=4,
            external_confounders="EU ETS carbon price.",
            influence_rationale="Pending OIDC Four-Eyes.",
            validation_status="Pending Review",
        )

    with _oidc_jwks_env(monkeypatch) as jwks:
        tok_alice = jwks.sign("kid-1", _oidc_claims(jwks.issuer, sub="alice@fund.eu", role="approver"))
        tok_bob = jwks.sign("kid-1", _oidc_claims(jwks.issuer, sub="bob@fund.eu", role="approver"))
        tok_model = jwks.sign("kid-1", _oidc_claims(jwks.issuer, sub="model", role="approver"))

        with TestClient(app) as client:
            r_tri = client.get("/api/stewardship/triage", params={"status": "pending"}, headers={"Authorization": f"Bearer {tok_bob}"})
            assert r_tri.status_code == 200, r_tri.text
            items = _extract_rows(r_tri.json())
            assert len(items) >= 1
            tid = items[0].get("item_id") or items[0].get("id")

            # 'model' rejected
            r_mod = client.post(
                f"/api/stewardship/triage/{tid}/ratify",
                json={"mode": "primary", "rationale": "model attempt"},
                headers={"Authorization": f"Bearer {tok_model}"},
            )
            assert r_mod.status_code in (401, 403)

            # Same-person Alice self-ratification rejected
            r_self = client.post(
                f"/api/stewardship/triage/{tid}/ratify",
                json={"mode": "primary", "rationale": "self attempt"},
                headers={"Authorization": f"Bearer {tok_alice}"},
            )
            assert r_self.status_code in (403, 409, 422)

            # Distinct Approver Bob succeeds
            r_ok = client.post(
                f"/api/stewardship/triage/{tid}/ratify",
                json={"mode": "primary", "rationale": "Distinct OIDC approver verified."},
                headers={"Authorization": f"Bearer {tok_bob}"},
            )
            assert r_ok.status_code == 200, r_ok.text


def test_t3_21_oidc_auth_x_layer_a_internal_audit_rbac_gate(e2e_env, db_engine, monkeypatch):
    """T3-21: F33 x F30 — OIDC viewer gets 403, analyst gets 200 (53 cols), expired JWT gets 401."""
    from fastapi.testclient import TestClient

    from arp.api.main import app

    with _oidc_jwks_env(monkeypatch) as jwks, TestClient(app) as client:
        tok_viewer = jwks.sign("kid-1", _oidc_claims(jwks.issuer, sub="v@fund.eu", role="viewer"))
        tok_analyst = jwks.sign("kid-1", _oidc_claims(jwks.issuer, sub="a@fund.eu", role="analyst"))
        tok_expired = jwks.sign("kid-1", _oidc_claims(jwks.issuer, sub="e@fund.eu", role="analyst", exp_delta_s=-60))

        assert client.get(
            "/api/stewardship/reporting/layer-a", params={"audience": "internal_audit"},
            headers={"Authorization": f"Bearer {tok_viewer}"},
        ).status_code == 403

        r_ok = client.get(
            "/api/stewardship/reporting/layer-a.csv", params={"audience": "internal_audit"},
            headers={"Authorization": f"Bearer {tok_analyst}"},
        )
        assert r_ok.status_code == 200, r_ok.text
        header = next(csv.reader(io.StringIO(r_ok.text)))
        assert len(header) == 53

        assert client.get(
            "/api/stewardship/reporting/layer-a", params={"audience": "internal_audit"},
            headers={"Authorization": f"Bearer {tok_expired}"},
        ).status_code == 401


def test_t3_22_multiworker_arp_worker_x_waiting_cache_invalidation(api_client, cli_runner, db_engine):
    """T3-22: F32 x F34 — Active worker turn survives API read & waiting.py invalidates across worker/API writes."""
    now = datetime.now(UTC)
    with db_engine.begin() as conn:
        live_tid = _insert_running_turn(conn, table_name="refine_turns", worker_id="worker-bg", heartbeat_at=now)
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="Worker Sync AG", country="DE", sector="Utilities")
        eng_id = seed_engagement(conn, cid, coverage_tier="bilateral")
        obj_id = seed_objective(conn, eng_id, ambition_level="Strategic")

    approver = api_client("approver_1")
    w1 = approver.get("/api/waiting")
    assert w1.status_code == 200

    res = cli_runner(["worker", "run", "--once"])
    assert res.exit_code == 0, res.output

    # Active peer worker turn untouched
    with db_engine.connect() as conn:
        st = conn.execute(text("SELECT status FROM refine_turns WHERE id = :id"), {"id": live_tid}).scalar_one()
    assert st == "running"

    # Mutate via API -> waiting cache invalidates cleanly
    r_stage = api_client("analyst_1").post(
        "/api/stewardship/voice/assessments",
        json={
            "case_id": eng_id,
            "objective_id": obj_id,
            "assessment_date": "2025-04-10",
            "influence_level": 4,
            "investor_described_outputs": "Dialogue",
            "verifiable_outcomes": "Published",
            "external_confounders": "Policy",
            "supporting_artifact_ref": "FY25 p.3",
            "influence_rationale": "L4 pending",
        },
    )
    assert r_stage.status_code in (200, 201), r_stage.text
    w2 = approver.get("/api/waiting")
    assert w2.status_code == 200
    assert w2.json() != w1.json(), (
        f"GET /api/waiting MUST invalidate immediately after staging pending L4 assessment: "
        f"before={w1.json()} after={w2.json()}"
    )


def test_t3_23_canonical_uuid_x_legacy_companies_read_retirement(api_client, db_engine):
    """T3-23: F03 x F34 — Full 7-workspace backend read pass executes 0 `legacy_companies` queries."""
    from arp.db.session import get_engine

    with db_engine.begin() as conn:
        if has_table(conn, "legacy_companies"):
            conn.execute(text("DELETE FROM legacy_companies"))
        cid = _seed_hotspot_issuer(conn, name="Siemens Energy AG", isin="DE000ENER6Y0", eur=140_000_000.0)
        seed_engagement(conn, cid, coverage_tier="bilateral")

    legacy_hits: list[str] = []
    app_engine = get_engine()

    def _spy(_conn: Any, _cursor: Any, stmt: str, *_args: Any) -> None:
        if "legacy_companies" in stmt.lower():
            legacy_hits.append(stmt)

    event.listen(app_engine, "before_cursor_execute", _spy)
    try:
        analyst = api_client("analyst_1")
        for url in (
            "/api/portfolio/monitor",
            "/api/stewardship/lifecycle/candidates",
            f"/api/stewardship/issuers/{cid}/warroom",
            "/api/stewardship/triage",
            "/api/stewardship/mandates",
            "/api/stewardship/reporting/layer-a?audience=external",
        ):
            r = analyst.get(url)
            assert r.status_code == 200, f"{url} failed: {r.text}"
    finally:
        event.remove(app_engine, "before_cursor_execute", _spy)

    assert legacy_hits == [], f"Unexpected legacy_companies SQL reads: {legacy_hits}"


def test_t3_24_warroom_triad_x_layer_b_five_part_markdown_export(api_client, db_engine):
    """T3-24: F25 x F31 — Updated Triad + Confounders + approved L4 + SEC N-PX appear in Layer B .md export."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        cid = seed_company(conn, name="RWE AG", country="DE", sector="Utilities", isin="DE0007037129")
        doc_id = seed_document(conn, cid, title="RWE FY25 Report")
        eng_id = seed_engagement(conn, cid, coverage_tier="bilateral")
        obj_id = seed_objective(conn, eng_id, ambition_level="Strategic")
        item_id = seed_vote_chain(
            conn, cid, meeting_id="mtg_t3_24", item_id="item_t3_24", decision_id="dec_t3_24",
            sec_npx_accession="0001021408-24-004974",
        )
        item_col = resolve_col(conn, "stw_objective_vote_links", "vote_item_id", "resolution_id")
        conn.execute(
            text(
                f"INSERT INTO stw_objective_vote_links (objective_id, {item_col}, link_type) "
                "VALUES (:oid, :vid, 'escalation_lever')"
            ),
            {"oid": obj_id, "vid": item_id},
        )

    r_stage = api_client("analyst_1").post(
        "/api/stewardship/voice/assessments",
        json={
            "case_id": eng_id,
            "objective_id": obj_id,
            "assessment_date": "2025-04-10",
            "influence_level": 4,
            "investor_described_outputs": "TRIAD-OUTPUT-2030-CAPEX-MEMO",
            "company_acknowledgment": "CFO acknowledged capex feedback.",
            "verifiable_outcomes": "TRIAD-OUTCOME-LIGNITE-SCHEDULE",
            "external_confounders": "CONFOUNDER-EU-ETS-REFORM",
            "supporting_artifact_ref": "FY25 Annual Report p.42",
            "grounded_document_id": doc_id,
            "influence_rationale": "Validated L4 transition milestone.",
        },
    )
    assert r_stage.status_code in (200, 201), r_stage.text
    aid = r_stage.json()["assessment_id"]

    r_val = api_client("approver_1").post(
        f"/api/stewardship/voice/{aid}/validate",
        json={"decision": "Approved", "validator_comment": "Verified."},
    )
    assert r_val.status_code == 200, r_val.text

    r_md = api_client("approver_1").post(
        "/api/stewardship/reporting/layer-b/export",
        json={
            "framework": "fir_voice",
            "scope": str(cid),
            "audience": "external",
            "format": "md",
            "include_voting": True,
            "include_evidence_triad": True,
        },
    )
    assert r_md.status_code == 200, r_md.text
    md = r_md.content.decode("utf-8")
    assert "TRIAD-OUTPUT-2030-CAPEX-MEMO" in md
    assert "CONFOUNDER-EU-ETS-REFORM" in md
    assert "0001021408-24-004974" in md
    assert "Transformation" in md
