"""Tests for <3s agent fast-path routing, slim schemas, Gemini Hydrogen router, policy TTL cache, and parallel brief."""

from __future__ import annotations

from types import SimpleNamespace

from arp.agent.router import _compact_schema, system_prompt, try_fast_route
from arp.api.routers.agent import _router_llm, _summary_llm, _turn_settings
from arp.config import Settings
from arp.core.auth import Principal
from arp.llm.gemini_client import GeminiClient
from arp.platform.semantic import query_engine as qe
from arp.platform.semantic import registry


def _principal() -> Principal:
    return Principal(user_id="u1", name="Analyst", role="analyst")


def test_compact_schema_strips_verbose_metadata() -> None:
    full = qe.QueryStewardshipBriefRequest.model_json_schema()
    slim = _compact_schema(full)
    assert "args" in slim
    assert "title" not in slim
    assert "description" not in slim
    assert len(str(slim)) < len(str(full))
    prompt = system_prompt(has_document=False)
    assert "query_stewardship_brief:" in prompt


def test_try_fast_route_matches_stewardship_reads_in_zero_ms() -> None:
    # Vote questions go to the router model (spec ask-voting-answers): composite and pure votes have no fast path
    assert try_fast_route("What is our stance on Big Tech governance and how have we voted and engaged? [Output format: Executive Brief]", {"portfolio_id": "pf-1"}, None, []) is None

    # VOICE ledger -> query_voice_ledger (external)
    r2 = try_fast_route("Show the FIR VOICE ledger for our portfolio", {}, None, [])
    assert r2 is not None and r2.capability == "query_voice_ledger" and r2.args["audience"] == "external"

    assert try_fast_route("How have we voted against management in 2025?", {}, None, []) is None

    # Pure policy -> query_stewardship_policy
    r4 = try_fast_route("What is our DWS stewardship policy on dual-class shares?", {}, None, [])
    assert r4 is not None and r4.capability == "query_stewardship_policy"

    # Pure engagements -> query_stewardship
    r5 = try_fast_route("Which companies had engagement milestones this year?", {"company_id": "c1"}, None, [])
    assert r5 is not None and r5.capability == "query_stewardship"
    # without a company in the context the question goes to the router model (spec agent-reads-by-name item 4)
    assert try_fast_route("Which companies had engagement milestones this year?", {}, None, []) is None

    # Skips fast-path when history or edit document is present, or unrelated question
    assert try_fast_route("How have we voted?", {}, None, ["Q: earlier -> read: earlier"]) is None
    assert try_fast_route("How have we voted?", {"document": {"id": "1", "kind": "deck"}}, None, []) is None
    assert try_fast_route("Compare Q3 revenue vs capex for Siemens", {}, None, []) is None


def test_router_llm_upgrades_gemini_client_to_hydrogen_and_preserves_fakes(tmp_path) -> None:
    s = Settings(_env_file=None, anthropic_api_key=None, gemini_api_key="g", cache_dir=tmp_path)
    primary = GeminiClient(api_key="g", model="gemini-3.8-flash", cache_dir=tmp_path)
    routed = _router_llm(primary, s)
    assert isinstance(routed, GeminiClient)
    assert routed.model == "gemini-4-hydrogen"

    fake = SimpleNamespace(complete_structured=lambda **kw: None)
    assert _router_llm(fake, s) is fake


def test_vote_summary_client_uses_the_turns_thinking_level_and_preserves_fakes(tmp_path) -> None:
    s = Settings(_env_file=None, anthropic_api_key=None, gemini_api_key="g", cache_dir=tmp_path, llm_model="gemini-3.8-flash")
    primary = GeminiClient(api_key="g", model="gemini-3.8-flash", cache_dir=tmp_path, thinking_level=s.gemini_thinking_level)
    assert _summary_llm(primary, s) is primary  # no level picked: the request's client
    summary = _summary_llm(primary, _turn_settings(s, "high"))
    assert isinstance(summary, GeminiClient) and (summary.model, summary.thinking_level) == ("gemini-3.8-flash", "high")

    fake = SimpleNamespace(complete_structured=lambda **kw: None)
    assert _summary_llm(fake, _turn_settings(s, "high")) is fake


def test_vote_rows_lead_with_the_columns_the_answer_table_shows() -> None:
    # TurnCard shows a row's first six keys: a vote answer's table starts with when, who, what and how we voted
    assert list(qe.VoteRow.model_fields)[:6] == [
        "meeting_date", "issuer_name", "description", "vote", "management_recommendation", "against_management"]


def test_policy_ttl_cache_and_parallel_stewardship_brief(monkeypatch) -> None:
    qe.clear_policy_cache()
    calls = {"policy": 0, "votes": 0, "stewardship": 0}

    class _FakeStewardshipSource:
        def policy(self, query, **_kw):
            calls["policy"] += 1
            return {
                "programmes": [{"id": "gov"}],
                "expectations": [{"title": "One share one vote", "description": "Oppose dual-class structures."}],
                "rfp_library_entries": [{"question": "Dual-class voting", "answer": "DWS generally opposes unequal voting rights."}],
                "document_passages": [],
            }

        def votes(self, uuids, **_kw):
            calls["votes"] += 1
            return {
                "summary": {
                    "total_items": 42, "against_management_count": 18, "override_count": 3,
                    "notable": [{"issuer": "Alphabet Inc.", "meeting_date": "2026-06-01", "description": "Recapitalization",
                                 "vote": "FOR", "management_recommendation": "for", "categories": []}],
                },
                "total_matching": 42,
                "rows": [
                    {
                        "meeting_id": "m1",
                        "item_id": "i1",
                        "company_id": "c1",
                        "issuer_name": "Alphabet Inc.",
                        "meeting_date": "2026-06-01",
                        "description": "Recapitalization",
                        "vote": "FOR",
                        "against_management": True,
                    }
                ],
            }

        def engagements(self, uuids, **_kw):
            calls["stewardship"] += 1
            return ([{"engagement_id": "e1", "stw_company_id": "s1", "company_id": "c1", "company_name": "Alphabet Inc.", "theme": "Governance", "status": "Active"}], [])

    fake_src = _FakeStewardshipSource()
    monkeypatch.setattr(registry, "get", lambda name: fake_src if name == "StewardshipSource" else None)
    monkeypatch.setattr(qe, "_restricted", lambda ids: [])

    # First policy call hits source; second call hits 60s TTL cache
    p_req = qe.QueryStewardshipPolicyRequest(query="Big Tech", include_documents=True, doc_limit=5)
    r1 = qe.query_stewardship_policy(p_req, _principal())
    r2 = qe.query_stewardship_policy(p_req, _principal())
    assert calls["policy"] == 1
    assert r1 == r2

    # Composite parallel brief reuses cached policy and runs votes + engagements concurrently
    brief = qe.query_stewardship_brief(qe.QueryStewardshipBriefRequest(query="Big Tech"), _principal())
    assert calls["policy"] == 1  # served from TTL cache!
    assert calls["votes"] == 1
    assert calls["stewardship"] == 1
    assert brief.summary["votes_total"] == 42
    assert brief.summary["against_management"] == 18
    assert brief.summary["active_engagements"] == 1
    assert "Dual-class voting" in brief.answer_text
    assert brief.rows[0]["issuer"] == "Alphabet Inc."
    qe.clear_policy_cache()


def test_user_thinking_level_settings_and_router_override() -> None:
    import pytest
    from pydantic import ValidationError

    from arp.api.routers import agent as agent_router
    from arp.llm.factory import build_llm_client, build_router_llm_client
    from arp.llm.gemini_client import GeminiClient

    settings = Settings(gemini_api_key="test-key")
    assert settings.gemini_thinking_level == "low"
    assert settings.gemini_router_thinking_level == "minimal"

    # Default router uses minimal thinking; default extractor uses low; verifier stays None (full default)
    router_client = build_router_llm_client(settings)
    assert isinstance(router_client, GeminiClient)
    assert router_client.model == "gemini-4-hydrogen"
    assert router_client.thinking_level == "minimal"

    extractor_client = build_llm_client(settings)
    assert isinstance(extractor_client, GeminiClient)
    assert extractor_client.thinking_level == "low"

    verifier_client = build_llm_client(settings, model=settings.llm_verifier_model, verifier=True)
    assert isinstance(verifier_client, GeminiClient)
    assert verifier_client.thinking_level is None

    # Per-turn user override flows into both _turn_settings and _router_llm
    eff = agent_router._turn_settings(settings, "high")
    assert eff.gemini_thinking_level == "high"
    assert agent_router._turn_settings(settings, None) is settings

    overridden_router = agent_router._router_llm(extractor_client, eff, "high")
    assert isinstance(overridden_router, GeminiClient)
    assert overridden_router.model == "gemini-4-hydrogen"
    assert overridden_router.thinking_level == "high"

    # AgentTurnRequest accepts valid levels and rejects invalid ones
    req = agent_router.AgentTurnRequest(
        question="Summarize engagements",
        context={"workspace": "stewardiq"},
        thinking_level="minimal",
    )
    assert req.thinking_level == "minimal"
    with pytest.raises(ValidationError):
        agent_router.AgentTurnRequest(
            question="Summarize engagements",
            context={"workspace": "stewardiq"},
            thinking_level="ultra",  # type: ignore[arg-type]
        )


def test_proxydesk_vds_agent_capabilities_and_routing(monkeypatch) -> None:
    """Analytical ProxyDesk voting questions must bypass legacy query_votes(summary_only=True)
    and have full access to query_vds_voting and query_vds_benchmarks."""
    from arp.agent.skills import load_skills

    # 1. Analytical voting questions must NOT be hijacked by try_fast_route into legacy query_votes
    analytical_qs = [
        "In how far was board independence a trigger for votes against Big Tech?",
        "Which companies did DWS vote against 3+ years in a row for the same guideline?",
        "Did DWS Investment GmbH and DWS Investment S.A. ever vote differently on the same resolution?",
        "How does DWS dissent in Europe compare against peer median and emerging topics?",
        "Which funds hold equity positions in Siemens and what is its voting timeline?",
    ]
    for q in analytical_qs:
        assert try_fast_route(q, {}, None, []) is None, f"Should not fast-route analytical VDS question: {q}"

    # 2. Skill exposes both ProxyDesk VDS capabilities
    skills = {s.id: s for s in load_skills()}
    stw_skill = skills["voice-portfolio-stewardship"]
    assert "query_vds_voting" in stw_skill.capabilities
    assert "query_vds_benchmarks" in stw_skill.capabilities

    # 3. query_vds_voting and query_vds_benchmarks forward all filters cleanly to StewardshipSource
    seen: list[tuple[str, dict]] = []

    class _FakeVdsSource:
        def vds_voting(self, **kw):
            seen.append(("vds_voting", kw))
            return {"view": kw["view"], "filters": kw["filters"], "data": {"total": 7}}

        def vds_benchmarks(self, **kw):
            seen.append(("vds_benchmarks", kw))
            return {"view": kw["view"], "filters": kw["filters"], "data": {"company_name": kw["company_name"]}}

    monkeypatch.setattr(registry, "get", lambda name: _FakeVdsSource() if name == "StewardshipSource" else None)

    v_res = qe.query_vds_voting(
        qe.QueryVdsVotingRequest(
            view="proposals",
            company_basket="Big Tech (Mag 7)",
            policy_clauses=["1.2.8"],
            against_only=True,
        ),
        _principal(),
    )
    assert v_res.view == "proposals"
    assert v_res.data["total"] == 7
    assert seen[-1][0] == "vds_voting"
    assert seen[-1][1]["filters"]["company_basket"] == "Big Tech (Mag 7)"
    assert seen[-1][1]["filters"]["policy_clauses"] == ["1.2.8"]

    b_res = qe.query_vds_benchmarks(
        qe.QueryVdsBenchmarksRequest(view="company_timeline", company_name="Siemens AG"),
        _principal(),
    )
    assert b_res.view == "company_timeline"
    assert b_res.data["company_name"] == "Siemens AG"
    assert seen[-1][0] == "vds_benchmarks"




def test_milestone_or_engaged_alone_is_not_a_stewardship_question() -> None:  # B2-C07
    assert try_fast_route("What milestone did Shell set for its 2030 net zero target?", {}, None, []) is None
    assert try_fast_route("How engaged is the board of Siemens on climate oversight?", {}, None, []) is None
    assert try_fast_route("Which companies had engagement milestones this year?", {}, None, []) is None
    assert try_fast_route("Which companies had engagement milestones this year?", {"company_id": "c1"}, None, []).capability == "query_stewardship"
