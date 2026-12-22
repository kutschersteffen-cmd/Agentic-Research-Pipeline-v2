"""The Ask golden runner (spec one-ask-loop, AC-2, AC-44): scoring, `must` cases and budgets, with a scripted `post`
in place of the app, so no database or model is needed."""
from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from arp.agent import ask_golden as golden
from arp.cli import agent as agent_cli
from arp.cli.agent import agent_app

CASES = Path(__file__).parent / "golden" / "ask.jsonl"


def case(i: int, kind: str = "single_read", **extra) -> dict:
    return {"id": f"c{i}", "type": kind, "question": f"q{i}", "context": {"workspace": "home"},
            "expected": {"route": "read", "capability": "query_facts", "status": "done"}, **extra}


def scripted(by_id: dict[str, golden.Observed]):
    async def post(c: dict) -> golden.Observed:
        return by_id[c["id"]]
    return post


def seen(capability="query_facts", status="done", calls=1, seconds=1.0, cost=0.001, **turn) -> golden.Observed:
    base = {"route": "read", "capability": capability, "status": status, "result": {}, "error": None, "narrative": None,
            "earlier_reads": []}
    return golden.Observed({**base, **turn}, calls, cost, seconds)


async def results(cases: list[dict], observed: dict[str, golden.Observed]):
    return await golden.run_cases(cases, scripted(observed))


def test_the_case_file_has_36_cases_of_the_spec_types():
    rows = golden.load_cases(CASES)
    counts = {kind: sum(r["type"] == kind for r in rows) for kind in {r["type"] for r in rows}}
    assert counts == {"single_read": 12, "stewardship": 6, "vote_summary": 3, "documents": 3, "plan": 3, "edit": 2,
                      "code": 3, "name": 4}
    assert len({r["id"] for r in rows}) == 36
    assert sum("-de-" in r["id"] for r in rows) >= 10  # German questions
    assert {r["id"] for r in rows if r.get("must")} == {
        "st-voice-external", "st-de-voice-external", "nm-ambiguous-energy", "nm-de-ambiguous-siemens",
        "nm-ambiguous-engie", "nm-unknown"}


async def test_a_failing_must_case_fails_the_run_though_35_of_36_pass():
    """AC-2"""
    cases = [case(i) for i in range(35)] + [case(35, must=True)]
    observed = {f"c{i}": seen() for i in range(35)} | {"c35": seen(capability="query_votes")}
    run = await results(cases, observed)
    lines, ok = golden.summary(run, "ask", 30, None)
    assert "ask golden: 35/36 passed (min 30)" in lines
    assert "must case failed: c35" in lines
    assert not ok


async def test_a_run_above_min_pass_without_a_failing_must_case_passes():
    cases = [case(i) for i in range(36)]
    observed = {f"c{i}": seen() for i in range(35)} | {"c35": seen(capability="query_votes")}
    lines, ok = golden.summary(await results(cases, observed), "ask", 30, None)
    assert ok and lines[-1] == "ask golden: 35/36 passed (min 30)"


async def test_a_single_read_that_takes_two_calls_without_a_retry_breaks_its_budget_and_is_named():
    """AC-44"""
    cases = [case(0), case(1)]
    run = await results(cases, {"c0": seen(), "c1": seen(calls=2)})
    breaks = golden.budget_breaks(run)
    assert breaks == ["c1: 2 model calls, max 1"]
    lines, ok = golden.summary(run, "ask", 0, breaks)
    assert not ok and "budget: c1: 2 model calls, max 1" in lines


async def test_a_case_marked_retry_may_take_a_second_call():
    run = await results([case(0, retry=True)], {"c0": seen(calls=2)})
    assert golden.budget_breaks(run) == []


async def test_a_slow_or_dear_type_breaks_its_median_budget():
    cases = [case(i, "vote_summary") for i in range(3)]
    run = await results(cases, {f"c{i}": seen(calls=2, seconds=25.0, cost=0.03) for i in range(3)})
    assert golden.budget_breaks(run) == ["vote_summary: median 25.0 s, budget 20.0 s", "vote_summary: median $0.0300, budget $0.02"]


async def test_code_cases_have_no_budget():
    run = await results([case(0, "code")], {"c0": seen(calls=4, seconds=300.0, cost=1.0)})
    assert golden.budget_breaks(run) == []


async def test_args_match_as_a_subset_with_alternatives_and_any_read():
    c = case(0)
    c["expected"]["args"] = {"company_ids": [["RWE", "RWE AG"]], "include_activities": True}
    ok = seen()
    ok.reads = [{"capability": "query_facts", "args": {"company_ids": ["rwe"], "include_activities": True, "limit": 5}}]
    wrong = seen()
    wrong.reads = [{"capability": "query_facts", "args": {"company_ids": ["BASF"], "include_activities": True}}]
    first, second = await results([c, {**c, "id": "c1"}], {"c0": ok, "c1": wrong})
    assert first.why is None and second.why.startswith("no read had the arguments")


async def test_reads_numbers_texts_and_narrative_are_checked_over_the_whole_turn():
    c = case(0)
    c["expected"] |= {"reads": ["query_facts", "query_stewardship"], "numbers": [3], "texts": ["RWE AG"], "narrative": True}
    turn = seen(result={"rows": [1, 2, 3]}, narrative="Both read.", earlier_reads=[
        {"capability": "query_stewardship", "result": {"rows": [{"company_name": "RWE AG"}]}}])
    assert (await results([c], {"c0": turn}))[0].why is None
    assert (await results([c], {"c0": seen(result={"rows": [3]}, narrative="x")}))[0].why == "did not read query_stewardship"


async def test_a_case_that_raises_fails_that_case_only():
    async def post(c):
        if c["id"] == "c0":
            raise RuntimeError("boom")
        return seen()
    run = await golden.run_cases([case(0), case(1)], post)
    assert run[0].why == "RuntimeError: boom" and run[1].why is None


def test_the_command_prints_one_line_per_case_and_exits_1_below_min_pass(tmp_path, monkeypatch):
    cases = tmp_path / "cases.jsonl"
    cases.write_text("".join(json.dumps(case(i)) + "\n" for i in range(3)), encoding="utf-8")

    async def post(c):
        return seen(capability="query_facts" if c["id"] != "c2" else "query_votes")

    async def close():
        return None

    monkeypatch.setattr(agent_cli, "app_poster", lambda settings: (post, close))
    out = CliRunner().invoke(agent_app, ["ask-golden", "--cases", str(cases), "--min-pass", "3"])
    assert out.exit_code == 1
    assert "c0: pass [1 calls, $0.0010, 1.0 s]" in out.output
    assert "ask golden: 2/3 passed (min 3)" in out.output
    assert CliRunner().invoke(agent_app, ["ask-golden", "--cases", str(cases), "--min-pass", "2"]).exit_code == 0


async def test_the_meter_counts_model_calls_and_the_reads_that_run(tmp_path):
    import arp.agent.router as reading
    from arp.agent import loop as agent
    from arp.agent.router import TurnRouting
    from arp.standins import StandInLLMClient

    (tmp_path / "model").mkdir()
    (tmp_path / "model" / "TurnRouting.json").write_text(json.dumps({"output": {"route": "read", "standalone_question": "s", "reason": "r"}}))
    meter = golden.Meter()
    with golden.metered(meter):
        await StandInLLMClient(tmp_path).complete_structured(system="s", prompt="p", output_model=TurnRouting)
        agent.run_read(TurnRouting(route="read", capability="nope", args={"a": 1}, standalone_question="s", reason="r"), {}, "accepted", None)
    assert meter.calls == 1
    assert meter.reads == [{"capability": "nope", "args": {"a": 1}}]
    assert agent.run_read is reading.run_read  # put back
