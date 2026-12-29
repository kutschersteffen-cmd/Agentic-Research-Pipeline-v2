"""Spec esg-general-facts, slice 1: formula rules on the fields of an object type read the rows of one object."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from arp.checks.runner import CheckContext, check_record
from arp.core.rule_formula import parse
from arp.extraction.routing import route
from arp.schemas.common import CompanyRef
from arp.schemas.datapoints import DataPointSchema, ExtractedField, FieldDefinition, FieldQuality
from arp.schemas.object_types import ObjectType

GROUP, MARKET, LOCATION = ":level=group", ":s2=market", ":s2=location"
TYPES = [
    ObjectType(type_id="emissions", name="Emissions", description="d", search_queries=["Scope 1"]),
    ObjectType(type_id="target", name="Target", description="d", search_queries=["target"], dated=False),
]


def _field(field_id: str, name: str, object_type: str | None, unit: str | None = "tCO2e", **kw) -> FieldDefinition:
    return FieldDefinition(field_id=field_id, name=name, description="d", data_type="number", unit=unit, extraction_instructions="i", status="released",
                           object_type=object_type, **kw)


def _tree(text: str, *fields: FieldDefinition) -> dict:
    return parse(text, DataPointSchema(name="T", fields=list(fields), object_types=TYPES).formula_fields())


def _rule(rule_id: str, test: dict, examples: list | None = None, **kw) -> dict:
    return {"rule_id": rule_id, "kind": "formula", "test": test, "examples": examples if examples is not None else [], **kw}


BASE = [
    _field("s1", "Scope 1", "emissions", distinguish={"level": ["group", "segment", "site"]}),
    _field("s2", "Scope 2", "emissions", distinguish={"level": ["group", "segment", "site"], "s2": ["location", "market"]}),
    _field("s12", "Scope 1 and 2", "emissions", distinguish={"level": ["group", "segment", "site"], "s2": ["location", "market"]}),
    _field("base_year", "Base year", "target", unit=None),
    _field("target_year", "Target year", "target", unit=None),
    _field("flat", "Flat", None),
]
SUM = "[Scope 1 and 2] = [Scope 1] + [Scope 2]"
SUM_EXAMPLES = [{"values": {"s1": 100, "s2": 10, "s12": 110}, "expect": "kept"}, {"values": {"s1": 100, "s2": 10, "s12": 190}, "expect": "broken"}]
ORDER_EXAMPLES = [{"values": {"base_year": 2020, "target_year": 2030}, "expect": "kept"}, {"values": {"base_year": 2045, "target_year": 2040}, "expect": "broken"}]


def _schema(rules: dict[str, list[dict]] | None = None, **update: dict) -> DataPointSchema:
    """The spec's test schema T; `rules` by field id replaces the two standard rules, `update` by field id changes a field."""
    standard = {"s12": [_rule("sum", _tree(SUM, *BASE), SUM_EXAMPLES)],
                "target_year": [_rule("order", _tree("[Target year] > [Base year]", *BASE), ORDER_EXAMPLES)]}
    rules = {**standard, **(rules or {})}
    fields = [{**f.model_dump(mode="json"), "rules": rules.get(f.field_id, []), **update.get(f.field_id, {})} for f in BASE]
    return DataPointSchema.model_validate({"schema_id": "sch_t", "name": "T", "fields": fields, "object_types": [t.model_dump(mode="json") for t in TYPES]})


def test_the_test_schema_is_accepted_and_released():  # AC-1
    assert _schema().release_problem() is None


@pytest.mark.parametrize(("rules", "update", "message"), [
    ({}, {"s1": {"rules": [{"rule_id": "t", "kind": "threshold", "conditions": [{"field": "s2", "op": ">=", "value": 0}]}]}},  # AC-2
     "s1: a field of an object type has no rules except formulas"),
    ({"s12": [_rule("sum", {"left": {"field": "s12"}, "op": "=", "right": {"calc": "+", "args": [{"field": "s1"}, {"field": "base_year"}]}})]}, {},  # AC-3
     "s12: rule sum: reads base_year, which is not a field of the object type emissions"),
    ({"s12": [_rule("sum", {"left": {"field": "s12"}, "op": ">=", "right": {"value": 0}}, only_if={"call": "found", "field": "flat"})]}, {},  # AC-4
     "s12: rule sum: reads flat, which is not a field of the object type emissions"),
    ({"s12": [_rule("sum", {"left": {"field": "s12"}, "op": ">=", "right": {"call": "total", "field": "s1"}})]}, {},  # AC-5
     "s12: rule sum: total(…) does not work in an object type"),
    ({"s12": [_rule("sum", {"left": {"field": "s12"}, "op": ">=", "right": {"value": 0}}, only_if={"call": "answer", "question": "Does the report include all sites?"})]}, {},  # AC-6
     "s12: rule sum: a question to the report does not work in an object type"),
    ({}, {"s1": {"xbrl_tags": ["x"]}}, "s1: a field of an object type has no xbrl_tags"),  # AC-7
])
def test_a_rule_that_does_not_fit_an_object_is_refused(rules, update, message):
    with pytest.raises(ValidationError) as caught:
        _schema(rules, **update)
    assert message in str(caught.value)


def _row(field_id: str, value, slug="group", answers=GROUP, period="2025-12-31") -> ExtractedField:
    spec = next(f for f in BASE if f.field_id == field_id)
    return ExtractedField(
        field_id=field_id, field_name=spec.name, value=value, confidence=0.95, value_state="found", grounded=True, period_end=period,
        canonical_value=float(value), canonical_unit=spec.unit, basis=f"object:{spec.object_type}:{slug}{answers}", object_type=spec.object_type, object_name=slug)


async def _check(schema: DataPointSchema, holder: str, rule_id: str, *rows: ExtractedField, which: int = 0):
    """The stored check `rule.<rule_id>` on the `which`-th row of `holder`, and the route reasons of that row."""
    ctx = CheckContext(company=CompanyRef(company_id="c1", name="A"), issuer_key="k", schema=schema, documents_by_id={}, record_fields=list(rows))
    checked = await check_record(schema, list(rows), ctx)
    row = [r for r in checked if r.field_id == holder][which]
    (result,) = [c for c in row.checks if c.check_id == f"rule.{rule_id}"]
    spec = next(f for f in schema.fields if f.field_id == holder)
    return result, route(row, FieldQuality(field_id=holder, version=1, first_audit_passed=True), spec)


def _emissions(total, total_answers=MARKET) -> list[ExtractedField]:
    return [_row("s1", 100), _row("s2", 10, answers=GROUP + MARKET), _row("s2", 90, answers=GROUP + LOCATION), _row("s12", total, answers=GROUP + total_answers)]


async def test_a_sum_reads_the_values_of_its_own_distinctions():  # AC-8
    result, _ = await _check(_schema(), "s12", "sum", *_emissions(110))
    assert result.outcome == "pass"


async def test_a_broken_sum_goes_to_review():  # AC-9
    result, routed = await _check(_schema(), "s12", "sum", *_emissions(190))
    assert result.outcome == "fail" and "check:rule.sum" in routed.reasons and routed.kind == "review"


async def test_a_total_that_does_not_say_which_scope_2_it_adds_is_not_checked():  # AC-10
    result, _ = await _check(_schema(), "s12", "sum", *_emissions(110, total_answers=""))
    assert (result.outcome, result.reason) == ("not_applicable", "several_values")


async def test_rows_of_other_objects_and_other_levels_are_not_read():  # AC-11
    rows = [*_emissions(110), _row("s1", 999, "plant-a", ":level=site"), _row("s1", 999, "group", ":level=segment")]
    result, _ = await _check(_schema(), "s12", "sum", *rows)
    assert result.outcome == "pass"


async def test_a_target_is_compared_with_its_own_base_year():  # AC-12
    rows = [_row("target_year", 2030, "a", ""), _row("base_year", 2020, "a", ""), _row("target_year", 2040, "b", ""), _row("base_year", 2045, "b", "")]
    assert [(await _check(_schema(), "target_year", "order", *rows, which=i))[0].outcome for i in (0, 1)] == ["pass", "fail"]


async def test_a_target_without_its_base_year_is_not_checked_against_another_targets():  # AC-13
    rows = [_row("target_year", 2030, "a", ""), _row("base_year", 2045, "b", "")]
    result, _ = await _check(_schema(), "target_year", "order", *rows)
    assert (result.outcome, result.reason) == ("not_applicable", "missing")


async def test_found_is_true_only_for_a_row_of_the_same_object():  # AC-14
    schema = _schema({"target_year": [_rule("has_base", _tree("found([Base year])", *BASE), [
        {"values": {"base_year": 2020}, "expect": "kept"}, {"values": {}, "expect": "broken"}])]})
    rows = [_row("target_year", 2030, "a", ""), _row("base_year", 2045, "b", "")]
    assert (await _check(schema, "target_year", "has_base", *rows))[0].outcome == "fail"


async def test_a_year_before_is_looked_up_for_the_same_object_only():  # AC-15
    jump = _rule("jump", _tree("[Scope 1] <= 5 * year_before([Scope 1])", *BASE), [
        {"values": {"s1": 100, "s1@-1": 100}, "expect": "kept"}, {"values": {"s1": 600, "s1@-1": 100}, "expect": "broken"}])
    rows = [_row("s1", 100), _row("s1", 1, "plant-a", ":level=site", period="2024-12-31")]
    result, _ = await _check(_schema({"s1": [jump]}), "s1", "jump", *rows)
    assert (result.outcome, result.reason) == ("not_applicable", "missing")


async def test_a_rule_on_a_field_without_an_object_type_still_sees_every_object():  # AC-16
    cross = _rule("cross", _tree("[Flat] >= [Scope 1]", *BASE), [
        {"values": {"flat": 5, "s1": 1}, "expect": "kept"}, {"values": {"flat": 1, "s1": 5}, "expect": "broken"}])
    rows = [_row("flat", 5, "", ""), _row("s1", 1), _row("s1", 2, "plant-a", ":level=site")]
    result, _ = await _check(_schema({"flat": [cross]}), "flat", "cross", *rows)
    assert (result.outcome, result.reason) == ("not_applicable", "several_values")


async def test_rows_of_one_basis_still_win_without_object_types():  # AC-17
    spec = [_field("total", "Total", None, "EUR"), _field("a", "Part A", None, "EUR"), _field("b", "Part B", None, "EUR")]
    rule = _rule("r", parse("[Total] = [Part A] + [Part B]", DataPointSchema(name="P", fields=spec).formula_fields()), [
        {"values": {"total": 30, "a": 10, "b": 20}, "expect": "kept"}, {"values": {"total": 31, "a": 10, "b": 20}, "expect": "broken"}])
    schema = DataPointSchema.model_validate({"schema_id": "sch_p", "name": "P", "fields": [{**spec[0].model_dump(mode="json"), "rules": [rule]}, *spec[1:]]})

    def row(field_id, value, basis):
        return ExtractedField(field_id=field_id, field_name=field_id, value=value, confidence=1, value_state="found", grounded=True, period_end="2025-12-31",
                              canonical_value=float(value), canonical_unit="EUR", basis=basis)

    rows = [row("total", 30, "reported"), row("a", 10, "reported"), row("a", 99, "restated"), row("b", 20, "reported")]
    assert (await _check(schema, "total", "r", *rows))[0].outcome == "pass"


def test_a_formula_that_applies_during_extraction_is_named_in_the_question_of_its_field():
    from arp.extraction.second_reading import rules_to_keep, with_rules

    schema = _schema(s12={"during_extraction": ["rule:sum"]})
    (rule,) = rules_to_keep(schema)["s12"]
    field = next(f for f in schema.fields if f.field_id == "s12")
    assert "Rules this answer must keep:" in with_rules(field, [rule]).extraction_instructions
