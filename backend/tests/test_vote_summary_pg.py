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
from arp.api.auth import Principal, current_user
from arp.api.deps import get_llm_client, settings_dep
from arp.api.routers import agent
from arp.config import Settings
from arp.orchestration.plan_store import PlanStore
from tests.test_agent_explorations_pg import standins  # noqa: F401  (fixture)


class Scripted:
    """Routing decisions from `routings` in order (the last repeats); keeps every call's system prompt and prompt. An entry
    that is an exception is raised."""

    def __init__(self) -> None:
        self.read = TurnRouting(route="read", capability="query_votes", args={"summary_only": True},
                                standalone_question="s", reason="r", then_continue=True)
        self.routings: list = [self.read, TurnRouting(route="answer", text="fixed", standalone_question="s", reason="r")]
        self.calls: list[tuple[str, str]] = []

    async def complete_structured(self, *, system, prompt, output_model, **_kw):
        from arp.platform.llm.base import LLMUsage

        assert output_model is TurnRouting
        self.calls.append((system, prompt))
        step = self.routings[min(len(self.calls) - 1, len(self.routings) - 1)]
        if isinstance(step, Exception):
            raise step
        return step, LLMUsage(input_tokens=1, output_tokens=1, provider="fake")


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


def test_a_summary_is_written_when_the_router_goes_on_after_the_read(client, llm):
    turn = ask(client)
    assert (turn["status"], turn["narrative"], turn["narrative_unverified"]) == ("done", "fixed", [])
    assert turn["result"]["summary"]["total_items"] == 0 and len(llm.calls) == 2


def test_no_summary_without_then_continue(client, llm):
    llm.routings = [llm.read.model_copy(update={"then_continue": False})]
    turn = ask(client)
    assert turn["narrative"] is None and len(llm.calls) == 1


def test_the_suffix_makes_the_loop_go_on_for_any_read(client, llm):
    llm.routings = [llm.read.model_copy(update={"then_continue": False, "capability": "query_vds_voting", "args": {"view": "overview"}}),
                    TurnRouting(route="answer", text="ok", standalone_question="s", reason="r")]
    assert ask(client, "Votes [Output format: Executive Brief]")["narrative"] == "ok"
    assert ask(client, "Votes")["narrative"] is None


def test_numbers_the_result_lacks_are_listed(client, llm):
    llm.routings[1] = TurnRouting(route="answer", text="About 12345 votes on 2025-05-01.", standalone_question="s", reason="r")
    assert ask(client)["narrative_unverified"] == [12345.0]


def test_a_model_error_after_the_read_leaves_the_read_and_a_done_turn(client, llm):
    llm.routings[1] = RuntimeError("boom")
    turn = ask(client)
    assert (turn["status"], turn["narrative"]) == ("done", None) and turn["result"]["summary"]["total_items"] == 0


def test_stream_ends_with_the_narrative(client, llm):
    res = client.post("/api/agent/turns/stream", json={"question": "Executive summary please", "context": {"workspace": "stewardiq"}})
    done = [json.loads(b.split("data: ", 1)[1]) for b in res.text.split("\n\n") if b.startswith("event: done")]
    assert done[0]["narrative"] == "fixed"


def test_language_and_rules(client):
    de = "Erstelle eine Executive Summary unserer Abstimmungsergebnisse."
    assert vote_summary.language(de) == "German"
    assert vote_summary.language("Wie haben wir bei SAP abgestimmt?") == "German"
    assert vote_summary.language("Write an executive summary of our proxy votes. [Output format: Executive Brief]") == "English"
    system = vote_summary.rules(de, {"summary": {"by_year": {"2025": {}}}})
    assert "in German" in system and all(h in system for h in ("Kernaussage", "Themen", "Auffällige Abstimmungen", "Entwicklung"))
    system = vote_summary.rules("Write an executive summary of our proxy votes.", {"summary": {"by_year": {"2024": {}, "2025": {}}}})
    assert "in English" in system and all(h in system for h in ("Bottom line", "Themes", "Notable votes", "Trend"))
    assert "year by year" in system and "only one year" not in system
    assert "only one year is in scope" in vote_summary.rules("Write an executive summary", {"summary": {"by_year": {"2025": {}}}})


def test_the_rules_keep_for_apart_from_with_management_and_answer_why():
    system = vote_summary.rules("Wieso haben wir so abgestimmt?", {"summary": {"by_year": {"2025": {}}}})
    assert "are votes on the proposal, not on management's side" in system
    assert "say under `Kernaussage` that no reasons are stored" in system
    assert "whose votes" not in system
    assert "Under `Kernaussage` say first whose votes these are: our own funds." in vote_summary.rules("Wieso?  Wie?", {"voted_by": ["our own funds"]})


def test_every_step_after_a_vote_read_has_the_vote_rules_in_its_system_prompt(client, llm):
    ask(client, "Fasse unsere Abstimmungen zusammen")
    system = llm.calls[1][0]
    assert "Kernaussage" in system and "in German" in system and "Routes: read, answer" in system


def test_iso_dates_are_not_numbers():
    assert unverified_numbers("Vote on 2025-05-01: 7 items", {"n": 7}) == []
    assert unverified_numbers("12 of 30", {"a": 12}) == [30.0]
