"""Gathering for Present decks (spec presentation-agent, slice 1): sources, Board blocks and read calls into one request."""
from __future__ import annotations

import pytest

from arp.agent import read_args, sandbox
from arp.agent.presentation import gather as gather_mod
from arp.agent.presentation.gather import _SYSTEM, GatherPlan, PresentationIn, _Gathered, brief_title, gather
from arp.agent.presentation.sources import Source
from arp.core.auth import Principal
from arp.schemas.reporting import OutputFormat

ALICE = Principal(user_id="alice", name="alice", role="analyst")


def _plan(*reads) -> GatherPlan:
    return GatherPlan.model_validate({"reads": [{"capability_id": c, "args": a} for c, a in reads]})


@pytest.fixture(autouse=True)
def no_metric_registry(monkeypatch):
    monkeypatch.setattr(read_args, "_registered_metrics", list)  # name resolution needs the wired registry, not these tests


@pytest.fixture
def fake_reads(monkeypatch):
    calls = []

    async def fake(capability_id, args, principal):
        calls.append(capability_id)
        return {"rows": [{"a": 1}]} if capability_id == "query_operations" else {"value": 1.0}

    monkeypatch.setattr(sandbox, "call_capability", fake)
    return calls


async def test_only_the_first_four_allowed_reads_run(fake_llm, fake_reads):  # AC-4b
    ops, agg = {"target": "issues"}, {"metric_id": "m"}
    plan = _plan(*[("query_operations", ops)] * 3, *[("aggregate_holdings", agg)] * 3)
    request, _ = await gather(PresentationIn(prompt="x"), None, fake_llm({"GatherPlan": [plan]}), ALICE)
    assert fake_reads == ["query_operations"] * 3 + ["aggregate_holdings"]
    assert [(d.dataset_id, len(d.rows)) for d in request.datasets] == [(f"query_operations_{n}", 1) for n in (1, 2, 3)]
    assert "Source: aggregate_holdings 1" in request.qualitative_notes.splitlines()


async def test_heavy_capabilities_are_never_run(fake_llm, fake_reads):  # AC-5
    plan = _plan(("universe_build", {}), ("extraction", {}), ("portfolio_exposure", {"question": "q"}))
    request, _ = await gather(PresentationIn(prompt="x"), None, fake_llm({"GatherPlan": [plan]}), ALICE)
    assert fake_reads == [] and request.datasets == [] and request.qualitative_notes == ""


async def test_request_shape_from_the_brief(fake_llm):  # AC-1b
    body = PresentationIn(prompt="Q3 climate update\nmore detail", theme="dark", profile="executive", max_slides=5)
    request, _ = await gather(body, None, fake_llm({"GatherPlan": [GatherPlan()]}), ALICE)
    assert request.title == "Q3 climate update" and request.goal == body.prompt
    assert request.layout.output_format == OutputFormat.HOUSE_DECK and request.layout.theme == "dark"
    assert (request.deck.profile, request.deck.max_slides, request.deck.purpose) == ("executive", 5, "recommendation")


def test_title_is_the_first_line_cut_to_80_characters():
    assert brief_title("a" * 100 + "\nb") == "a" * 80


async def test_board_blocks_in_position_order(fake_llm):  # AC-4c
    blocks = [
        {"id": "b1", "kind": "table", "source": {"columns": ["n", "v"], "rows": [["A", 10], ["B", 20]]}},
        {"id": "b2", "kind": "note", "source": "Scope 1 fell"},
        {"id": "b3", "kind": "table", "source": {"columns": ["n"], "live": "/runs/x"}},
        {"id": "b4", "kind": "chart", "source": {"data": {"values": [{"x": 1}]}}},
        {"id": "b5", "kind": "flow", "source": {"steps": ["a"]}},
    ]
    source = Source("exploration", "e1", result={"rows": [{"k": "v"}]}, blocks=blocks)
    request, _ = await gather(PresentationIn(prompt="x"), source, fake_llm({"GatherPlan": [GatherPlan()]}), ALICE)
    by_id = {d.dataset_id: d for d in request.datasets}
    assert list(by_id) == ["exploration_e1", "board_b1", "board_b4"]
    assert by_id["board_b1"].name == "board_b1" and by_id["board_b1"].rows == [{"n": "A", "v": 10}, {"n": "B", "v": 20}]
    lines = request.qualitative_notes.splitlines()
    assert "Source: board b2" in lines and "Scope 1 fell" in lines
    assert "Source: board b3 (live table, not imported)" in lines
    assert 'Source: board b5' in lines and '{"steps": ["a"]}' in lines


async def test_exploration_result_without_rows_is_text(fake_llm):
    source = Source("exploration", "e1", result={"answer": 3})
    request, _ = await gather(PresentationIn(prompt="x"), source, fake_llm({"GatherPlan": [GatherPlan()]}), ALICE)
    assert request.datasets == [] and request.qualitative_notes == 'Source: exploration e1\n{"answer": 3}'


def _add(value):
    g = _Gathered(PresentationIn(prompt="x"))
    g.add_value("d", "Source: x", value)
    return g


def test_first_list_of_dicts_in_a_value_becomes_the_dataset():  # AC-35
    g = _add({"top10": [{"name": "SAP", "weight_pct": 11.77}]})
    assert [(d.dataset_id, list(d.rows[0])) for d in g.datasets] == [("d", ["name", "weight_pct"])]


def test_scalar_keys_next_to_the_rows_become_one_note():  # AC-36
    g = _add({"rows": [{"a": 1}], "n": 2, "ok": True, "gone": None, "more": {"x": 1}})
    assert len(g.datasets[0].rows) == 1 and g.notes == ["Source: x\nn: 2\nok: True"]


def test_a_bare_list_and_non_scalar_siblings_add_no_note():  # AC-37, AC-45
    assert _add([{"a": 1}]).notes == [] and _add({"rows": [{"a": 1}], "provenance": {}}).notes == []


def test_a_provenance_column_is_not_a_dataset_column():  # S2-07: it was raw JSON handed to the storyline model
    g = _add([{"key": "Financials", "value": 12.5, "provenance": {"trust_floor": "accepted", "as_of": "2026-11-02"}}])
    assert list(g.datasets[0].rows[0]) == ["key", "value"]


def test_rows_key_wins_over_an_earlier_list():
    g = _add({"other": [{"z": 1}], "rows": [{"a": 1}]})
    assert list(g.datasets[0].rows[0]) == ["a"]


async def test_ask_answer_and_plan_runs(fake_llm):  # AC-4d, AC-4e
    llm = fake_llm({"GatherPlan": [GatherPlan(), GatherPlan()]})
    ask, _ = await gather(PresentationIn(prompt="x"), Source("ask", "a1", answer="Scope 1 fell 12%"), llm, ALICE)
    assert ask.qualitative_notes == "Source: ask a1\nScope 1 fell 12%"
    plan, _ = await gather(PresentationIn(prompt="x", run_refs=[{"kind": "run", "ref_id": "run_1"}]),
                           Source("plan", "pl_1", run_ids=["run_1", "run_2"]), llm, ALICE)
    assert [r.ref_id for r in plan.run_refs] == ["run_1", "run_2"]


async def test_read_args_are_resolved_before_the_read_runs(fake_llm, monkeypatch):  # AC-31
    seen = []

    def resolve(capability_id, args, principal):
        return {**args, "company_ids": ["c-uuid"]}

    async def fake(capability_id, model, principal):
        seen.append(model.company_ids)
        return {"rows": [{"a": 1}]}

    monkeypatch.setattr(gather_mod, "resolve_read_args", resolve)
    monkeypatch.setattr(sandbox, "call_capability", fake)
    plan = _plan(("query_facts", {"company_ids": ["RWE"], "field_ids": ["x"]}))
    request, _ = await gather(PresentationIn(prompt="x"), None, fake_llm({"GatherPlan": [plan]}), ALICE)
    assert seen == [["c-uuid"]] and [(d.dataset_id, d.name) for d in request.datasets] == [("query_facts_1", "ARP company data")]


async def test_a_deck_by_company_gets_names_instead_of_ids(fake_llm, monkeypatch):
    seen = []

    async def fake(capability_id, model, principal):
        seen.append(model.include_names)
        return {"value": 100.0, "groups": [{"key": "c-uuid", "label": "SAP", "value": 11.8}, {"key": "Energy", "label": None, "value": 5.0}]}

    monkeypatch.setattr(gather_mod, "resolve_read_args", lambda capability_id, args, principal: args)
    monkeypatch.setattr(sandbox, "call_capability", fake)
    plan = _plan(("aggregate_holdings", {"metric_id": "portfolio_weight_pct", "group_by": "company_id"}))
    request, _ = await gather(PresentationIn(prompt="x"), None, fake_llm({"GatherPlan": [plan]}), ALICE)
    [data] = request.datasets
    assert seen == [True] and "SAP" in str(data.rows) and "c-uuid" not in str(data.rows) and "Energy" in str(data.rows)
    assert "value: 100.0" in request.qualitative_notes


async def test_a_name_that_matches_nothing_is_a_note(fake_llm, fake_reads, monkeypatch):  # AC-40
    def refuse(capability_id, args, principal):
        raise read_args.ReadArgError('No company matches "Zzyzx".')

    monkeypatch.setattr(gather_mod, "resolve_read_args", refuse)
    plan = _plan(("query_facts", {"company_ids": ["Zzyzx"]}))
    request, _ = await gather(PresentationIn(prompt="x"), None, fake_llm({"GatherPlan": [plan]}), ALICE)
    assert fake_reads == [] and '(read not run: No company matches "Zzyzx".)' in request.qualitative_notes


async def test_gather_prompt_names_the_portfolios_and_says_names_work(fake_llm, monkeypatch):  # AC-32, AC-43
    monkeypatch.setattr(gather_mod, "portfolios_line", lambda: "Portfolios: portfolio_dax = DAX")
    llm = fake_llm({"GatherPlan": [GatherPlan()]})
    await gather(PresentationIn(prompt="x"), None, llm, ALICE)
    assert llm.prompts[0].endswith("\nPortfolios: portfolio_dax = DAX")
    assert "Companies, portfolios and metrics may be given by name.\n" in _SYSTEM
    assert '"portfolio_ids": ["<portfolio id or name>", ...] | null' in _SYSTEM


async def test_gather_prompt_has_no_portfolios_line_without_portfolios(fake_llm, monkeypatch):
    monkeypatch.setattr(gather_mod, "portfolios_line", lambda: "")
    llm = fake_llm({"GatherPlan": [GatherPlan()]})
    await gather(PresentationIn(prompt="x"), None, llm, ALICE)
    assert "Portfolios:" not in llm.prompts[0]


async def test_a_refused_read_is_asked_for_again_with_the_reason(fake_llm, monkeypatch):
    async def call(capability_id, args, principal):
        if args.metric_id != "green_capex":
            raise sandbox.CapabilityRefused(400, "unknown field or metric: capex_green")
        return {"rows": [{"company": "RWE", "value": 33.7262, "share": 0.00417}]}

    monkeypatch.setattr(sandbox, "call_capability", call)
    monkeypatch.setattr(gather_mod, "similar_metrics_suffix", lambda error: ". Metrics with a similar name: green_capex (Green CapEx)")
    llm = fake_llm({"GatherPlan": [_plan(("aggregate_holdings", {"metric_id": "capex_green"})),
                                   _plan(("aggregate_holdings", {"metric_id": "green_capex"}))]})
    request, _ = await gather(PresentationIn(prompt="x"), None, llm, ALICE)
    assert request.datasets[0].rows == [{"company": "RWE", "value": 33.7262, "share": 0.00417}]
    assert "not run" not in request.qualitative_notes


async def test_a_read_refused_twice_is_named_in_the_notes(fake_llm, monkeypatch):
    async def call(capability_id, args, principal):
        raise sandbox.CapabilityRefused(400, "no such metric")

    monkeypatch.setattr(sandbox, "call_capability", call)
    plan = _plan(("aggregate_holdings", {"metric_id": "m"}))
    request, _ = await gather(PresentationIn(prompt="x"), None, fake_llm({"GatherPlan": [plan, plan]}), ALICE)
    assert request.qualitative_notes == "Source: aggregate_holdings 1\n(read not run: no such metric)"


async def _metric_m_is_refused(capability_id, args, principal):
    if getattr(args, "metric_id", "") == "m":
        raise sandbox.CapabilityRefused(400, "no such metric")
    return {"rows": [{"a": 1}]}


GOOD, BAD, FIXED = [("aggregate_holdings", {"metric_id": i}) for i in ("good", "m", "fixed")]
NOTE = "Source: aggregate_holdings 2\n(read not run: no such metric)"


async def test_a_failing_second_plan_keeps_the_first_reads(fake_llm, monkeypatch):
    monkeypatch.setattr(sandbox, "call_capability", _metric_m_is_refused)
    llm = fake_llm({"GatherPlan": [_plan(GOOD, BAD)]})  # no answer left for the second call: it raises
    request, _ = await gather(PresentationIn(prompt="x"), None, llm, ALICE)
    assert len(request.datasets) == 1 and request.qualitative_notes == NOTE


async def test_a_second_plan_that_repeats_a_good_read_still_runs_the_corrected_one(fake_llm, monkeypatch):
    seen = []

    async def call(capability_id, args, principal):
        seen.append(args.metric_id)
        return await _metric_m_is_refused(capability_id, args, principal)

    monkeypatch.setattr(sandbox, "call_capability", call)
    request, _ = await gather(PresentationIn(prompt="x"), None, fake_llm({"GatherPlan": [_plan(GOOD, BAD), _plan(GOOD, FIXED)]}), ALICE)
    assert seen == ["good", "m", "fixed"] and len(request.datasets) == 2 and request.qualitative_notes == ""


async def test_a_refused_read_the_model_leaves_out_is_named(fake_llm, monkeypatch):
    monkeypatch.setattr(sandbox, "call_capability", _metric_m_is_refused)
    request, _ = await gather(PresentationIn(prompt="x"), None, fake_llm({"GatherPlan": [_plan(GOOD, BAD), _plan()]}), ALICE)
    assert request.qualitative_notes == NOTE


async def test_board_numbers_stay_as_they_are(fake_llm):
    source = Source("exploration", "e1", blocks=[{"id": "b", "kind": "table", "source": {"columns": ["v"], "rows": [[1.2345]]}}])
    request, _ = await gather(PresentationIn(prompt="x"), source, fake_llm({"GatherPlan": [GatherPlan()]}), ALICE)
    assert request.datasets[0].rows == [{"v": 1.2345}]
