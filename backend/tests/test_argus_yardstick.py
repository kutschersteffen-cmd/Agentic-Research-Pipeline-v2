"""The project's yardstick and what the calibration agent proposes from its errors: pure parts, with a scripted model."""

from __future__ import annotations

import asyncio

import pytest

from arp.argus.profiles import AppSettings
from arp.domains.argus.projects.gain import Gain, gain_of
from arp.domains.argus.projects.improve import Advice, FieldAdvice, together, unit_ideas, wording_ideas
from arp.domains.argus.projects.measure import Measured
from arp.domains.argus.projects.rules import DraftRules
from arp.domains.argus.projects.tools import Tried, tool_ideas
from arp.domains.argus.projects.yardstick import CheckedFact, Finding, Tally, compare
from arp.platform.llm.base import LLMUsage
from arp.schemas.datapoints import DataPointSchema, FieldDefinition
from arp.schemas.object_types import ObjectType

USE = ObjectType(type_id="use", name="Use of proceeds", description="A category.", search_queries=["use of proceeds"])


def _field(field_id: str, unit: str | None = "EUR", **kw) -> FieldDefinition:
    return FieldDefinition(**{"field_id": field_id, "name": field_id, "description": "d", "data_type": "currency_amount" if unit else "string", "unit": unit,
                              "extraction_instructions": "i", "object_type": "use", **kw})


SCHEMA = DataPointSchema(schema_id="s", name="s", fields=[_field("amount"), _field("total")], object_types=[USE])


def _fact(value, page=3, *, field_id="amount", company="c1", unit="EUR", n=0, **kw) -> CheckedFact:
    return CheckedFact(fact_id=f"{company}-{field_id}-{value}-{n}", company_id=company, field_id=field_id, value=value, unit=unit, page=page,
                       checked_by="u-1", **kw)


def _row(value, canonical=None, *, field_id="amount", unit="EUR", page=3, reasons=(), **kw) -> dict:
    return {"field_id": field_id, "value": value, "unit": unit, "canonical_value": canonical, "canonical_unit": "EUR" if canonical else None,
            "citations": [{"page": page}], "review_reasons": list(reasons), **kw}


def _trace(*pages: int) -> dict:
    return {"fields": {"amount": {"passages": [{"page_start": p, "page_end": p} for p in pages]}}}


def _causes(rows, facts, pages=(3,), chars=None) -> list[str]:
    found = compare(SCHEMA.fields, {"c1": rows}, facts, {"c1": _trace(*pages)}, {"c1": chars or {}})
    return [f.cause for f in found.findings]


def test_a_right_value_is_found_and_only_a_sure_one_needs_nobody():
    found = compare(SCHEMA.fields, {"c1": [_row(5, 5e6), _row(7, 7e6, reasons=["verifier_disagrees"])]}, [_fact(5e6), _fact(7e6)])
    assert found.total == Tally(found=2, right=2, sure_right=1)
    assert [f.cause for f in found.findings] == ["unsure"]


@pytest.mark.parametrize(("rows", "fact", "pages", "chars", "cause"), [
    ([], _fact(5e6), (3,), None, "value_missed"),
    ([], _fact(5e6), (4,), None, "page_not_found"),
    ([], _fact(5e6), (4,), {3: 12}, "picture_page"),
    ([_row(5, unit="EURm")], _fact(5e6), (3,), None, "unit"),
    ([_row(5, 5e6, qualifiers=["level=bond"])], _fact(5e6, answers={"level": "portfolio"}), (3,), None, "wrong_answer"),
    ([_row(5, 5e6, period_end="2024-12-31")], _fact(5e6, year=2025), (3,), None, "wrong_year"),
    ([_row(5, 5e6)], _fact(5e6, right=False), (3,), None, "wrong_value"),
])
def test_every_error_has_its_cause(rows, fact, pages, chars, cause):
    assert _causes(rows, [fact], pages, chars) == [cause]


def test_a_value_nobody_checked_is_neither_right_nor_wrong():
    found = compare(SCHEMA.fields, {"c1": [_row(5, 5e6), _row(9, 9e6)]}, [_fact(5e6)])
    assert found.total == Tally(found=1, right=1, sure_right=1, unchecked=1, sure_unchecked=1) and found.unchecked == [("c1", 1)]


@pytest.mark.parametrize(("row", "wrong"), [
    ({}, True), ({"object_name": "Wind"}, False), ({"canonical_unit": "USD"}, False), ({"qualifiers": ["level=bond"]}, False), ({"period_end": "2024-12-31"}, False),
])
def test_another_number_for_the_same_object_is_wrong_and_not_only_missing(row, wrong):
    fact = _fact(5e6, name="Solar (PV)", year=2025, answers={"level": "portfolio"})
    found = compare(SCHEMA.fields, {"c1": [_row(9, 9e6, **{"object_name": "Solar (PV)", **row})]}, [fact])
    assert (found.total.wrong, found.total.unchecked, found.total.missed) == (int(wrong), int(not wrong), 1)
    assert ("wrong_value" in [f.cause for f in found.findings]) == wrong


def test_the_same_amount_twice_needs_two_rows():
    assert _causes([_row(5, 5e6)], [_fact(5e6, n=1), _fact(5e6, n=2)]) == ["value_missed"]


# --- units ---


def test_a_misread_unit_becomes_one_reading_for_every_amount():
    found = compare(SCHEMA.fields, {"c1": [_row(5, unit="EURm"), _row(6, unit="EURm")]}, [_fact(5e6), _fact(6e6)])
    [idea] = unit_ideas(SCHEMA, found.findings)
    config = {"check_config": {"unit_texts": {"m": "million"}}}
    assert idea.kind == "unit_text" and idea.change == {"rules": {"fields": {"amount": config, "total": config}}}
    DraftRules.model_validate(idea.change["rules"])


def test_what_a_dollar_sign_stands_for_is_never_generalised():
    found = compare(SCHEMA.fields, {"c1": [_row(5e6, unit="$")]}, [_fact(5e6, unit="USD")])
    assert [f.cause for f in found.findings] == ["unit"] and unit_ideas(SCHEMA, found.findings) == []


def test_a_unit_the_values_disagree_on_is_not_proposed():
    found = compare(SCHEMA.fields, {"c1": [_row(5, unit="units"), _row(6, unit="units")]}, [_fact(5e6), _fact(6e3)])
    assert unit_ideas(SCHEMA, found.findings) == []


# --- wording ---


class _Model:
    def __init__(self, advice: Advice) -> None:
        self.advice, self.prompts = advice, []

    async def complete_structured(self, *, prompt, **_):
        self.prompts.append(prompt)
        return self.advice, LLMUsage(model="gemini-helium", input_tokens=1_000_000)


def _advice(text: str, queries=None) -> Advice:
    return Advice(fields=[FieldAdvice(field_id="amount", diagnosis="Rows were left out.", extraction_instructions=text)], search_queries=queries)


def _wording(advice: Advice, facts, rows=(), pages=(3,)):
    model = _Model(advice)
    found = compare(SCHEMA.fields, {f.company_id: list(rows) for f in facts}, facts, {f.company_id: _trace(*pages) for f in facts})
    ideas, cost = asyncio.run(wording_ideas(SCHEMA, found, facts, {"c1": "Acme"}, lambda c, p: f"page text of {c}", model))
    return ideas, cost, model


def test_an_instruction_is_proposed_from_the_errors_and_costs_what_the_call_costs():
    ideas, cost, model = _wording(_advice("Every row counts."), [_fact(5e6, name="Rail")])
    assert [(i.kind, i.field_id, i.change) for i in ideas] == [
        ("instruction", "amount", {"rules": {"fields": {"amount": {"extraction_instructions": "Every row counts."}}}})]
    assert cost == pytest.approx(1.5) and 'for "Rail"' in model.prompts[0]


@pytest.mark.parametrize("text", ["Take 5,000,000 for rail.", "Read the table of Acme."])
def test_a_wording_that_only_fits_the_examples_is_dropped(text):
    assert _wording(_advice(text), [_fact(5e6, quote="Rail 5,000,000")])[0] == []


def test_held_out_values_never_reach_the_model():
    ideas, _, model = _wording(_advice("Every row counts."), [_fact(5e6, held_out=True)])
    assert ideas == [] and model.prompts == []


def test_search_terms_change_only_when_a_page_was_not_found():
    advice = Advice(search_queries=["allocation report"], search_diagnosis="Other words.")
    assert _wording(advice, [_fact(5e6)])[0] == []
    [idea] = _wording(advice, [_fact(5e6)], pages=(9,))[0]
    assert idea.kind == "search_terms" and idea.change == {"rules": {"object_types": {"use": {"search_queries": ["allocation report"]}}}}


def test_all_ideas_fit_into_one_variant():
    ideas = [*_wording(_advice("Every row counts.", ["allocation report"]), [_fact(5e6)], pages=(9,))[0],
             *unit_ideas(SCHEMA, compare(SCHEMA.fields, {"c1": [_row(5, unit="EURm")]}, [_fact(5e6)]).findings)]
    rules = DraftRules.model_validate(together(ideas)["rules"])
    assert rules.fields["amount"].extraction_instructions and rules.fields["amount"].check_config and rules.object_types["use"].search_queries


# --- tools ---

USED = AppSettings(parser="text", search="words", reranker="off", rerank_candidates=20, model="a", verifier_model="b", adjudicator_model="b",
                   reading="pages", pages_per_field=6, read_together="groups", fields_per_call=30, ask_again=True, second_model=None, critical_review=False, quote_match=0.92,
                   tagged_first=True, vision_model="b")


def _measured(found: int, right: int, cost: float, *, of=100, sure_wrong=0, reused=False) -> Measured:
    return Measured(run_id="r", reused_answers=reused, companies=4, fields={}, causes={}, cost_usd=cost, seconds=60,
                    learning=Tally(found=found, missed=of - found, right=right, wrong=of - right, sure_wrong=sure_wrong))


def _gain(current: Measured, candidate: Measured, companies: int = 4) -> Gain:
    """Every value more is one newly right, every value fewer one lost."""
    more = candidate.learning.found - current.learning.found
    facts = [CheckedFact(fact_id=str(n), company_id=f"c{n % companies}", field_id="f", value=1.0, checked_by="u") for n in range(abs(more))]
    wrong = [Finding(cause="value_missed", company_id=f.company_id, field_id="f", fact_id=f.fact_id, expected="1") for f in facts]
    return gain_of(facts, wrong if more > 0 else [], wrong if more < 0 else [], more_sure_wrong=0, nth=1)


def _tools(current: Measured, candidate: Measured, causes=None) -> list[str]:
    tried = [Tried(workbench_id="w", change={"parser": "hybrid"}, current=current, candidate=candidate, gain=_gain(current, candidate))]
    return [f"{i.kind}: {i.sentence}" for i in tool_ideas(tried, USED, causes or {})]


@pytest.mark.parametrize(("candidate", "why"), [
    (_measured(90, 95, 2.0), "It reads more of the checked values right"), (_measured(80, 95, 0.7), "It is as accurate and costs less")])
def test_a_tool_is_recommended_only_from_a_measured_gain(candidate, why):
    assert _tools(_measured(80, 95, 1.0), candidate) == [f"tools: Use PDF reader hybrid. {why}."]


@pytest.mark.parametrize("candidate", [
    _measured(80, 95, 0.9), _measured(95, 90, 1.0), _measured(90, 95, 1.0, sure_wrong=1), _measured(9, 9, 0.1, of=10), _measured(80, 95, 0.0, reused=True),
    _measured(83, 95, 1.0)],
    ids=["no gain", "more found but less right", "a wrong value nobody would see", "too few values", "cheap only because answers were reused", "three more right may be luck"])
def test_no_tool_is_recommended(candidate):
    assert _tools(_measured(80, 95, 1.0), candidate) == []


def test_a_comparison_is_suggested_where_the_errors_point_at_a_tool_nobody_compared():
    causes = {"page_not_found": 7, "value_missed": 3}
    assert _tools(_measured(80, 95, 1.0), _measured(80, 95, 1.0), causes) == [  # the parser was compared already
        "tools_to_try: Compare search words and meaning with what the project uses now. Not measured yet."]
