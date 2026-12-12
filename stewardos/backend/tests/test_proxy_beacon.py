"""ProxyBeacon integration tests: DEF 14A extraction, peer benchmarking, bespoke policy & AGM packs."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from stewardos.api.main import create_app
from stewardos.core.types import ResolutionCategory, VoteDirection
from stewardos.domains.proxy_beacon.extractor import extract_governance_facts_from_text
from stewardos.domains.proxy_beacon.policy_engine import (
    PolicyInput,
    PolicyThresholds,
    evaluate_house_policy,
)
from stewardos.runtime.container import wire


@pytest.fixture()
def client(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'test_proxybeacon.db'}"
    ctr = wire(database_url=db_url, auto_create_and_seed=True)
    return TestClient(create_app(container=ctr))


def test_deterministic_def14a_fact_extractor():
    text = (
        "Exxon Mobil 2026 DEF 14A discloses 84.6% independent directors, "
        "CEO total compensation at 2.9x peer median (prior Say-on-Pay support 91.2%), "
        "auditor tenure 90 years with 18.0% non-audit fees. "
        "The Chief Executive Officer sits on 3 public boards. Transition plan score 36/100."
    )
    facts = extract_governance_facts_from_text(text, source_chunk_id="chunk-123")
    by_code = {f.fact_code: f for f in facts}
    assert by_code["board_independence_pct"].value_numeric == pytest.approx(84.6)
    assert by_code["ceo_pay_vs_peer_ratio"].value_numeric == pytest.approx(2.9)
    assert by_code["prior_say_on_pay_support_pct"].value_numeric == pytest.approx(91.2)
    assert by_code["auditor_tenure_years"].value_numeric == pytest.approx(90.0)
    assert by_code["non_audit_fee_pct"].value_numeric == pytest.approx(18.0)
    assert by_code["director_public_boards"].value_numeric == pytest.approx(3.0)
    assert by_code["is_ceo_director"].value_bool is True
    assert by_code["transition_plan_score"].value_numeric == pytest.approx(36.0)
    assert all(f.source_chunk_id == "chunk-123" and len(f.verbatim_quote) > 10 for f in facts)


def test_bespoke_policy_boundaries_and_ceo_overboarding():
    # HP-001 CEO > 2 boards + HP-002 independence < 50%
    d1 = evaluate_house_policy(
        PolicyInput(
            category=ResolutionCategory.DIRECTOR_ELECTION,
            proponent="MANAGEMENT",
            facts={
                "is_ceo_director": True,
                "director_public_boards": 3,
                "board_independence_pct": 45.0,
            },
        )
    )
    assert d1.recommended_direction == VoteDirection.AGAINST
    assert "HP-001_CEO_OVERBOARDING" in d1.triggered_rule_ids
    assert "HP-002_BOARD_INDEPENDENCE" in d1.triggered_rule_ids

    # HP-004 Say-on-Pay > 2.5x peer median
    d2 = evaluate_house_policy(
        PolicyInput(
            category=ResolutionCategory.SAY_ON_PAY,
            proponent="MANAGEMENT",
            facts={"ceo_pay_vs_peer_ratio": 2.9, "prior_say_on_pay_support_pct": 88.0},
        )
    )
    assert d2.recommended_direction == VoteDirection.AGAINST
    assert "HP-004_SAY_ON_PAY_EXCESSIVE" in d2.triggered_rule_ids

    # Bespoke stricter threshold flips a 2.1x CEO pay ratio to AGAINST when max_ceo_pay_ratio=1.8
    d3 = evaluate_house_policy(
        PolicyInput(
            category=ResolutionCategory.SAY_ON_PAY,
            proponent="MANAGEMENT",
            facts={"ceo_pay_vs_peer_ratio": 2.1, "prior_say_on_pay_support_pct": 92.0},
            thresholds=PolicyThresholds(max_ceo_pay_ratio=1.8),
        )
    )
    assert d3.recommended_direction == VoteDirection.AGAINST
    assert "HP-004_SAY_ON_PAY_EXCESSIVE" in d3.triggered_rule_ids


def test_proxybeacon_endpoints_peer_pack_simulate_and_override_guard(client: TestClient):
    meetings = client.get("/v1/proxy/meetings").json()
    xom_meeting = next(m for m in meetings if m["ticker"] == "XOM")
    issuer_id = xom_meeting["issuer_id"]
    meeting_id = xom_meeting["meeting_id"]

    # 1. Peer benchmark
    bench = client.get(f"/v1/proxy/issuers/{issuer_id}/peer-benchmark").json()
    assert bench["ticker"] == "XOM"
    assert "CVX" in bench["peer_tickers"]
    assert len(bench["metrics"]) == 4

    # 2. Extract DEF 14A facts from public chunks
    ext = client.post(f"/v1/proxy/meetings/{meeting_id}/extract-facts").json()
    assert ext["chunks_scanned"] >= 2
    assert len(ext["extracted_facts"]) >= 4

    # 3. Generate & stage cited AGM Research Pack
    pack_resp = client.post(
        f"/v1/proxy/meetings/{meeting_id}/research-pack?stage=true",
        headers={"X-StewardOS-Actor": "agent"},
    ).json()
    assert pack_resp["research_pack"]["execution_mode"] == "RECOMMENDATION_ONLY"
    assert pack_resp["research_pack"]["summary"]["total_resolutions"] == 4
    assert pack_resp["staged_action"]["status"] == "READY_FOR_REVIEW"
    assert len(pack_resp["cited_chunk_ids"]) >= 1

    # 4. Bespoke simulation (read-only) vs agent blocked on /evaluate (403)
    res_sop = next(r for r in xom_meeting["resolutions"] if r["category"] == "SAY_ON_PAY")
    sim = client.post(
        f"/v1/proxy/resolutions/{res_sop['resolution_id']}/simulate",
        json={"max_ceo_pay_ratio": 3.5},
    ).json()
    assert sim["simulated_direction"] == "FOR"  # 2.9x <= 3.5x bespoke threshold

    eval_agent = client.post(
        f"/v1/proxy/resolutions/{res_sop['resolution_id']}/evaluate",
        headers={"X-StewardOS-Actor": "agent"},
    )
    assert eval_agent.status_code == 403

    # 5. Override rejects hallucinated citation IDs
    rec_id = res_sop["recommendation"]["recommendation_id"]
    bad_override = client.post(
        f"/v1/kinetic/recommendations/{rec_id}/override",
        json={
            "proposed_direction": "FOR",
            "rationale": "Long enough rationale explaining why the portfolio manager disagrees with the house policy.",
            "cited_chunk_ids": ["nonexistent-chunk"],
        },
        headers={"X-StewardOS-Actor": "pm"},
    )
    assert bad_override.status_code == 422


def test_proxybeacon_four_batches_sec_lab_voteforge_dsl_split_and_sha256_chain(client: TestClient):
    # 1. Real SEC DEF 14A HTML Lab ($0 LLM fee-table + text parser)
    samples = client.get("/v1/proxy/sec-lab/samples").json()
    assert "NVIDIA (2026)" in samples
    lab = client.post(
        "/v1/proxy/sec-lab/analyze",
        json={"raw_html": samples["NVIDIA (2026)"]["html"], "meeting_year": 2026},
    ).json()
    assert lab["llm_cost_usd"] == 0.0
    assert lab["facts"]["audit_fees"] == pytest.approx(8420.0)
    assert lab["facts"]["total_auditor_fees"] == pytest.approx(9415.0)
    assert lab["facts"]["board_independence_pct"] == pytest.approx(92.3)
    assert len(lab["verdicts"]) == 3

    # 2. 46-rule House Policy Catalogue + VoteForge Live Check + YAML DSL Backtest
    cat = client.get("/v1/proxy/policy-catalogue").json()
    assert cat["rule_count"] == 46
    assert len(cat["client_mandates"]) == 4

    vf = client.post(
        "/v1/proxy/voteforge/live-check",
        json={"indicator": "director_public_boards", "operator": ">", "threshold": 4, "vote_rec": "AGAINST"},
    ).json()
    assert vf["specification"] == "Well-specified"
    assert vf["data_availability"]["grounded_ballots"] >= 16

    draft = client.post(
        "/v1/proxy/dsl/draft",
        json={"instruction": "Vote AGAINST when CEO pay exceeds 2.0x and auditor tenure exceeds 15 years"},
    ).json()
    bt = client.post("/v1/proxy/dsl/backtest", json={"yaml_text": draft["yaml"]}).json()
    assert bt["simulation"]["total_resolutions_simulated"] == 96
    assert bt["simulation"]["total_flipped"] > 0

    # 3. Split Voting, SRD II markers & Regulatory Exports
    meetings = client.get("/v1/proxy/meetings?fiscal_year=2026").json()
    assert any(r["split_voting"]["is_split"] for m in meetings for r in m["resolutions"])
    assert client.get("/v1/proxy/exports/csv").status_code == 200
    assert client.get("/v1/proxy/exports/split_csv").status_code == 200
    assert client.get("/v1/proxy/exports/srd2_json").status_code == 200
    assert client.get("/v1/proxy/exports/stewardship_md").status_code == 200

    # 4. Shadow Evaluation & Tamper-Evident SHA-256 Audit Chain
    rec_id = meetings[0]["resolutions"][0]["recommendation"]["recommendation_id"]
    assert (
        client.post(
            f"/v1/kinetic/recommendations/{rec_id}/approve",
            headers={"X-StewardOS-Actor": "analyst"},
        ).status_code
        == 200
    )
    shadow = client.get("/v1/proxy/shadow-audit", headers={"X-StewardOS-Actor": "analyst"}).json()
    assert shadow["audit_chain"]["valid"] is True
    assert shadow["audit_chain"]["sealed_events"] >= 1
    assert len(shadow["sector_analytics"]) >= 5
