"""The Ask loop's deciding steps (spec one-ask-loop): several reads, an answer, a retry, the step limit and the rules that
keep a later step from writing. The model and the reads are scripted: what runs is `arp/agent/loop.py` behind
`POST /api/agent/turns`."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.agent import loop, router
from arp.agent.explorations import ExplorationStore
from arp.agent.router import ReadCall, TurnRouting, TurnStore, failed, wrong_call
from arp.api.auth import Principal, current_user
from arp.api.deps import get_llm_client, settings_dep
from arp.api.routers import agent
from arp.config import Settings
from arp.orchestration.plan_store import PlanStore
from arp.platform.llm.base import LLMUsage
from tests.test_agent_explorations_pg import standins  # noqa: F401  (fixture)

FACTS_ROWS = {"rows": [{"field_id": "scope1", "value": v, "provenance": {"warnings": ["w"]}} for v in (1, 2, 3)],
              "provenance": {"warnings": ["partial"]}}
STEW = {"rows": [{"company_name": "RWE AG"}]}


def read(capability="query_facts", *, more=False, **args) -> TurnRouting:
    return TurnRouting(route="read", capability=capability, args=args or None, standalone_question="s", reason="r", then_continue=more)


def answer(text: str) -> TurnRouting:
    return TurnRouting(route="answer", text=text, standalone_question="s", reason="r")


class Scripted:
    """The model: `steps` in order, the last repeating; an exception is raised; keeps every call's (system, prompt)."""

    def __init__(self) -> None:
        self.steps: list = []
        self.calls: list[tuple[str, str]] = []

    async def complete_structured(self, *, system, prompt, output_model, **_kw):
        self.calls.append((system, prompt))
        step = self.steps[min(len(self.calls) - 1, len(self.steps) - 1)]
        if isinstance(step, Exception):
            raise step
        if output_model is not TurnRouting:
            return output_model(narrative="BASF changed course after a meeting with us."), LLMUsage(provider="fake")
        return step, LLMUsage(input_tokens=1, output_tokens=1, provider="fake")


@pytest.fixture
def llm():
    return Scripted()


@pytest.fixture
def reads(monkeypatch):
    """The reads that run: capability -> an outcome, or a list of outcomes used in order (the last repeating)."""
    outcomes: dict = {"query_facts": {"status": "done", "result": FACTS_ROWS},
                      "query_stewardship": {"status": "done", "result": STEW}}
    seen: list[str] = []

    def run_read(routing, _context, _floor, _who):
        seen.append(routing.capability)
        found = outcomes.get(routing.capability) or wrong_call(f"{routing.capability} is not a read capability")
        if isinstance(found, list):
            found = found[min(seen.count(routing.capability) - 1, len(found) - 1)]
        return found

    monkeypatch.setattr(loop, "run_read", run_read)
    run_read.outcomes, run_read.seen = outcomes, seen
    return run_read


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


def ask(client, question="q", **extra):
    res = client.post("/api/agent/turns", json={"question": question, "context": {"workspace": "home"}, **extra})
    return res if res.status_code != 200 else res.json()


def test_one_read_stays_one_call_with_no_words(client, llm, reads):  # AC-5
    llm.steps = [read()]
    turn = ask(client)
    assert (turn["status"], turn["narrative"], turn["earlier_reads"], len(llm.calls)) == ("done", None, [], 1)
    assert len(turn["result"]["rows"]) == 3


def test_a_read_that_goes_on_ends_in_the_models_answer(client, llm, reads):  # AC-6
    llm.steps = [read(more=True), answer("Three years are reported.")]
    turn = ask(client)
    assert (turn["capability"], turn["narrative"], len(llm.calls)) == ("query_facts", "Three years are reported.", 2)
    assert len(turn["result"]["rows"]) == 3


def test_two_reads_are_one_turn_and_a_reopened_chat_shows_both(client, llm, reads):  # AC-7, AC-8
    llm.steps = [read(more=True), read("query_stewardship", more=True), answer("Both read.")]
    turn = ask(client)
    assert (turn["capability"], turn["narrative"], turn["route"]) == ("query_stewardship", "Both read.", "read")
    assert turn["result"]["rows"] == STEW["rows"]
    assert [(r["capability"], len(r["result"]["rows"])) for r in turn["earlier_reads"]] == [("query_facts", 3)]
    thread = client.get(f"/api/agent/turn-threads/{turn['thread_id']}").json()[0]
    again = client.get(f"/api/agent/turns/{turn['turn_id']}").json()
    for got in (thread, again):
        assert (got["result"], got["earlier_reads"], got["narrative"]) == (turn["result"], turn["earlier_reads"], "Both read.")


def test_the_steps_of_a_turn_are_its_reads_in_order(client, llm, reads):
    llm.steps = [read(more=True, company_ids=["RWE"]), read("query_stewardship", more=True), answer("Both read.")]
    turn = ask(client)
    assert [(s["capability"], s["args"]) for s in turn["steps"]] == [("query_facts", {"company_ids": ["RWE"]}), ("query_stewardship", {})]
    assert all(s["seconds"] >= 0 for s in turn["steps"])
    assert client.get(f"/api/agent/turns/{turn['turn_id']}").json()["steps"] == turn["steps"]


def test_the_passages_behind_a_row_stay_out_of_the_prompt(client, llm, reads):
    row = {"field_id": "scope1", "value": 3, "citations": [{"doc_id": "d", "page": 1, "quote": "a long passage"}]}
    reads.outcomes["query_facts"] = {"status": "done", "result": {"rows": [row]}}
    llm.steps = [read(more=True), answer("It was 3.")]
    turn = ask(client)
    assert turn["result"]["rows"][0]["citations"][0]["quote"] == "a long passage"
    assert "a long passage" not in llm.calls[1][1]


def test_a_second_read_is_followed_by_words(client, llm, reads):
    llm.steps = [read(more=True), read("query_stewardship"), answer("Both read.")]
    turn = ask(client)
    assert (turn["capability"], turn["narrative"], len(llm.calls)) == ("query_stewardship", "Both read.", 3)
    llm.calls.clear()
    llm.steps = [read(more=True), read("query_stewardship")]  # it never answers: the reads stand at the step limit
    turn = ask(client)
    assert (turn["status"], turn["narrative"], len(turn["earlier_reads"]), len(llm.calls)) == ("done", None, 3, 4)


def test_numbers_are_checked_against_every_read_of_the_turn(client, llm, reads):  # AC-10, AC-37
    llm.steps = [read(more=True), answer("Emissions were 12345.")]
    assert ask(client)["narrative_unverified"] == [12345.0]
    llm.calls.clear()
    llm.steps = [read(more=True), read("query_stewardship", more=True), answer("Scope 1 was 3 and RWE AG is engaged.")]
    assert ask(client)["narrative_unverified"] == []


def test_after_a_theme_the_model_is_told_to_filter_holdings_by_its_companies(client, llm, reads):
    reads.outcomes["query_themes"] = {"status": "done", "result": {"exposures": []}}
    llm.steps = [read("query_themes", more=True), read(more=True), answer("Done.")]
    ask(client)
    assert ["pass their ids in filters.company_id" in prompt for _, prompt in llm.calls] == [False, True, False]


def test_a_wrongly_called_read_goes_back_to_the_model_once(client, llm, reads):  # AC-11, AC-12
    llm.steps = [read("nope"), read()]
    turn = ask(client)
    assert (turn["status"], turn["capability"], len(llm.calls)) == ("done", "query_facts", 2)
    assert "nope is not a read capability" in llm.calls[1][1]
    llm.calls.clear()
    llm.steps = [read("nope")]
    turn = ask(client)
    assert (turn["status"], turn["error"], turn["earlier_reads"], len(llm.calls)) == ("failed", "nope is not a read capability", [], 2)


def test_a_name_the_person_must_settle_is_not_retried(client, llm, reads):  # AC-13
    reads.outcomes["query_facts"] = failed('Which company do you mean by "Siemens Energy"? SIEMENS ENERGY N AG, SIEMENS ENERGY INDIA LTD')
    llm.steps = [read(), read()]
    turn = ask(client)
    assert turn["status"] == "failed" and turn["error"].startswith('Which company do you mean by "Siemens Energy"?') and len(llm.calls) == 1


def test_a_later_read_that_fails_for_good_keeps_the_reads_that_worked(client, llm, reads):  # AC-14
    reads.outcomes["query_stewardship"] = failed('No company matches "Zzyzx Nonexistent".')
    llm.steps = [read(more=True), read("query_stewardship", more=True)]
    turn = ask(client)
    assert (turn["status"], turn["capability"], turn["narrative"], len(llm.calls)) == (
        "done", "query_facts", 'Not read: No company matches "Zzyzx Nonexistent".', 2)


def test_the_fourth_model_call_is_the_last(client, llm, reads):  # AC-15
    llm.steps = [read(more=True)]
    turn = ask(client)
    assert (turn["status"], len(llm.calls), len(turn["earlier_reads"]), turn["narrative"]) == (
        "done", 4, 3, "Incomplete: step limit reached (4)")


@pytest.mark.parametrize("later", ["plan", "edit", "code", "documents"])
def test_a_write_route_after_a_read_ends_the_turn_with_what_it_has(client, llm, reads, later):  # AC-16, AC-17, AC-41
    llm.steps = [read(more=True), TurnRouting(route=later, standalone_question="s", reason="r")]
    turn = ask(client, context={"workspace": "home", "document": {"kind": "deck", "id": "no-such-deck"}})
    assert (turn["status"], turn["route"], turn["error"], turn["plan_id"], turn["refine_turn_id"], turn["exploration_id"]) == (
        "done", "read", None, None, None, None)
    assert len(turn["result"]["rows"]) == 3 and turn["narrative"] is None


def test_a_later_model_failure_ends_done_with_the_reads_kept(client, llm, reads):  # AC-18
    llm.steps = [read(more=True), RuntimeError("boom")]
    turn = ask(client)
    assert (turn["status"], turn["narrative"], len(turn["result"]["rows"])) == ("done", None, 3)


def test_a_write_route_after_only_a_failed_read_fails_with_its_message(client, llm, reads):
    llm.steps = [read("nope"), TurnRouting(route="plan", standalone_question="s", reason="r")]
    assert ask(client)["error"] == "nope is not a read capability"


def test_an_access_refusal_is_not_retried(client, llm, reads):  # AC-25
    reads.outcomes["query_facts"] = failed("aggregate_holdings needs the holdings grant")
    llm.steps = [read(more=True), read()]
    turn = ask(client)
    assert (turn["status"], turn["error"]) == ("failed", "aggregate_holdings needs the holdings grant")
    assert len(llm.calls) == 1 and reads.seen == ["query_facts"]


def test_a_skill_that_refuses_the_first_read_fails_the_turn(client, llm, reads):  # AC-19
    llm.steps = [read("query_voice_ledger")]
    turn = ask(client, skill="theme-deep-dive")
    assert (turn["status"], turn["error"]) == ("failed", "query_voice_ledger is not allowed by skill theme-deep-dive")


def test_a_skill_that_refuses_a_later_read_keeps_the_first(client, llm, reads):  # AC-20
    llm.steps = [read(more=True), read("query_voice_ledger")]
    turn = ask(client, skill="theme-deep-dive")
    assert (turn["capability"], turn["narrative"]) == ("query_facts", "Not read: query_voice_ledger is not allowed by skill theme-deep-dive")


def test_a_skill_adds_its_instructions_to_every_step_and_never_refuses_the_answer(client, llm, reads):  # AC-38
    llm.steps = [read(more=True), answer("Done.")]
    turn = ask(client, skill="theme-deep-dive")
    assert (turn["status"], turn["narrative"]) == ("done", "Done.")
    assert "Skill theme-deep-dive:" in llm.calls[0][0] and "Skill theme-deep-dive:" in llm.calls[1][0]


def test_an_answer_with_no_read_is_refused(client, llm, reads):  # AC-39
    llm.steps = [answer("42")]
    turn = ask(client)
    assert (turn["status"], turn["error"], turn["narrative"], turn["route"]) == ("failed", loop.NO_DATA, None, "read")


def test_a_failure_of_the_first_step_stores_nothing(client, llm, reads):  # AC-42
    llm.steps = [RuntimeError("boom")]
    assert ask(client).status_code == 502
    assert client.get("/api/agent/turn-threads").json() == []


def test_the_models_view_of_a_read_is_cut(client, llm, reads):  # AC-43
    big = {"rows": [{"n": i, "text": "x" * 300} for i in range(100)], "provenance": {"warnings": ["Partial data."]}}
    reads.outcomes["query_facts"] = {"status": "done", "result": big}
    llm.steps = [read(more=True), answer("ok")]
    ask(client)
    prompt = llm.calls[1][1]
    assert prompt.count('"n":') == loop.SHOWN_ITEMS and '"provenance"' not in prompt and "Partial data." in prompt
    assert "Only the first 30 of 100 rows are shown." in prompt
    shown = loop.shown({"rows": [{"text": "x" * 1000}] * 40})
    assert shown.split("\nWarnings:")[0].endswith("\n(cut)") and len(shown.encode()) < loop.SHOWN_BYTES + 100


def test_a_vote_read_puts_the_vote_rules_into_every_later_step(client, llm, reads):  # AC-21
    reads.outcomes["query_votes"] = {"status": "done", "result": {"summary": {"by_year": {"2025": {}}}, "rows": []}}
    llm.steps = [read("query_votes", more=True), answer("ok")]
    ask(client, "Fasse unsere Abstimmungen zusammen")
    system = llm.calls[1][0]
    assert "Kernaussage" in system and "in German" in system and "Routes: read, answer" in system


def test_the_executive_brief_suffix_goes_on_after_any_read(client, llm, reads):  # AC-22
    llm.steps = [read("query_votes"), answer("ok")]
    reads.outcomes["query_votes"] = {"status": "done", "result": {"summary": {}, "rows": []}}
    assert ask(client, "Votes [Output format: Executive Brief]")["narrative"] == "ok"


async def test_a_blocked_phrase_in_the_answer_is_rewritten_once(llm):  # AC-23
    ask = loop.Ask(question="q", context={}, trust_floor="accepted", who=Principal(user_id="a", name="a", role="analyst"),
                   settings=Settings(standins_dir=None), skill=None, llm=llm, base_prompt="p")
    llm.steps = [read()]
    assert await loop._guarded("Following our engagement, BASF changed course.", ask) == "BASF changed course after a meeting with us."
    assert await loop._guarded("Emissions fell.", ask) == "Emissions fell."
    assert len(llm.calls) == 1


def test_a_turn_stores_the_earlier_reads_in_its_body(client, llm, reads, pg):
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from arp.db.agent_models import AgentTurnModel
    from arp.db.engine import get_engine

    llm.steps = [read(more=True), read("query_stewardship"), answer("Both read.")]
    turn = ask(client)
    with Session(get_engine(pg)) as s:
        body = s.scalars(select(AgentTurnModel.body).where(AgentTurnModel.turn_id == turn["turn_id"])).one()
    assert [r["capability"] for r in body["earlier_reads"]] == ["query_facts"]


def test_reads_of_one_step_run_at_the_same_time(client, llm, reads, monkeypatch):  # agent-layer-parity
    import threading

    both = threading.Barrier(2, timeout=5)  # passes only when two reads are inside at once

    def run_read(routing, *_rest):
        both.wait()
        return {"status": "done", "result": reads.outcomes[routing.capability]["result"]}

    monkeypatch.setattr(loop, "run_read", run_read)
    step = read(more=True)
    step.more_reads = [ReadCall(capability="query_stewardship"), ReadCall(capability="query_facts")]  # its own read again counts once
    llm.steps = [step, answer("Both read.")]
    turn = ask(client)
    assert ([s["capability"] for s in turn["steps"]], turn["narrative"], len(llm.calls)) == (["query_facts", "query_stewardship"], "Both read.", 2)


def test_one_failed_read_of_a_step_keeps_the_others(client, llm, reads):
    reads.outcomes["query_stewardship"] = failed('No company matches "Zzyzx".')
    step = read(more=True)
    step.more_reads = [ReadCall(capability="query_stewardship")]
    llm.steps = [step, answer("never asked")]
    turn = ask(client)
    assert (turn["status"], turn["capability"], turn["narrative"]) == ("done", "query_facts", 'Not read: No company matches "Zzyzx".')


def test_a_wrong_figure_is_written_again_once(client, llm, reads):
    llm.steps = [read(more=True), answer("Emissions were 12345."), answer("Emissions were 3.")]
    turn = ask(client)
    assert (turn["narrative"], turn["narrative_unverified"], len(llm.calls)) == ("Emissions were 3.", [], 3)
    assert '"Emissions were 12345.": 12345 (not in the data)' in llm.calls[2][1]


def test_a_figure_that_stays_wrong_is_left_out(client, llm, reads):
    llm.steps = [read(more=True), answer("Scope 1 was 3. Emissions were 12345.")]
    turn = ask(client)
    assert (turn["narrative"], turn["narrative_unverified"]) == ("Scope 1 was 3.", [12345.0])
    llm.calls.clear()
    llm.steps = [read(more=True), answer("Emissions were 12345.")]
    turn = ask(client)
    assert (turn["status"], turn["narrative"], len(turn["result"]["rows"])) == ("done", None, 3)


EMPTY = {"rows": [], "columns": [{"key": "Revenue, USD million", "unit": "USD million"}], "companies_in_scope": 1,
         "companies_matching": 0, "companies_with_value": 0, "companies_without_value": ["RWE AG"]}


def test_a_figure_that_is_not_stored_is_looked_for_once_more(client, llm, reads):
    reads.outcomes["query_companies"] = {"status": "done", "result": EMPTY}
    llm.steps = [read("query_companies"), read(), answer("The report gives 3.")]
    assert ask(client)["narrative"] == "The report gives 3."
    assert reads.seen == ["query_companies", "query_facts"]


def test_a_figure_that_is_not_stored_is_said_when_the_model_fails(client, llm, reads):
    reads.outcomes["query_companies"] = {"status": "done", "result": EMPTY}
    llm.steps = [read("query_companies", company_ids=["RWE"]), RuntimeError("down")]
    assert ask(client)["narrative"] == "No value is stored for RWE AG."


def test_a_name_that_means_several_offers_its_names(client, llm, reads):
    choice = {"typed": "Siemens", "names": ["SIEMENS N AG", "SIEMENS ENERGY N AG"]}
    reads.outcomes["query_companies"] = {**failed('Which company do you mean by "Siemens"?'), "choice": choice}
    llm.steps = [read("query_companies")]
    turn = ask(client)
    assert (turn["status"], turn["choice"], len(llm.calls)) == ("failed", choice, 1)


def test_a_figure_the_disclosure_rewrite_changes_is_left_out(client, llm, reads, monkeypatch):
    async def rewritten(text, _ask):
        return text.replace("3 years", "7 years")

    monkeypatch.setattr(loop, "_guarded", rewritten)
    llm.steps = [read(more=True), answer("We hold 3 years. The trend is down.")]
    turn = ask(client)
    assert (turn["narrative"], turn["narrative_unverified"]) == ("The trend is down.", [7.0])


def test_a_ranking_on_a_company_page_covers_every_company(monkeypatch):
    seen = []
    caps = [SimpleNamespace(id=i, input_model=SimpleNamespace(model_fields={"company_ids": None}, model_validate=seen.append), handler=lambda *_: {},
                            effect="read") for i in ("query_companies", "query_facts")]
    monkeypatch.setattr(router, "catalog", lambda: caps)
    monkeypatch.setattr(router, "_is_read", lambda _cap: True)
    monkeypatch.setattr(router, "read_company_id", lambda value: value)
    monkeypatch.setattr(router, "resolve_read_args", lambda _id, args, _who: args)
    for cap in caps:
        router.run_read(ReadCall(capability=cap.id, args={}), {"company_id": "apple"}, "accepted", None)
    assert seen == [{}, {"company_ids": ["apple"]}]


def test_a_figure_that_no_read_holds_is_never_an_empty_answer(client, llm, reads):
    reads.outcomes["query_companies"] = {"status": "done", "result": EMPTY}
    reads.outcomes["search_sections"] = {"status": "done", "result": {"hits": [], "match": "any"}}
    llm.steps = [read("query_companies", company_ids=["RWE"]), read("search_sections"), answer("")]
    assert ask(client)["narrative"] == "No value is stored for RWE AG."
    assert "every stored source" in llm.calls[1][1] and "every stored source" not in llm.calls[2][1]


def test_a_missing_figure_is_said_at_the_step_limit(client, llm, reads):
    reads.outcomes["query_companies"] = {"status": "done", "result": EMPTY}
    reads.outcomes["search_sections"] = {"status": "done", "result": {"hits": [], "match": "any"}}
    llm.steps = [read("query_companies", company_ids=["RWE"]), read("search_sections", more=True)]  # the model never stops reading
    assert ask(client)["narrative"] == "No value is stored for RWE AG."
