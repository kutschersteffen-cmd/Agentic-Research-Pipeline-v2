"""Formal invariant, FSM, Chinese-wall, and end-to-end API seam tests for StewardOS."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from stewardos.api.main import create_app
from stewardos.core.errors import InvalidStateTransitionError
from stewardos.core.types import (
    EngagementStage,
    RecommendationStatus,
    ResolutionCategory,
    VoteDirection,
)
from stewardos.domains.engagement.fsm import validate_engagement_transition
from stewardos.domains.ontology.shock_engine import (
    EdgeRecord,
    IssuerLinkRecord,
    propagate_shock,
)
from stewardos.domains.proxy_beacon.fsm import validate_recommendation_transition
from stewardos.domains.proxy_beacon.policy_engine import PolicyInput, evaluate_house_policy
from stewardos.runtime.container import wire


@pytest.fixture()
def client(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'test_stewardos.db'}"
    ctr = wire(database_url=db_url, auto_create_and_seed=True)
    app = create_app(container=ctr)
    return TestClient(app)


# ---------------------------------------------------------------------------
# 1. Shock Propagation Formal Invariants (Cycles, Diamonds, Bounds)
# ---------------------------------------------------------------------------


def test_shock_propagation_cycle_safety_and_diamond_dedup():
    # Cycle: A -> B -> A, plus Diamond: A -> B -> D and A -> C -> D
    edges = [
        EdgeRecord("A", "B", "SUPPLIES_TO", 0.8),
        EdgeRecord("B", "A", "SUPPLIES_TO", 0.9),  # cycle back to origin
        EdgeRecord("A", "C", "SUPPLIES_TO", 0.5),
        EdgeRecord("B", "D", "SUPPLIES_TO", 0.5),  # attenuation 0.4
        EdgeRecord("C", "D", "SUPPLIES_TO", 0.6),  # attenuation 0.3
    ]
    links = [
        IssuerLinkRecord("ISS1", "D", "PRIMARY_PRODUCER", 1.0, "ANALYST_VERIFIED"),
        IssuerLinkRecord("ISS2", "B", "SUPPLIER", 0.9, "ANALYST_VERIFIED"),
        IssuerLinkRecord("ISS2", "D", "OFFTAKER", 0.9, "ANALYST_VERIFIED"),
    ]
    aum = {"ISS1": 100_000_000.0, "ISS2": 50_000_000.0}

    results = propagate_shock("A", edges, links, aum, max_hops=4)
    by_id = {r.issuer_id: r for r in results}

    # Diamond deduplication: D uses max(0.4, 0.3) = 0.4, NOT 0.4 + 0.3 = 0.7
    assert by_id["ISS1"].effective_exposure_factor == pytest.approx(0.4)
    assert by_id["ISS1"].risk_weighted_aum_usd == pytest.approx(40_000_000.0)

    # Bounded exposure invariant: never exceeds 1.0 (100% of AUM)
    assert by_id["ISS2"].effective_exposure_factor <= 1.0
    assert by_id["ISS2"].risk_weighted_aum_usd <= aum["ISS2"]

    # Cycle-free path invariant: no returned ShockPath may revisit a node (kills M01)
    for res in results:
        for path in res.contributing_paths:
            assert len(path.node_ids) == len(set(path.node_ids))


# ---------------------------------------------------------------------------
# 2. Executable House Policy & FSM Invariants
# ---------------------------------------------------------------------------


def test_house_policy_rules_deterministic():
    # HP-001 Overboarding + HP-003 Stalled Engagement -> AGAINST management
    d1 = evaluate_house_policy(
        PolicyInput(
            category=ResolutionCategory.DIRECTOR_ELECTION,
            proponent="MANAGEMENT",
            facts={"director_public_boards": 5, "board_independence_pct": 85.0},
            stalled_engagement_days=210,
            engagement_escalation_triggered=True,
        )
    )
    assert d1.recommended_direction == VoteDirection.AGAINST
    assert "HP-001_DIRECTOR_OVERBOARDING" in d1.triggered_rule_ids
    assert "HP-003_STALLED_ENGAGEMENT_ESCALATION" in d1.triggered_rule_ids

    # HP-006 Shareholder climate proposal supported when transition score < 50
    d2 = evaluate_house_policy(
        PolicyInput(
            category=ResolutionCategory.CLIMATE_TRANSITION,
            proponent="SHAREHOLDER",
            facts={"transition_plan_score": 36.0},
        )
    )
    assert d2.recommended_direction == VoteDirection.FOR
    assert "HP-006_CLIMATE_PROPOSAL_SUPPORT" in d2.triggered_rule_ids


def test_fsm_rejects_illegal_transitions():
    with pytest.raises(InvalidStateTransitionError):
        validate_engagement_transition(
            EngagementStage.STAGE_1_OBJECTIVE_SET,
            EngagementStage.STAGE_4_DEMONSTRATED_OUTCOME,
        )
    with pytest.raises(InvalidStateTransitionError):
        validate_recommendation_transition(
            RecommendationStatus.APPROVED_RECOMMENDATION,
            RecommendationStatus.OVERRIDE_REQUESTED,
        )


# ---------------------------------------------------------------------------
# 3. End-to-End API, Chinese Walls, Zero Silent Execution & Audit Spine
# ---------------------------------------------------------------------------


def test_seeded_dataset_and_company360(client: TestClient):
    issuers = client.get("/v1/ontology/issuers").json()
    assert len(issuers) == 16

    meetings = client.get("/v1/proxy/meetings").json()
    assert len(meetings) == 32  # 16 FY2026 + 16 FY2025 historical
    assert sum(len(m["resolutions"]) for m in meetings) == 96

    engagements = client.get("/v1/engagements").json()
    assert len(engagements) == 12

    xom = next(i for i in issuers if i["ticker"] == "XOM")
    dossier = client.get(f"/v1/company360/{xom['id']}").json()
    assert dossier["issuer"]["ticker"] == "XOM"
    assert len(dossier["holdings"]) == 2
    assert len(dossier["kpis"]["series"]["carbon_intensity_tco2e_per_musd"]) == 3
    # Public analyst never sees PRIVATE_CREDIT chunks
    assert all(c["access_scope"] == "PUBLIC_STEWARDSHIP" for c in dossier["research_context"])


def test_chinese_wall_and_citation_verifier(client: TestClient):
    issuers = client.get("/v1/ontology/issuers").json()
    xom_id = next(i["id"] for i in issuers if i["ticker"] == "XOM")

    # Compliance sees PRIVATE_CREDIT chunks; agent & analyst do not
    comp_chunks = client.post(
        "/v1/context/search",
        json={"query": "PRIVATE CREDIT", "issuer_id": xom_id},
        headers={"X-StewardOS-Actor": "compliance"},
    ).json()
    priv_chunks = [c for c in comp_chunks if c["access_scope"] == "PRIVATE_CREDIT"]
    assert len(priv_chunks) == 1

    agent_chunks = client.post(
        "/v1/context/search",
        json={"query": "PRIVATE CREDIT", "issuer_id": xom_id},
        headers={"X-StewardOS-Actor": "agent"},
    ).json()
    assert all(c["access_scope"] == "PUBLIC_STEWARDSHIP" for c in agent_chunks)

    # Attempting to cite a PRIVATE_CREDIT chunk in a PUBLIC_STEWARDSHIP staged action fails verifier
    leak_resp = client.post(
        "/v1/staged-actions",
        json={
            "action_type": "AGM_BRIEFING",
            "issuer_id": xom_id,
            "audience_scope": "PUBLIC_STEWARDSHIP",
            "payload": {"summary": "Leaked memo"},
            "cited_chunk_ids": [priv_chunks[0]["chunk_id"]],
        },
        headers={"X-StewardOS-Actor": "agent"},
    ).json()
    assert leak_resp["status"] == "VERIFICATION_FAILED"
    assert any("CHINESE_WALL_LEAK" in n for n in leak_resp["verification_notes"])

    # Hallucinated citation ID fails verifier
    halluc_resp = client.post(
        "/v1/staged-actions",
        json={
            "action_type": "AGM_BRIEFING",
            "issuer_id": xom_id,
            "audience_scope": "PUBLIC_STEWARDSHIP",
            "payload": {"summary": "Fake cite"},
            "cited_chunk_ids": ["nonexistent-chunk-id"],
        },
        headers={"X-StewardOS-Actor": "agent"},
    ).json()
    assert halluc_resp["status"] == "VERIFICATION_FAILED"
    assert any("HALLUCINATED_CITATION" in n for n in halluc_resp["verification_notes"])

    # Empty citation list fails verifier (kills M14)
    empty_resp = client.post(
        "/v1/staged-actions",
        json={
            "action_type": "AGM_BRIEFING",
            "issuer_id": xom_id,
            "audience_scope": "PUBLIC_STEWARDSHIP",
            "payload": {"summary": "Uncited claim"},
            "cited_chunk_ids": [],
        },
        headers={"X-StewardOS-Actor": "agent"},
    ).json()
    assert empty_resp["status"] == "VERIFICATION_FAILED"
    assert any("MISSING_CITATIONS" in n for n in empty_resp["verification_notes"])


def test_zero_silent_execution_and_recommendation_approval(client: TestClient):
    meetings = client.get("/v1/proxy/meetings").json()
    rec_id = meetings[0]["resolutions"][0]["recommendation"]["recommendation_id"]

    # Agent CANNOT approve a recommendation (403 Forbidden)
    r_agent = client.post(
        f"/v1/kinetic/recommendations/{rec_id}/approve",
        headers={"X-StewardOS-Actor": "agent"},
    )
    assert r_agent.status_code == 403

    # Human analyst approves recommendation (stops at APPROVED_RECOMMENDATION)
    r_human = client.post(
        f"/v1/kinetic/recommendations/{rec_id}/approve",
        headers={"X-StewardOS-Actor": "analyst"},
    )
    assert r_human.status_code == 200
    assert r_human.json()["status"] == "APPROVED_RECOMMENDATION"

    # Immutable audit log recorded the approval with RECOMMENDATION_ONLY mode
    logs = client.get("/v1/audit-log").json()
    assert any(
        log["entity_id"] == rec_id and log["after_state"]["execution_mode"] == "RECOMMENDATION_ONLY"
        for log in logs
    )


def test_engagement_briefing_and_target_selection(client: TestClient):
    targets = client.get("/v1/engagements/target-selection").json()
    assert len(targets) == 16
    assert targets[0]["priority_score"] >= targets[-1]["priority_score"]

    top_id = targets[0]["issuer_id"]
    staged = client.post(
        f"/v1/staged-actions/engagement-briefing/{top_id}",
        headers={"X-StewardOS-Actor": "agent"},
    ).json()
    assert staged["status"] == "READY_FOR_REVIEW"
    assert len(staged["cited_chunk_ids"]) >= 1

    # Agent cannot self-approve
    assert (
        client.post(
            f"/v1/kinetic/staged-actions/{staged['id']}/review",
            json={"decision": "APPROVED"},
            headers={"X-StewardOS-Actor": "agent"},
        ).status_code
        == 403
    )
    # Human analyst approves
    reviewed = client.post(
        f"/v1/kinetic/staged-actions/{staged['id']}/review",
        json={"decision": "APPROVED", "comment": "Verified against 10-K"},
        headers={"X-StewardOS-Actor": "analyst"},
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["status"] == "APPROVED"


def test_hardening_fail_closed_auth_four_eyes_and_scoped_audit_log(client: TestClient):
    # 1. Unknown actor fails closed with 401
    r_bad = client.get("/v1/staged-actions", headers={"X-StewardOS-Actor": "spoofed_admin"})
    assert r_bad.status_code == 401

    # 2. Four-eyes rule: analyst cannot approve their own staged proposal
    issuers = client.get("/v1/ontology/issuers").json()
    xom_id = next(i["id"] for i in issuers if i["ticker"] == "XOM")
    own = client.post(
        f"/v1/staged-actions/engagement-briefing/{xom_id}",
        headers={"X-StewardOS-Actor": "analyst"},
    ).json()
    assert (
        client.post(
            f"/v1/kinetic/staged-actions/{own['id']}/review",
            json={"decision": "APPROVED"},
            headers={"X-StewardOS-Actor": "analyst"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/v1/kinetic/staged-actions/{own['id']}/review",
            json={"decision": "APPROVED"},
            headers={"X-StewardOS-Actor": "head"},
        ).status_code
        == 200
    )

    # 3. PRIVATE_CREDIT audit entries are hidden from public analyst & agent
    comp_chunks = client.post(
        "/v1/context/search",
        json={"query": "PRIVATE CREDIT", "issuer_id": xom_id},
        headers={"X-StewardOS-Actor": "compliance"},
    ).json()
    priv_id = next(c["chunk_id"] for c in comp_chunks if c["access_scope"] == "PRIVATE_CREDIT")

    # Stage as compliance -> review as another private-wall actor? Wait: test direct audit scope filter
    priv_staged = client.post(
        "/v1/staged-actions",
        json={
            "action_type": "AGM_BRIEFING",
            "issuer_id": xom_id,
            "audience_scope": "PRIVATE_CREDIT",
            "payload": {"summary": "Confidential credit wall note"},
            "cited_chunk_ids": [priv_id],
        },
        headers={"X-StewardOS-Actor": "compliance"},
    ).json()
    assert priv_staged["status"] == "READY_FOR_REVIEW"
    # Public analyst cannot see PRIVATE_CREDIT staged actions or PRIVATE_CREDIT audit entries
    analyst_staged = client.get("/v1/staged-actions", headers={"X-StewardOS-Actor": "analyst"}).json()
    assert all(a["audience_scope"] == "PUBLIC_STEWARDSHIP" for a in analyst_staged)
    analyst_logs = client.get("/v1/audit-log", headers={"X-StewardOS-Actor": "analyst"}).json()
    assert all(log["audience_scope"] == "PUBLIC_STEWARDSHIP" for log in analyst_logs)

    # 4. Chunk evidence trace endpoint enforces Chinese wall (403 for public analyst on PRIVATE_CREDIT)
    assert (
        client.get(
            f"/v1/context/chunks/{priv_id}", headers={"X-StewardOS-Actor": "analyst"}
        ).status_code
        == 403
    )
    comp_trace = client.get(
        f"/v1/context/chunks/{priv_id}", headers={"X-StewardOS-Actor": "compliance"}
    )
    assert comp_trace.status_code == 200
    assert comp_trace.json()["chunk"]["chunk_id"] == priv_id
    assert len(comp_trace.json()["document_section"]["paragraphs"]) >= 3
