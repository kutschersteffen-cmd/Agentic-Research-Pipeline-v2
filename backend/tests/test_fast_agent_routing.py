"""Tests for <3s agent fast-path routing, slim schemas, Gemini Hydrogen router, policy TTL cache, and parallel brief."""

from __future__ import annotations

from types import SimpleNamespace

from arp.agent.router import _compact_schema, system_prompt, try_fast_route
from arp.api.routers.agent import _router_llm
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
    # Composite stance + votes + engagements -> query_stewardship_brief
    r1 = try_fast_route(
        "What is our stance on Big Tech governance and how have we voted and engaged? [Output format: Executive Brief]",
        {"portfolio_id": "pf-1"},
        None,
        [],
    )
    assert r1 is not None
    assert r1.route == "read"
    assert r1.capability == "query_stewardship_brief"
    assert r1.args["portfolio_id"] == "pf-1"
    assert "[Output format:" not in r1.standalone_question

    # VOICE ledger -> query_voice_ledger (external)
    r2 = try_fast_route("Show the FIR VOICE ledger for our portfolio", {}, None, [])
    assert r2 is not None and r2.capability == "query_voice_ledger" and r2.args["audience"] == "external"

    # Pure votes -> query_votes
    r3 = try_fast_route("How have we voted against management in 2025?", {}, None, [])
    assert r3 is not None and r3.capability == "query_votes" and r3.args["summary_only"] is True

    # Pure policy -> query_stewardship_policy
    r4 = try_fast_route("What is our DWS stewardship policy on dual-class shares?", {}, None, [])
    assert r4 is not None and r4.capability == "query_stewardship_policy"

    # Pure engagements -> query_stewardship
    r5 = try_fast_route("Which companies had engagement milestones this year?", {}, None, [])
    assert r5 is not None and r5.capability == "query_stewardship"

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
                "summary": {"total_items": 42, "against_management_count": 18, "override_count": 3},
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

