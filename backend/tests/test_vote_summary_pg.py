"""Ask ARP vote answers, slice 2 (spec ask-voting-answers item 7): the model-written summary of a vote read."""
from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.agent import vote_summary
from arp.agent.explorations import ExplorationStore
from arp.agent.narrative_check import unverified_numbers
from arp.agent.router import TurnRouting, TurnStore
from arp.agent.vote_summary import VoteSummaryNarrative
from arp.api.auth import Principal, current_user
from arp.api.deps import get_llm_client, settings_dep
from arp.api.routers import agent
from arp.config import Settings
from arp.orchestration.plan_store import PlanStore
from tests.test_agent_explorations_pg import standins  # noqa: F401  (fixture)


class Scripted:
    """Routing from `routing`, the summary from `summary` (text, or an exception to raise); keeps the summary calls."""

    def __init__(self) -> None:
        self.routing = TurnRouting(route="read", capability="query_votes", args={"summary_only": True},
                                   standalone_question="s", reason="r", write_summary=True)
        self.summary: str | Exception = "fixed"
        self.calls: list[tuple[str, str]] = []

    async def complete_structured(self, *, system, prompt, output_model, **_kw):
        from arp.platform.llm.base import LLMUsage

        usage = LLMUsage(input_tokens=1, output_tokens=1, provider="fake")
        if output_model is TurnRouting:
            return self.routing, usage
        assert output_model is VoteSummaryNarrative
        self.calls.append((system, prompt))
        if isinstance(self.summary, Exception):
            raise self.summary
        return VoteSummaryNarrative(markdown=self.summary), usage


@pytest.fixture
def llm():
    return Scripted()


@pytest.fixture
def client(pg, standins, llm):  # noqa: F811
    settings = Settings(standins_dir=standins, anthropic_api_key=None, gemini_api_key=None, sandbox_url="http://sandbox.test")
    app = FastAPI()
    app.include_router(agent.router)
    app.dependency_overrides[agent.exploration_store] = lambda: ExplorationStore(pg)
    app.dependency_overrides[agent.turn_store] = lambda: TurnStore(pg)
    app.dependency_overrides[agent.plan_store] = lambda: PlanStore(pg)
    app.dependency_overrides[settings_dep] = lambda: settings
    app.dependency_overrides[get_llm_client] = lambda: llm
    app.dependency_overrides[current_user] = lambda: Principal(user_id="alice", name="alice", role="analyst")
    return TestClient(app)


def ask(client, question="Write an executive summary of our proxy votes"):
    return client.post("/api/agent/turns", json={"question": question, "context": {"workspace": "stewardiq"}}).json()


def test_summary_is_written_when_the_router_sets_write_summary(client, llm):
    turn = ask(client)
    assert (turn["status"], turn["narrative"], turn["narrative_unverified"]) == ("done", "fixed", [])
    assert turn["result"]["summary"]["total_items"] == 0 and len(llm.calls) == 1


def test_no_summary_without_the_flag_or_the_suffix(client, llm):
    llm.routing = llm.routing.model_copy(update={"write_summary": False})
    turn = ask(client)
    assert turn["narrative"] is None and llm.calls == []
    assert ask(client, "Summary? [Output format: Executive Brief]")["narrative"] == "fixed" and len(llm.calls) == 1


def test_other_capabilities_get_no_summary(client, llm):
    llm.routing = llm.routing.model_copy(update={"capability": "query_vds_voting", "args": {"view": "overview"}})
    assert ask(client)["narrative"] is None and llm.calls == []


def test_numbers_the_result_lacks_are_listed(client, llm):
    llm.summary = "About 12345 votes on 2025-05-01."
    assert ask(client)["narrative_unverified"] == [12345.0]


def test_a_model_error_leaves_the_read_and_a_done_turn(client, llm):
    llm.summary = RuntimeError("boom")
    turn = ask(client)
    assert (turn["status"], turn["narrative"]) == ("done", None) and turn["result"]["summary"]["total_items"] == 0


def test_stream_ends_with_the_narrative(client, llm):
    res = client.post("/api/agent/turns/stream", json={"question": "Executive summary please", "context": {"workspace": "stewardiq"}})
    done = [json.loads(b.split("data: ", 1)[1]) for b in res.text.split("\n\n") if b.startswith("event: done")]
    assert done[0]["narrative"] == "fixed"


def test_language_and_prompt(client):
    de = "Erstelle eine Executive Summary unserer Abstimmungsergebnisse."
    assert vote_summary.language(de) == "German"
    assert vote_summary.language("Wie haben wir bei SAP abgestimmt?") == "German"
    assert vote_summary.language("Write an executive summary of our proxy votes. [Output format: Executive Brief]") == "English"
    system, prompt = vote_summary.prompts(de, {"summary": {"by_year": {"2025": {}}}})
    assert "in German" in system and all(h in system for h in ("Kernaussage", "Themen", "Auffällige Abstimmungen", "Entwicklung"))
    assert "Executive Summary unserer" in prompt and "[Output format" not in prompt
    system, _ = vote_summary.prompts("Write an executive summary of our proxy votes.", {"summary": {"by_year": {"2024": {}, "2025": {}}}})
    assert "in English" in system and all(h in system for h in ("Bottom line", "Themes", "Notable votes", "Trend"))
    assert "year by year" in system and "only one year" not in system
    one, _ = vote_summary.prompts("Write an executive summary", {"summary": {"by_year": {"2025": {}}}})
    assert "only one year is in scope" in one and "year by year" not in one


def test_iso_dates_are_not_numbers():
    assert unverified_numbers("Vote on 2025-05-01: 7 items", {"n": 7}) == []
    assert unverified_numbers("12 of 30", {"a": 12}) == [30.0]
