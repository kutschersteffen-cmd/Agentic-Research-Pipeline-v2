"""Engagement Lifecycle Workbench tests: target filters, outreach, doc co-pilot, KPI tracking."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from stewardos.api.main import create_app
from stewardos.domains.engagement.doc_copilot import extract_commitments_from_notes
from stewardos.runtime.container import wire


@pytest.fixture()
def client(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'test_engagement.db'}"
    ctr = wire(database_url=db_url, auto_create_and_seed=True)
    return TestClient(create_app(container=ctr))


def test_post_call_commitment_extractor():
    notes = (
        "Introductory remarks on Q3 earnings. "
        "CFO agreed to publish audited capex breakdown in Q4 2026 and committed "
        "to raise transition plan score to >= 65 by 2027. "
        "Head of Sustainability will reduce carbon intensity below 250 by 2028."
    )
    extracted = extract_commitments_from_notes(notes)
    assert len(extracted) == 2
    assert extracted[0].company_owner == "CFO"
    assert extracted[0].due_date == "2026-12-31"
    assert extracted[0].linked_kpi_code == "transition_plan_score"
    assert extracted[0].target_value == pytest.approx(65.0)
    assert extracted[1].company_owner == "Head of Sustainability"
    assert extracted[1].linked_kpi_code == "carbon_intensity_tco2e_per_musd"
    assert extracted[1].target_value == pytest.approx(250.0)


def test_engagement_workbench_end_to_end(client: TestClient):
    # 1. Filtered target selection (only unengaged: 4 never engaged + 2 CLOSED = 6)
    unengaged = client.get("/v1/engagements/target-selection?only_unengaged=true").json()
    assert len(unengaged) == 6
    assert all(not t["has_active_engagement"] for t in unengaged)

    energy_targets = client.get("/v1/engagements/target-selection?sector=Energy").json()
    assert {t["ticker"] for t in energy_targets} == {"XOM", "CVX"}

    # 2. Agent blocked from creating engagement; human analyst succeeds
    target_id = unengaged[0]["issuer_id"]
    payload = {
        "issuer_id": target_id,
        "theme": "Board & Transition Oversight",
        "objective": "Establish annual transition capex disclosure and KPI reporting.",
        "priority_tier": "TIER_2",
    }
    assert (
        client.post(
            "/v1/kinetic/engagements", json=payload, headers={"X-StewardOS-Actor": "agent"}
        ).status_code
        == 403
    )
    created = client.post(
        "/v1/kinetic/engagements", json=payload, headers={"X-StewardOS-Actor": "analyst"}
    )
    assert created.status_code == 200
    eng_id = created.json()["engagement_id"]

    # 3. Stage outreach draft + stage post-call documentation extraction
    outreach = client.post(
        "/v1/staged-actions/outreach-draft",
        json={
            "issuer_id": target_id,
            "interaction_type": "AGM_PRE_DECLARATION",
            "topic": "Board oversight of net-zero transition capex",
        },
        headers={"X-StewardOS-Actor": "agent"},
    ).json()
    assert outreach["status"] == "READY_FOR_REVIEW"
    assert outreach["action_type"] == "ENGAGEMENT_OUTREACH_DRAFT"

    doc_stage = client.post(
        f"/v1/staged-actions/doc-extraction/{eng_id}",
        json={
            "interaction_type": "MANAGEMENT_CALL",
            "counterparties": "CFO, Corporate Secretary",
            "raw_notes": "CFO committed to raise transition plan score to >= 65 by Q4 2027.",
        },
        headers={"X-StewardOS-Actor": "agent"},
    ).json()
    assert doc_stage["status"] == "READY_FOR_REVIEW"
    assert len(doc_stage["payload"]["extracted_commitments"]) == 1

    # 4. Human analyst commits interaction with auto-extracted commitment + KPI series returned
    logged = client.post(
        f"/v1/kinetic/engagements/{eng_id}/interactions",
        json={
            "interaction_type": "MANAGEMENT_CALL",
            "counterparties": "CFO, Corporate Secretary",
            "summary": "CFO committed to raise transition plan score to >= 65 by Q4 2027.",
            "auto_extract_commitments": True,
        },
        headers={"X-StewardOS-Actor": "analyst"},
    )
    assert logged.status_code == 200
    assert len(logged.json()["commitments_created"]) == 1

    engs = client.get(f"/v1/engagements?issuer_id={target_id}").json()
    assert len(engs) == 1
    assert "carbon_intensity_tco2e_per_musd" in engs[0]["kpi_series"]
    assert "STAGE_2_ACKNOWLEDGED" in engs[0]["allowed_next_stages"]


def test_thematic_universe_merge_emissions_coverage_and_gap_briefing(client: TestClient):
    # 1. Financed emissions 60% coverage preview + save
    prev = client.post(
        "/v1/engagements/universes/preview",
        json={"target_financed_emissions_pct": 60.0},
    ).json()
    assert prev["financed_emissions_coverage_pct"] >= 60.0
    assert prev["matched_count"] >= 1

    saved = client.post(
        "/v1/engagements/universes",
        json={
            "name": "60% Financed Emissions Test",
            "description": "Covers >= 60% of portfolio financed emissions.",
            "rules": {"target_financed_emissions_pct": 60.0},
        },
        headers={"X-StewardOS-Actor": "analyst"},
    ).json()
    assert saved["issuer_count"] == prev["matched_count"]

    # 2. Merge saved universes (UNION & INTERSECTION)
    all_unis = client.get("/v1/engagements/universes").json()
    assert len(all_unis) >= 3
    ids = [u["id"] for u in all_unis[:2]]
    merged_u = client.post(
        "/v1/engagements/universes/merge",
        json={"universe_ids": ids, "mode": "UNION"},
    ).json()
    merged_i = client.post(
        "/v1/engagements/universes/merge",
        json={"universe_ids": ids, "mode": "INTERSECTION"},
    ).json()
    assert merged_u["merged_count"] >= merged_i["merged_count"]

    # 3. Portfolio What-If Simulator across FY2025 + FY2026
    sim = client.post(
        "/v1/proxy/simulate-portfolio",
        json={"max_ceo_pay_ratio": 1.8, "min_board_independence_pct": 85.0},
    ).json()
    assert sim["total_resolutions_simulated"] == 96
    assert sim["total_flipped"] > 0

    # 4. Gap-driven engagement briefing & derived outreach
    issuers = client.get("/v1/ontology/issuers").json()
    xom_id = next(i["id"] for i in issuers if i["ticker"] == "XOM")
    gb = client.post(
        f"/v1/engagements/{xom_id}/gap-briefing",
        headers={"X-StewardOS-Actor": "analyst"},
    ).json()
    assert len(gb["briefing"]["performance_gaps"]) >= 2
    assert "Exxon Mobil" in gb["briefing"]["derived_outreach"]["body"]
