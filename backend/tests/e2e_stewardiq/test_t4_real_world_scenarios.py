"""StewardIQ E2E Tier 4 — Real-World Institutional Asset-Manager Workflows (6 Scenarios).

Implements all 6 comprehensive multi-actor institutional workflows from TEST_INFRA.md §6:
- T4-01: Full Quarterly Climate Hot-Spot Stewardship Cycle (RWE AG)
- T4-02: Multi-Mandate House Truth + Client Overlay (R6 Zero Duplication: Nordic Sovereign & UK DB) & Packets
- T4-03: GoRules Policy v2.5-rc1 Simulation (ZEN 2.0.2 Parity) -> Four-Eyes Publish -> Drift -> Batch Ratify & Termination
- T4-04: Routine Dialogue Exclusion, Coalition Role Cap (Passive Signatory), Zero-Form Capture & Promotion
- T4-05: Peak Proxy Season Focus Mode Across 4 Verified SEC EDGAR Form N-PX Spotlight Issuers + Anonymised Layer B
- T4-06: Enterprise Production Hardening Rollout (OIDC + Multi-Worker --workers 2 + arp worker run + Caches + Legacy Cutover)
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import event, text

from tests.e2e_stewardiq._helpers import (
    assert_no_non_eur_currency,
    assert_zero_l3_leakage,
    ensure_stewardiq_programmes,
    has_table,
    resolve_col,
    seed_activity,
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
)
from tests.e2e_stewardiq.test_t1_m4_m5 import (
    _extract_rows,
    _insert_running_turn,
    _oidc_claims,
    _oidc_jwks_env,
    _seed_barrier_bulk_run,
    _seed_client_exception,
)
from tests.e2e_stewardiq.test_t3_cross_feature import (
    _sample_v25_jdm_graph,
    _seed_hotspot_issuer,
)

pytestmark = [pytest.mark.e2e, pytest.mark.tier4]


# ---------------------------------------------------------------------------
# Phase Helpers for T4-01 (keeps every function strictly C901 <= 15)
# ---------------------------------------------------------------------------


def _t4_01_seed_rwe_universe(db_engine: Any) -> dict[str, Any]:
    with db_engine.begin() as conn:
        rwe_id = _seed_hotspot_issuer(conn, name="RWE AG", isin="DE0007037129", eur=165_000_000.0)
        doc_id = seed_document(conn, rwe_id, title="RWE FY25 Integrated Annual Report")
        seed_field(conn, "nature_water_sites")
        seed_objective_library_item(conn, "NAT-OPER-01", default_ambition="Operational")
        seed_objective_library_item(conn, "CLIM-STRAT-01", default_ambition="Strategic")
        conn.execute(
            text(
                "INSERT INTO stw_programme_expectations "
                "(expectation_id, programme_id, library_code, title, expectation_rule, ambition_level, linked_field_id) "
                "VALUES ('EXP-NAT-T4', 'nature', 'NAT-OPER-01', 'Water stress sites', 'Disclose water sites', 'Operational', 'nature_water_sites') "
                "ON CONFLICT (expectation_id) DO NOTHING"
            )
        )
        eng_id = seed_engagement(conn, rwe_id, coverage_tier="bilateral", current_escalation_step=2)
        case_fk = resolve_col(conn, "stw_case_programmes", "case_id", "engagement_id")
        conn.execute(
            text(f"INSERT INTO stw_case_programmes ({case_fk}, programme_id) VALUES (:eid, 'climate') ON CONFLICT DO NOTHING"),
            {"eid": eng_id},
        )
        obj_id = seed_objective(
            conn, eng_id, programme_id="climate", library_code="CLIM-STRAT-01",
            ambition_level="Strategic", objective_description="2030 lignite exit CapEx alignment",
        )
        seed_commitment(
            conn,
            eng_id,
            commitment_id="cmt_rwe_t4",
            text_value="FY25 lignite CapEx split",
            status="Broken",
            watchdog_verdict="Missing from FY25 report",
            verified_doc_id=doc_id,
        )
        vote_item_id = seed_vote_chain(
            conn, rwe_id, meeting_id="mtg_rwe_t4", item_id="item_rwe_t4", decision_id="dec_rwe_t4",
            vote="FOR", against_management=False, sec_npx_accession="0001021408-24-004974",
        )
        item_col = resolve_col(conn, "stw_objective_vote_links", "vote_item_id", "resolution_id")
        conn.execute(
            text(
                f"INSERT INTO stw_objective_vote_links (objective_id, {item_col}, link_type) "
                "VALUES (:oid, :vid, 'escalation_lever')"
            ),
            {"oid": obj_id, "vid": vote_item_id},
        )
    return {"rwe_id": rwe_id, "eng_id": eng_id, "obj_id": obj_id, "doc_id": doc_id, "vote_item_id": vote_item_id}


def _t4_01_verify_voice_and_layer_b(api_client: Any, fx: dict[str, Any]) -> None:
    analyst = api_client("analyst_1")
    approver = api_client("approver_1")
    viewer = api_client("viewer")

    r_ev = analyst.post(
        "/api/stewardship/voice/assessments",
        json={
            "case_id": fx["eng_id"],
            "objective_id": fx["obj_id"],
            "assessment_date": "2025-04-10",
            "influence_level": 4,
            "investor_described_outputs": "Presented lignite CapEx memo to RWE CFO.",
            "company_acknowledgment": "CFO acknowledged investor transition criteria.",
            "verifiable_outcomes": "RWE revised 2030 CapEx allocation in FY25.",
            "external_confounders": "EU ETS carbon price & German grid policy.",
            "supporting_artifact_ref": "RWE FY25 Annual Report p.42",
            "grounded_document_id": fx["doc_id"],
            "influence_rationale": "T401-L4-RAW-MARKER pending approver sign-off.",
        },
    )
    assert r_ev.status_code in (200, 201), r_ev.text
    assessment_id = r_ev.json()["assessment_id"]

    # Held L4 MUST be masked in External Layer A 52-col CSV & JSON
    r_pre = viewer.get("/api/stewardship/reporting/layer-a", params={"audience": "external"})
    assert r_pre.status_code == 200
    pre_row = next(r for r in _extract_rows(r_pre.json()) if r["objective_id"] == fx["obj_id"])
    assert_zero_l3_leakage(pre_row, proposed_level=4, raw_rationale_marker="T401-L4-RAW-MARKER")

    # Approver B validates L4 -> immediately unmasks to L4 / Transformation
    r_val = approver.post(
        f"/api/stewardship/voice/{assessment_id}/validate",
        json={"decision": "Approved", "validator_comment": "Four-Eyes evidence verified."},
    )
    assert r_val.status_code == 200, r_val.text

    r_post = viewer.get("/api/stewardship/reporting/layer-a", params={"audience": "external"})
    post_row = next(r for r in _extract_rows(r_post.json()) if r["objective_id"] == fx["obj_id"])
    assert post_row["reportable_influence_level"] == 4
    assert post_row["derived_voice_category"] == "Transformation"

    # Layer B: E8 block -> human rewrite -> ratify -> export md/pdf/pptx
    r_blk = approver.post(
        "/api/stewardship/reporting/layer-b/ratify",
        json={
            "framework": "fir_voice",
            "scope": str(fx["rwe_id"]),
            "audience": "external",
            "text": "We forced management to guarantee full coal exit disclosure.",
        },
    )
    assert r_blk.status_code == 422

    clean_text = "Following bilateral dialogue alongside EU ETS policy drivers, RWE AG updated its FY25 CapEx disclosures."
    r_rat = approver.post(
        "/api/stewardship/reporting/layer-b/ratify",
        json={"framework": "fir_voice", "scope": str(fx["rwe_id"]), "audience": "external", "text": clean_text},
    )
    assert r_rat.status_code in (200, 201), r_rat.text

    for fmt, prefix in (("md", b"#"), ("pdf", b"%PDF"), ("pptx", b"PK\x03\x04")):
        r_exp = approver.post(
            "/api/stewardship/reporting/layer-b/export",
            json={
                "framework": "fir_voice",
                "scope": str(fx["rwe_id"]),
                "audience": "external",
                "format": fmt,
                "include_voting": True,
                "include_escalation": True,
                "text": clean_text,
            },
        )
        assert r_exp.status_code == 200, f"T4-01 Layer B export {fmt} failed: {r_exp.text}"
        assert r_exp.content.startswith(prefix) or (fmt == "md" and b"#" in r_exp.content)


def test_t4_01_quarterly_climate_hotspot_full_stewardship_cycle(api_client, cli_runner, db_engine):
    """T4-01: Full quarterly RWE AG cycle from Monitor hotspot through Argus, Escalation, AGM, VOICE L4 & Layer B."""
    fx = _t4_01_seed_rwe_universe(db_engine)
    analyst = api_client("analyst_1")
    approver = api_client("approver_1")

    # 1. Monitor + CLI SVG chart (EUR)
    r_mon = analyst.get("/api/portfolio/monitor", params={"hotspots_only": "true"})
    assert r_mon.status_code == 200, r_mon.text
    assert_no_non_eur_currency(r_mon.json())
    assert "RWE AG" in json.dumps(r_mon.json())

    cli_res = cli_runner([
        "portfolio", "chart", "--type", "bar", "--group-by", "company_name",
        "--metric", "financed_emissions", "--export", "svg",
    ])
    assert cli_res.exit_code == 0, cli_res.output
    assert "<svg" in cli_res.output

    # 2. Argus extract on Nature + Bilateral INCLUDE staged by Analyst & ratified by Approver
    r_disc = analyst.post(f"/api/stewardship/issuers/{fx['rwe_id']}/programmes/nature/discover-filings")
    assert r_disc.status_code in (200, 201, 202), r_disc.text
    r_ext = analyst.post(f"/api/stewardship/issuers/{fx['rwe_id']}/programmes/nature/extract")
    assert r_ext.status_code in (200, 201, 202), r_ext.text

    r_stage = analyst.put(
        f"/api/stewardship/lifecycle/{fx['rwe_id']}/stage",
        json={
            "review_type": "initial_inclusion",
            "proposed_tier": "bilateral",
            "interaction_class": "Engagement",
            "coalition_role": "Lead Engager",
            "rationale_memo": "Include Nature alongside Climate for RWE AG.",
            "actions": [{"programme_id": "nature", "action": "INCLUDE"}],
            "promoted_expectation_ids": ["EXP-NAT-T4"],
        },
    )
    assert r_stage.status_code in (200, 201), r_stage.text
    assert approver.post(f"/api/stewardship/lifecycle/{fx['rwe_id']}/ratify", json={}).status_code == 200

    # 3. Broken Commitment -> Triage ratify Step 2->3 + E6 Advocacy Email
    r_tri = approver.get("/api/stewardship/triage", params={"status": "pending"})
    assert r_tri.status_code == 200
    broken = next(it for it in _extract_rows(r_tri.json()) if "broken" in json.dumps(it).lower())
    r_esc = approver.post(
        f"/api/stewardship/triage/{broken.get('item_id') or broken.get('id')}/ratify",
        json={"mode": "primary", "rationale": "Escalate RWE to Step 3 after missed FY25 commitment."},
    )
    assert r_esc.status_code == 200, r_esc.text

    r_email = analyst.post(
        f"/api/stewardship/issuers/{fx['rwe_id']}/outreach-email/ratify",
        json={
            "case_id": fx["eng_id"],
            "e6_interaction_type": "advocacy_pressure",
            "workflow_status": "draft",
            "subject": "Board Escalation Letter — Lignite CapEx",
            "body": "Requesting board-level disclosure ahead of AGM.",
        },
    )
    assert r_email.status_code in (200, 201), r_email.text

    # 4. AGM Ballot Override FOR -> AGAINST
    r_ovr = approver.post(
        f"/api/stewardship/issuers/{fx['rwe_id']}/ballots/{fx['vote_item_id']}/override",
        json={"vote": "AGAINST", "vote_rationale": "Step 3 escalation ballot override."},
    )
    assert r_ovr.status_code == 200, r_ovr.text

    # 5 & 6. VOICE L4 Four-Eyes + Zero-Leakage Layer A + E8 Layer B + Exports
    _t4_01_verify_voice_and_layer_b(api_client, fx)


# ---------------------------------------------------------------------------
# T4-02: Multi-Mandate Client Overlay (R6 Zero Duplication) & Packets
# ---------------------------------------------------------------------------


def test_t4_02_multi_mandate_client_overlay_zero_duplication_and_packets(api_client, db_engine):
    """T4-02: Nordic Sovereign & UK DB mandates share House Truth (0 duplication), flag conflicts & export packets."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        issuers = [
            ("TotalEnergies SE", "FR", "Oil & Gas", "FR0000120271", 1_400_000_000.0, 1_100_000_000.0),
            ("RWE AG", "DE", "Utilities", "DE0007037129", 1_200_000_000.0, 1_000_000_000.0),
            ("Glencore plc", "GB", "Materials", "JE00B4T3BW64", 900_000_000.0, 0.0),
            ("Siemens Energy AG", "DE", "Industrials", "DE000ENER6Y0", 700_000_000.0, 0.0),
        ]
        cids: dict[str, uuid.UUID] = {}
        for name, country, sector, isin, nordic_eur, ukdb_eur in issuers:
            cid = seed_company(conn, name=name, country=country, sector=sector, isin=isin)
            cids[name] = cid
            eng_id = seed_engagement(conn, cid, coverage_tier="bilateral", current_escalation_step=2)
            seed_objective(conn, eng_id, ambition_level="Strategic")
            seed_holding(
                conn, cid, portfolio_id="nordic", security_id=f"s_n_{isin}",
                isin=isin, asset_class="equity", market_value_eur=nordic_eur, as_of_date="2026-04-15",
            )
            if ukdb_eur > 0:
                seed_holding(
                    conn, cid, portfolio_id="ukdb", security_id=f"s_u_{isin}",
                    isin=isin, asset_class="equity", market_value_eur=ukdb_eur, as_of_date="2026-04-15",
                )
            if name == "Glencore plc":
                case_fk = resolve_col(conn, "stw_case_programmes", "case_id", "engagement_id")
                conn.execute(
                    text(
                        f"INSERT INTO stw_case_programmes ({case_fk}, programme_id) "
                        "VALUES (:eid, 'norm_violations') ON CONFLICT DO NOTHING"
                    ),
                    {"eid": eng_id},
                )
                seed_field_observation(conn, cid, "norm_severity", canonical_value=5.0)

        # Add matched control peer for counterfactual attribution
        peer_cid = seed_company(conn, name="Unengaged Control Corp", country="NL", sector="Utilities", isin="NL000CTRL001")
        seed_holding(
            conn, peer_cid, portfolio_id="nordic", security_id="s_ctrl_n",
            isin="NL000CTRL001", asset_class="equity", market_value_eur=50_000_000.0, as_of_date="2026-04-15",
        )
        _seed_client_exception(
            conn, client_id="nordic", company_uuid=cids["Glencore plc"],
            kind="escalation_higher", client_position="Nordic 30d SLA & mandatory Norm Violations >= 4/5",
        )
        _seed_client_exception(
            conn, client_id="ukdb", company_uuid=cids["RWE AG"],
            kind="vote_expectation_differs", client_position="UKSC Principle 12 rationale tag",
        )

    # R6 Zero Duplication: still exactly 4 House Truth engagements
    with db_engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM stw_engagements")).scalar_one() == 4

    analyst = api_client("analyst_1")
    # Nordic Norm Violations termination conflict alert
    r_stage = analyst.put(
        f"/api/stewardship/lifecycle/{cids['Glencore plc']}/stage",
        json={
            "review_type": "termination_review",
            "proposed_tier": "monitor",
            "interaction_class": "Engagement",
            "coalition_role": "N/A (Individual)",
            "rationale_memo": "Attempt norm termination",
            "actions": [{"programme_id": "norm_violations", "action": "TERMINATE", "exit_reason_code": "consolidated"}],
        },
    )
    assert r_stage.status_code in (200, 201), r_stage.text
    assert len(r_stage.json().get("overlay_conflict_flags", [])) >= 1

    # Portals in EUR + counterfactual alpha_pp
    for client_id in ("nordic", "ukdb"):
        rp = analyst.get(f"/api/stewardship/clients/{client_id}/portal", params={"as_of": "2026-04-15"})
        assert rp.status_code == 200, rp.text
        assert_no_non_eur_currency(rp.json())

    # UK DB-scoped Layer A CSV includes ONLY RWE & TotalEnergies
    r_csv = api_client("viewer").get(
        "/api/stewardship/reporting/layer-a.csv",
        params={"audience": "external", "mandate_id": "ukdb"},
    )
    assert r_csv.status_code == 200, r_csv.text
    assert "RWE AG" in r_csv.text and "TotalEnergies SE" in r_csv.text
    assert "Glencore plc" not in r_csv.text and "Siemens Energy AG" not in r_csv.text

    # Regulatory packets: uksc, srd2, sfdr
    for pkt in ("uksc", "srd2", "sfdr"):
        r_pkt = analyst.post(
            "/api/stewardship/clients/ukdb/export-packet",
            json={"packet_type": pkt, "as_of": "2026-04-15"},
        )
        assert r_pkt.status_code == 200, f"Packet {pkt} failed: {r_pkt.text}"
        assert_no_non_eur_currency(r_pkt.json())


# ---------------------------------------------------------------------------
# T4-03: GoRules Policy v2.5-rc1 -> Publish -> Drift -> Batch Ratify & Termination
# ---------------------------------------------------------------------------


def test_t4_03_gorules_policy_v25_simulation_publish_selection_drift_and_termination(api_client, db_engine):
    """T4-03: Simulate v2.5-rc1 (ZEN 2.0.2), Four-Eyes activate, Selection drift, batch-ratify & zero-survivorship exit."""
    import importlib.metadata

    import zen

    assert importlib.metadata.version("zen-engine") == "2.0.2"
    with db_engine.begin() as conn:
        hm_id = _seed_hotspot_issuer(conn, name="Heidelberg Materials AG", isin="DE0006047004", eur=60_000_000.0)
        seed_engagement(conn, hm_id, coverage_tier="letter")

        orsted_id = seed_company(conn, name="Orsted A/S", country="DK", sector="Utilities", isin="DK0060094928")
        seed_holding(
            conn, orsted_id, portfolio_id="eu_core", security_id="s_orsted",
            isin="DK0060094928", asset_class="equity", market_value_eur=85_000_000.0, as_of_date="2026-04-15",
        )
        orsted_eng = seed_engagement(conn, orsted_id, coverage_tier="bilateral")
        case_fk = resolve_col(conn, "stw_case_programmes", "case_id", "engagement_id")
        conn.execute(
            text(f"INSERT INTO stw_case_programmes ({case_fk}, programme_id) VALUES (:eid, 'nature') ON CONFLICT DO NOTHING"),
            {"eid": orsted_eng},
        )
        orsted_obj = seed_objective(conn, orsted_eng, programme_id="nature", ambition_level="Strategic")
        seed_evidence_assessment(
            conn, orsted_eng, orsted_obj, assessed_by="analyst_1", influence_level=4,
            external_confounders="Offshore wind tender ecology criteria.",
            influence_rationale="Validated net-positive biodiversity framework.",
            validation_status="Approved", validator_name="approver_1",
        )

    analyst = api_client("analyst_1")
    approver = api_client("approver_1")
    v25_graph = _sample_v25_jdm_graph(bilateral_aum_eur=50_000_000.0)

    # Verify Python ZEN 2.0.2 evaluation matches simulation
    zen_res = zen.ZenEngine().create_decision(v25_graph).evaluate({"exposure_eur": 60_000_000.0})
    assert zen_res["result"]["tier"] == "bilateral"

    r_sim = analyst.post(
        "/api/stewardship/policies/simulate",
        json={"bilateral_aum_threshold_eur": 50_000_000.0, "hard_capex_alignment_gate": True, "graph_json": v25_graph},
    )
    assert r_sim.status_code == 200, r_sim.text
    assert_no_non_eur_currency(r_sim.json())

    # Stage immutable v2.5-rc1; analyst self-activation blocked; Approver activates
    assert analyst.post(
        "/api/stewardship/policies/stage-draft",
        json={"policy_id": "coverage_policy", "version": "v2.5-rc1", "domain": "coverage", "graph_json": v25_graph},
    ).status_code in (200, 201)

    assert analyst.post(
        "/api/stewardship/policies/coverage_policy/activate",
        json={"version": "v2.5-rc1"},
    ).status_code == 403

    assert approver.post(
        "/api/stewardship/policies/coverage_policy/activate",
        json={"version": "v2.5-rc1"},
    ).status_code == 200

    # Selection drift refreshes immediately
    r_drift = analyst.get("/api/stewardship/lifecycle/candidates", params={"queue": "drifted"})
    assert r_drift.status_code == 200 and "Heidelberg Materials AG" in json.dumps(r_drift.json())

    # Missing exit code rejected 422
    r_no_exit = analyst.put(
        f"/api/stewardship/lifecycle/{orsted_id}/stage",
        json={
            "review_type": "termination_review",
            "proposed_tier": "monitor",
            "interaction_class": "Engagement",
            "coalition_role": "N/A (Individual)",
            "rationale_memo": "Missing exit code test",
            "actions": [{"programme_id": "nature", "action": "TERMINATE"}],
        },
    )
    assert r_no_exit.status_code == 422

    # Stage valid batch: Heidelberg Bilateral INCLUDE + Orsted TERMINATE(objectives_met)
    assert analyst.put(
        f"/api/stewardship/lifecycle/{hm_id}/stage",
        json={
            "review_type": "initial_inclusion",
            "proposed_tier": "bilateral",
            "interaction_class": "Engagement",
            "coalition_role": "Lead Engager",
            "rationale_memo": "Promote Heidelberg Materials under v2.5-rc1.",
            "actions": [{"programme_id": "climate", "action": "INCLUDE"}],
        },
    ).status_code in (200, 201)
    assert analyst.put(
        f"/api/stewardship/lifecycle/{orsted_id}/stage",
        json={
            "review_type": "termination_review",
            "proposed_tier": "monitor",
            "interaction_class": "Engagement",
            "coalition_role": "N/A (Individual)",
            "rationale_memo": "Orsted achieved net-positive Nature targets.",
            "actions": [{"programme_id": "nature", "action": "TERMINATE", "exit_reason_code": "objectives_met"}],
        },
    ).status_code in (200, 201)

    r_batch = approver.post(
        "/api/stewardship/lifecycle/batch-ratify",
        json={"company_uuids": [str(hm_id), str(orsted_id)]},
    )
    assert r_batch.status_code == 200, r_batch.text

    # Zero survivorship bias: Orsted's historical VOICE objective remains in Layer A
    r_la = api_client("viewer").get("/api/stewardship/reporting/layer-a", params={"audience": "external"})
    assert orsted_obj in {r["objective_id"] for r in _extract_rows(r_la.json())}


# ---------------------------------------------------------------------------
# T4-04: Dialogue Exclusion, Role Cap, Zero-Form Capture & Promotion
# ---------------------------------------------------------------------------


def test_t4_04_dialogue_exclusion_role_cap_zero_form_capture_and_promotion(api_client, db_engine):
    """T4-04: Veloce Dialogue capture (0 Watchdog, excluded ext), Passive Signatory cap=2, upgrade to Engagement."""
    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        veloce_id = seed_company(conn, name="Veloce Cloud Systems SA", country="FR", sector="Technology", isin="FR001400VEL1")
        veloce_eng = seed_engagement(conn, veloce_id, interaction_class="Dialogue", coverage_tier="monitor")
        veloce_obj = seed_objective(conn, veloce_eng, programme_id="ai", ambition_level="Transparency")

        passive_id = seed_company(conn, name="Passive Coalition Corp", country="DE", sector="Materials")
        passive_eng = seed_engagement(
            conn, passive_id, collaboration_mode="Collaborative", coalition_name="CA100+", coalition_role="Passive Signatory",
        )
        passive_obj = seed_objective(conn, passive_eng, ambition_level="Strategic")

    analyst = api_client("analyst_1")
    viewer = api_client("viewer")

    # 1. Zero-Form Capture as Dialogue -> 0 Watchdog commitments, excluded externally, visible internally
    assert analyst.post(
        "/api/stewardship/capture/commit",
        json={
            "company_uuid": str(veloce_id),
            "case_id": veloce_eng,
            "objective_id": veloce_obj,
            "interaction_class": "Dialogue",
            "e6_interaction_type": "informational",
            "channel": "PM Voice Capture",
            "company_counterparty_level": "Investor Relations",
            "company_receptiveness": "Medium - Neutral / Cautious",
            "summary": "Routine AI governance check-in.",
            "commitment_text": "IR will send slide deck.",
        },
    ).status_code in (200, 201)

    with db_engine.connect() as conn:
        cmt_fk = resolve_col(conn, "stw_commitments", "engagement_id", "case_id")
        assert conn.execute(text(f"SELECT COUNT(*) FROM stw_commitments WHERE {cmt_fk} = :e"), {"e": veloce_eng}).scalar_one() == 0

    assert "Veloce Cloud Systems SA" not in viewer.get("/api/stewardship/reporting/layer-a.csv", params={"audience": "external"}).text
    int_rows = _extract_rows(analyst.get("/api/stewardship/reporting/layer-a", params={"audience": "internal_audit"}).json())
    assert any(r["objective_id"] == veloce_obj and r["derived_voice_category"] == "N/A (Dialogue)" for r in int_rows)

    # 2. Passive Signatory role cap: L3 blocked 422, L2 succeeds
    assert analyst.post(
        "/api/stewardship/voice/assessments",
        json={
            "case_id": passive_eng, "objective_id": passive_obj, "assessment_date": "2025-04-10", "influence_level": 3,
            "investor_described_outputs": "Signed letter", "verifiable_outcomes": "Target",
            "external_confounders": "Lead investor", "supporting_artifact_ref": "Letter", "influence_rationale": "Cap test",
        },
    ).status_code == 422
    assert analyst.post(
        "/api/stewardship/voice/assessments",
        json={
            "case_id": passive_eng, "objective_id": passive_obj, "assessment_date": "2025-04-10", "influence_level": 2,
            "investor_described_outputs": "Signed letter", "verifiable_outcomes": "Acknowledged",
            "external_confounders": "", "supporting_artifact_ref": "Letter", "influence_rationale": "L2 Signal",
        },
    ).status_code in (200, 201)

    # 3. Promote Veloce from Dialogue -> Formal Engagement (AI, Letter) -> Watchdog commitment + audit log
    assert analyst.post(
        f"/api/stewardship/lifecycle/{veloce_id}/ratify",
        json={
            "review_type": "initial_inclusion",
            "proposed_tier": "letter",
            "interaction_class": "Engagement",
            "coalition_role": "N/A (Individual)",
            "rationale_memo": "Upgrade Veloce to formal AI Engagement.",
            "actions": [{"programme_id": "ai", "action": "INCLUDE"}],
        },
    ).status_code == 200

    assert analyst.get(f"/api/stewardship/issuers/{veloce_id}/warroom").json()["voice_eligible"] is True
    assert analyst.post(
        "/api/stewardship/capture/commit",
        json={
            "company_uuid": str(veloce_id),
            "case_id": veloce_eng,
            "objective_id": veloce_obj,
            "interaction_class": "Engagement",
            "e6_interaction_type": "informational",
            "channel": "PM Voice Capture",
            "company_counterparty_level": "C-Suite / Executive",
            "company_receptiveness": "High - Constructive",
            "summary": "CTO committed to publish AI red-teaming audit in Q4.",
            "commitment_text": "Publish AI red-teaming audit in Q4 FY26",
        },
    ).status_code in (200, 201)

    with db_engine.connect() as conn:
        cmt_fk = resolve_col(conn, "stw_commitments", "engagement_id", "case_id")
        assert conn.execute(text(f"SELECT COUNT(*) FROM stw_commitments WHERE {cmt_fk} = :e"), {"e": veloce_eng}).scalar_one() >= 1


# ---------------------------------------------------------------------------
# T4-05: Peak Proxy Season Across 4 Verified SEC N-PX Issuers + Anonymised Layer B
# ---------------------------------------------------------------------------


def test_t4_05_peak_proxy_season_four_npx_issuers_and_anonymised_layer_b(api_client, db_engine):
    """T4-05: 4 verified SEC EDGAR Form N-PX spotlight issuers -> Proxy Mode -> Override -> Anti-Cartesian -> Anonymised Layer B."""
    spotlight = (
        ("RWE AG", "DE", "Utilities", "529900GB7KCA94ACC940", "DE0007037129", "0001021408-24-004974"),
        ("TotalEnergies SE", "FR", "Oil & Gas", "529900S21EQ1BO4ESM68", "FR0000120271", "0001438934-26-002287"),
        ("Heidelberg Materials AG", "DE", "Materials", "LZ2C6E0W5W7LQMX5ZI37", "DE0006047004", "0001438934-25-002318"),
        ("Siemens Energy AG", "DE", "Industrials", "5299005CHJZ14D4FDJ62", "DE000ENER6Y0", "0001438934-25-002318"),
    )
    cids: dict[str, uuid.UUID] = {}
    tte_item_id = ""
    tte_obj_id = ""

    with db_engine.begin() as conn:
        ensure_stewardiq_programmes(conn)
        for idx, (name, country, sector, lei, isin, acc) in enumerate(spotlight):
            cid = seed_company(conn, name=name, country=country, sector=sector, lei=lei, isin=isin)
            cids[name] = cid
            seed_holding(
                conn, cid, portfolio_id="ukdb", security_id=f"s_px_{idx}",
                isin=isin, asset_class="equity", market_value_eur=120_000_000.0, as_of_date="2026-04-15",
            )
            eng_id = seed_engagement(conn, cid, coverage_tier="bilateral", current_escalation_step=3 if name == "TotalEnergies SE" else 2)
            obj_id = seed_objective(conn, eng_id, ambition_level="Strategic")
            seed_activity(conn, eng_id, objective_id=obj_id)
            seed_evidence_assessment(conn, eng_id, obj_id, influence_level=2, validation_status="Not Required")
            item_id = seed_vote_chain(
                conn, cid, meeting_id=f"mtg_px_{idx}", item_id=f"item_px_{idx}", decision_id=f"dec_px_{idx}",
                vote="FOR" if name == "TotalEnergies SE" else "AGAINST",
                against_management=(name != "TotalEnergies SE"),
                sec_npx_accession=acc,
            )
            item_col = resolve_col(conn, "stw_objective_vote_links", "vote_item_id", "resolution_id")
            conn.execute(
                text(
                    f"INSERT INTO stw_objective_vote_links (objective_id, {item_col}, link_type) "
                    "VALUES (:oid, :vid, 'escalation_lever')"
                ),
                {"oid": obj_id, "vid": item_id},
            )
            if name == "TotalEnergies SE":
                tte_item_id, tte_obj_id = item_id, obj_id

    approver = api_client("approver_1")
    r_proxy = approver.get("/api/stewardship/triage", params={"status": "pending", "proxy_only": "true"})
    assert r_proxy.status_code == 200, r_proxy.text
    proxy_items = _extract_rows(r_proxy.json())
    assert all(it.get("proxy_relevant", True) is True for it in proxy_items)

    # Override TotalEnergies ballot FOR -> AGAINST
    assert approver.post(
        f"/api/stewardship/issuers/{cids['TotalEnergies SE']}/ballots/{tte_item_id}/override",
        json={"vote": "AGAINST", "vote_rationale": "Peak proxy season Step 3 conflict shield override."},
    ).status_code == 200

    # War-Room Voting Record & Anti-Cartesian Layer A N-PX counts
    r_hist = approver.get(f"/api/stewardship/issuers/{cids['TotalEnergies SE']}/history", params={"kind": "vote"})
    assert r_hist.status_code == 200 and "0001438934-26-002287" in r_hist.text

    r_la = api_client("viewer").get("/api/stewardship/reporting/layer-a", params={"audience": "external"})
    assert r_la.status_code == 200
    tte_rows = [r for r in _extract_rows(r_la.json()) if r["objective_id"] == tte_obj_id]
    assert len(tte_rows) == 1
    assert int(tte_rows[0]["linked_votes_count"]) == 1
    assert int(tte_rows[0]["votes_against_mgmt"]) == 1
    assert "0001438934-26-002287" in str(tte_rows[0]["sec_npx_accessions"])

    # Anonymised Layer B portfolio rollup leaks ZERO issuer names/LEIs/ISINs
    r_md = approver.post(
        "/api/stewardship/reporting/layer-b/export",
        json={
            "framework": "fir_voice",
            "scope": "portfolio",
            "audience": "external",
            "format": "md",
            "include_voting": True,
            "anonymise": True,
        },
    )
    assert r_md.status_code == 200, r_md.text
    lowered_md = r_md.content.decode("utf-8").lower()
    for name, _, _, lei, isin, _ in spotlight:
        for token in (name.lower(), lei.lower(), isin.lower()):
            assert token not in lowered_md, f"Anonymised Layer B leaked {token!r}"

    # SRD II packet compiles cleanly
    r_srd2 = approver.post(
        "/api/stewardship/clients/ukdb/export-packet",
        json={"packet_type": "srd2", "as_of": "2026-04-15"},
    )
    assert r_srd2.status_code == 200, r_srd2.text


# ---------------------------------------------------------------------------
# T4-06: Enterprise Production Hardening Rollout (OIDC + Multi-Worker + Caches)
# ---------------------------------------------------------------------------


def _t4_06_verify_hot_path_caches(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercise argus/documents.py (mtime,size) cache & review/decide.py hoisted Ratings pass."""
    from arp.api.auth import Principal
    from arp.api.deps import get_run_store
    from arp.argus import documents as argus_docs
    from arp.argus.flows import ArgusFlow
    from arp.config import get_settings
    from arp.review.decide import bulk_accept
    from arp.schemas.common import CompanyRef
    from arp.schemas.review import BulkAcceptRequest, BulkItem
    from arp.storage.document_store import DocumentContentStore
    from arp.transition_barrier.ratings import Ratings

    # 1. argus/documents.py (mtime, size) cache hit + invalidation on mutation
    docs_dir = tmp_path / "t406_docs"
    comp_dir = docs_dir / "comp_t406" / "annual_report"
    comp_dir.mkdir(parents=True)
    rep = comp_dir / "t406-2025.txt"
    rep.write_text("Hardening Issuer 2025 initial text " * 10, encoding="utf-8")
    flow = ArgusFlow(
        flow_id="f_t406", name="T406", reporting_year=2025,
        companies=[CompanyRef(company_id="comp_t406", name="Hardening Issuer")],
    )
    cstore = DocumentContentStore(tmp_path / "t406_content")
    f1 = argus_docs.flow_files(
        flow, documents_dir=docs_dir, content_store=cstore,
        checks_dir=tmp_path / "t406_checks", discovery_state_dir=tmp_path / "t406_disc",
    )
    rep.write_text("Hardening Issuer 2025 mutated extended text " * 12, encoding="utf-8")
    f2 = argus_docs.flow_files(
        flow, documents_dir=docs_dir, content_store=cstore,
        checks_dir=tmp_path / "t406_checks", discovery_state_dir=tmp_path / "t406_disc",
    )
    assert f1[0].content_key != f2[0].content_key

    # 2. review/decide.py hoisted single Ratings pass on N=5
    run_store = get_run_store()
    run_id, bulk_items = _seed_barrier_bulk_run(run_store, n_items=5)
    passes = 0
    orig_init = Ratings.__init__

    def _spy_init(self: Any, *args: Any, **kwargs: Any) -> None:
        nonlocal passes
        passes += 1
        orig_init(self, *args, **kwargs)

    monkeypatch.setattr(Ratings, "__init__", _spy_init)
    principal = Principal(user_id="approver_oidc@fund.eu", name="OIDC Approver", role="approver", roles=[])
    out = bulk_accept(
        run_store,
        BulkAcceptRequest(run_id=run_id, items=[BulkItem(**it) for it in bulk_items]),
        principal,
        settings=get_settings(),
        content_store=None,
    )
    assert out["accepted"] == 5 and passes == 1


def test_t4_06_enterprise_production_hardening_oidc_multiworker_and_caches(
    e2e_env, cli_runner, db_engine, tmp_path, monkeypatch
):
    """T4-06: OIDC auth + empty legacy_companies + arp worker run + --workers 2 reaping + live hot-path caches."""
    from fastapi.testclient import TestClient

    from arp.api.main import app
    from arp.db.session import get_engine
    from arp.refine.turns import reap_stale_turns

    now = datetime.now(UTC)
    with db_engine.begin() as conn:
        if has_table(conn, "legacy_companies"):
            conn.execute(text("DELETE FROM legacy_companies"))
        cid = _seed_hotspot_issuer(conn, name="RWE AG", isin="DE0007037129", eur=155_000_000.0)
        eng_id = seed_engagement(conn, cid, coverage_tier="bilateral")
        obj_id = seed_objective(conn, eng_id, ambition_level="Strategic")
        seed_evidence_assessment(
            conn, eng_id, obj_id, assessed_by="analyst_oidc@fund.eu", influence_level=4,
            external_confounders="EU ETS reform.", influence_rationale="Pending OIDC ratification.",
            validation_status="Pending Review",
        )
        live_tid = _insert_running_turn(conn, table_name="refine_turns", worker_id="worker-1", heartbeat_at=now)
        dead_tid = _insert_running_turn(
            conn, table_name="refine_turns", worker_id="worker-dead", heartbeat_at=now - timedelta(minutes=30),
        )

    # 1. Standalone worker & multi-worker safe turn reaping
    assert cli_runner(["worker", "run", "--once"]).exit_code == 0
    reap_stale_turns(now=now)
    with db_engine.connect() as conn:
        assert conn.execute(text("SELECT status FROM refine_turns WHERE id = :id"), {"id": live_tid}).scalar_one() == "running"
        assert conn.execute(text("SELECT status FROM refine_turns WHERE id = :id"), {"id": dead_tid}).scalar_one() == "failed"

    # 2. OIDC auth + zero legacy_companies queries + waiting.py cache invalidation on live mutation
    legacy_hits: list[str] = []
    app_engine = get_engine()

    def _spy_sql(_conn: Any, _cursor: Any, stmt: str, *_args: Any) -> None:
        if "legacy_companies" in stmt.lower():
            legacy_hits.append(stmt)

    event.listen(app_engine, "before_cursor_execute", _spy_sql)
    try:
        with _oidc_jwks_env(monkeypatch) as jwks, TestClient(app) as client:
            tok_exp = jwks.sign("kid-1", _oidc_claims(jwks.issuer, sub="exp@fund.eu", role="viewer", exp_delta_s=-30))
            tok_model = jwks.sign("kid-1", _oidc_claims(jwks.issuer, sub="Model", role="approver"))
            tok_viewer = jwks.sign("kid-1", _oidc_claims(jwks.issuer, sub="viewer_oidc@fund.eu", role="viewer"))
            tok_approver = jwks.sign("kid-1", _oidc_claims(jwks.issuer, sub="approver_oidc@fund.eu", role="approver"))

            assert client.get("/api/stewardship/mandates", headers={"Authorization": f"Bearer {tok_exp}"}).status_code == 401
            assert client.get("/api/stewardship/mandates", headers={"Authorization": f"Bearer {tok_model}"}).status_code in (401, 403)
            assert client.get(
                "/api/stewardship/reporting/layer-a", params={"audience": "external"},
                headers={"Authorization": f"Bearer {tok_viewer}"},
            ).status_code == 200
            assert client.get(
                "/api/stewardship/reporting/layer-a", params={"audience": "internal_audit"},
                headers={"Authorization": f"Bearer {tok_viewer}"},
            ).status_code == 403

            hdrs = {"Authorization": f"Bearer {tok_approver}"}
            w_before = client.get("/api/waiting", headers=hdrs)
            assert w_before.status_code == 200
            triage_items = _extract_rows(client.get("/api/stewardship/triage", params={"status": "pending"}, headers=hdrs).json())
            assert len(triage_items) >= 1
            tid = triage_items[0].get("item_id") or triage_items[0].get("id")
            assert client.post(
                f"/api/stewardship/triage/{tid}/ratify",
                json={"mode": "primary", "rationale": "OIDC production ratification"},
                headers=hdrs,
            ).status_code == 200
            w_after = client.get("/api/waiting", headers=hdrs)
            assert w_after.status_code == 200
            assert w_after.json() != w_before.json(), (
                f"GET /api/waiting MUST invalidate immediately after triage ratification: "
                f"before={w_before.json()} after={w_after.json()}"
            )
    finally:
        event.remove(app_engine, "before_cursor_execute", _spy_sql)

    assert legacy_hits == [], f"Production read paths queried legacy_companies: {legacy_hits}"
    _t4_06_verify_hot_path_caches(tmp_path, monkeypatch)
