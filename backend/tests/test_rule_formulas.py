"""Formula rules (spec rule-formulas, slice 1): the fixture both sentence writers share, the rows a rule reads and what a run stores."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from arp.checks.field_rules import schema_rules
from arp.checks.runner import CheckContext, check_record
from arp.core.rule_formula import FormulaError, example_facts, parse, rule_sentence, run_rule, write
from arp.domains.argus.projects.schema_copy import build_copy
from arp.extraction.routing import route
from arp.schemas.common import Citation, CompanyRef, DocType
from arp.schemas.datapoints import DataPointSchema, ExtractedField, FieldDefinition, FieldQuality
from arp.schemas.rules import FormulaRule

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "rule_formulas.json").read_text())
AT_MOST_THREE = {"left": {"field": "b"}, "op": "<=", "right": {"calc": "*", "args": [{"value": 3}, {"field": "t"}]}}


def _field(field_id: str, name: str, data_type="currency_amount", unit="EUR", **kw) -> FieldDefinition:
    return FieldDefinition(field_id=field_id, name=name, description="d", data_type=data_type, unit=unit, extraction_instructions="i", status="released", **kw)


FIXTURE_FIELDS = DataPointSchema(name="F", fields=[_field(**f) for f in FIXTURE["fields"]]).formula_fields()


def _schema(holder="b", **rule) -> DataPointSchema:
    rule = {"rule_id": "r1", "kind": "formula", "test": AT_MOST_THREE, **rule}
    fields = [
        _field("b", "Green capex"), _field("t", "Taxonomy-aligned capex"), _field("c", "Claims progress", "boolean", None),
        _field("s1", "Scope 1", "number", "tCO2e"), _field("s2", "Scope 2", "number", "tCO2e"), _field("g", "Total emissions", "number", "tCO2e")]
    body = [{**f.model_dump(), "rules": [rule]} if f.field_id == holder else f for f in fields]
    return DataPointSchema(schema_id="sch_f", name="F", version=1, fields=body)


def _tree(text: str) -> dict:
    return parse(text, _schema().formula_fields())


def _row(field_id: str, value, page=1, unit="EUR", period="2024-12-31", **kw) -> ExtractedField:
    number = value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
    citation = Citation(doc_id="d1", doc_type=DocType.ANNUAL_REPORT, quote="q", span_text="q", grounded=True, page=page)
    return ExtractedField(**{
        "field_id": field_id, "field_name": field_id, "value": value, "confidence": 0.95, "value_state": "found", "grounded": True, "period_end": period,
        "canonical_value": number, "canonical_unit": None if number is None else unit, "citations": [citation], **kw})


B, T = _row("b", 6e9, 88), _row("t", 1.9e9, 230)


async def _checked(schema: DataPointSchema, *rows: ExtractedField, holder="b", company: dict | None = None):
    """The stored result of rule r1 on the first row of `holder`, and whether it sends that row to review."""
    ref = CompanyRef(company_id="c1", name="A", **(company or {}))
    ctx = CheckContext(company=ref, issuer_key="k", schema=schema, documents_by_id={}, record_fields=list(rows))
    rows = await check_record(schema, list(rows), ctx)
    row = next(r for r in rows if r.field_id == holder)
    (result,) = [c for c in row.checks if c.check_id == "rule.r1"]
    to = route(row, FieldQuality(field_id=holder, version=1, first_audit_passed=True), next(f for f in schema.fields if f.field_id == holder))
    return result, "check:rule.r1" in to.reasons


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda c: c["name"])
def test_text_tree_sentence_and_examples_agree(case):  # AC-46
    rule = case["rule"]
    test, only_if = parse(case["formula"], FIXTURE_FIELDS), case["only_if_text"] and parse(case["only_if_text"], FIXTURE_FIELDS)
    assert (test, only_if) == (rule["test"], rule["only_if"])
    assert write(test, FIXTURE_FIELDS) == case["formula"] and (only_if and write(only_if, FIXTURE_FIELDS)) == case["only_if_text"]
    assert rule_sentence(test, only_if, rule["sectors"], FIXTURE_FIELDS) == case["sentence"]
    got = [run_rule(test, only_if, FIXTURE_FIELDS, example_facts(e["values"], FIXTURE_FIELDS)).outcome for e in case["examples"]]
    assert got == [e["expect"] for e in case["examples"]]


def test_chains_inside_chains_do_not_grow_without_end():
    """`a = b = c` keeps `b` twice: fifteen of them inside each other would already be 65,000 nodes."""
    text = "yes = [Claims progress] = yes"
    for _ in range(40):
        text = f"yes = ({text}) = yes"
    with pytest.raises(FormulaError, match="The formula is too long. Split it into two rules."):
        _tree(text)


async def test_a_broken_rule_sends_the_value_to_review():  # AC-31
    result, to_review = await _checked(_schema(), B, T)
    assert (result.outcome, result.severity, to_review) == ("fail", "warn", True)
    assert result.detail == (
        "Green capex is not larger than 3 × Taxonomy-aligned capex. Failed. "
        "Found Green capex = 6000000000 EUR (p. 88), Taxonomy-aligned capex = 1900000000 EUR (p. 230).")
    assert "reason" not in result.model_dump()


async def test_a_note_leaves_the_value_where_it_was_going():  # AC-32
    result, to_review = await _checked(_schema(if_broken="note"), B, T)
    assert (result.outcome, result.severity, to_review) == ("fail", "info", False)


@pytest.mark.parametrize("if_missing, outcome, to_review", [("not_checked", "not_applicable", False), ("review", "fail", True)])
async def test_a_missing_value_is_never_a_pass(if_missing, outcome, to_review):  # AC-33, AC-34
    result, went = await _checked(_schema(if_missing=if_missing), B)
    assert (result.outcome, result.severity, result.reason, went) == (outcome, "warn", "missing", to_review)
    assert result.detail == "Not checked. Not found: Taxonomy-aligned capex."


TWO_BASES = [_row("t", 1.9e9, basis="x"), _row("t", 2e9, basis="y")]


@pytest.mark.parametrize("others, reason, detail", [
    ([_row("t", 1.9e9, period="2023-12-31")], "missing", "Not found: Taxonomy-aligned capex."),  # AC-35
    (TWO_BASES, "several_values", "Several values for Taxonomy-aligned capex."),  # AC-37
    ([_row("t", 1.9e9, unit="USD")], "units_differ", "Units differ: EUR and USD."),  # AC-38
    ([_row("t", 1.9e9, canonical_value=None, canonical_unit=None)], "missing", "Not found: Taxonomy-aligned capex."),  # its unit could not be converted
    ([_row("t", 1.9e9, grounded=False)], "missing", "Not found: Taxonomy-aligned capex."),
])
async def test_a_value_that_cannot_be_used_leaves_the_rule_unchecked(others, reason, detail):
    result, _ = await _checked(_schema(), B, *others)
    assert (result.outcome, result.reason, result.detail) == ("not_applicable", reason, f"Not checked. {detail}")


async def test_a_value_without_a_period_and_one_of_the_same_basis_are_read():  # AC-36
    assert (await _checked(_schema(), B, _row("t", 1.9e9, period=None)))[0].outcome == "fail"
    assert (await _checked(_schema(), B.model_copy(update={"basis": "x"}), *TWO_BASES))[0].outcome == "fail"


@pytest.mark.parametrize("formula, only_if, detail", [
    ("falls([Scope 1], 3)", None, "Not checked. Not found: Scope 1."),  # AC-36b
    ("[Scope 1] <= year_before([Scope 1])", None, "Not checked. Not found: Scope 1."),  # AC-36c
    ("[Total emissions] > 0", "falls([Scope 1], 3)", "Not checked. Not found: Scope 1."),
    ("[Scope 1] <= [Total emissions]", "year_before([Scope 1]) = 8", None),  # the formula and its condition count separately
])
async def test_a_value_without_a_period_is_no_year_of_a_series(formula, only_if, detail):
    rows = [_row("s1", value, unit="tCO2e", period=period) for value, period in ((9, "2022-12-31"), (8, "2023-12-31"), (7, None))]
    schema = _schema("g", test=_tree(formula), **({"only_if": _tree(only_if)} if only_if else {}))
    result, _ = await _checked(schema, _row("g", 10, unit="tCO2e"), *rows, holder="g")
    assert (result.outcome, result.reason, result.detail) == (("not_applicable", "missing", detail) if detail else ("pass", None, result.detail))


async def test_a_total_adds_every_row_of_the_period():  # AC-38b
    rows = [_row("s1", 10, unit="tCO2e", basis="x"), _row("s1", 20, unit="tCO2e", basis="y"), _row("s1", 5, unit="tCO2e", period="2023-12-31")]
    result, _ = await _checked(_schema("g", test=_tree("total([Scope 1]) = 30")), _row("g", 1, unit="tCO2e"), *rows, holder="g")
    assert result.outcome == "pass"


async def test_a_reported_zero_is_a_value():  # AC-38c
    zero = _row("s1", None, unit=None, value_state="zero")
    rule = _tree("sum_found([Scope 1], [Scope 2]) <= [Total emissions]")
    assert (await _checked(_schema("g", test=rule), _row("g", 10, unit="tCO2e"), zero, holder="g"))[0].outcome == "pass"


@pytest.mark.parametrize("company, outcome", [
    ({"isic_code": "3510"}, "fail"), ({"isic_code": "2410"}, "not_applicable"),
    ({"isic_code": "2410", "activity_codes": ["3510"]}, "fail"), ({}, "fail")])
async def test_a_rule_for_some_sectors(company, outcome):  # AC-39
    result, _ = await _checked(_schema(sectors=["351"]), B, T, company=company)
    assert (result.outcome, result.reason) == (outcome, None)


@pytest.mark.parametrize("claims, outcome, reason", [(True, "fail", None), (False, "not_applicable", None), (None, "not_applicable", "missing")])
async def test_a_rule_with_a_condition(claims, outcome, reason):  # AC-40
    rows = [B, T] if claims is None else [B, T, _row("c", claims)]
    result, _ = await _checked(_schema(only_if=_tree("[Claims progress] = yes")), *rows)
    assert (result.outcome, result.reason) == (outcome, reason)


@pytest.mark.parametrize("formula, value, outcome", [
    ('contains([Strategy], "offset", "credit")', "We buy carbon Credits.", "pass"), ('contains([Strategy], "offset")', "We save energy.", "fail"),
    ('[Report date] >= "2025-01-01"', "2025-03-31", "pass"), ("year([Report date]) < 2025", "2025-03-31", "fail"),
])
async def test_a_rule_reads_a_text_or_a_date_of_a_report(formula, value, outcome):
    fields = [_field("x", "Strategy", "string", None)] if "Strategy" in formula else [_field("x", "Report date", "date", None)]
    test = parse(formula, DataPointSchema(name="F", fields=fields).formula_fields())
    holder = fields[0].model_copy(update={"rules": [FormulaRule(rule_id="r1", kind="formula", test=test)]})
    schema = DataPointSchema(schema_id="sch_f", name="F", version=1, fields=[holder])
    result, _ = await _checked(schema, _row("x", value, unit=None), holder="x")
    assert result.outcome == outcome


def test_a_rule_that_reads_its_own_field_lists_only_the_others():
    (rule,) = schema_rules(_schema())
    assert rule.reads == ("t",) and rule.sentence == "Green capex is not larger than 3 × Taxonomy-aligned capex"


def test_a_project_copy_renames_trees_and_example_keys():  # AC-30c
    before = _tree("[Green capex] > year_before([Green capex]) + [Taxonomy-aligned capex]")
    copy = build_copy("p1", "P", _schema(test=before, examples=[{"values": {"b": 3, "b@-1": 1, "t": 1}, "expect": "kept"}]))
    ids = {f.name: f.field_id for f in copy.fields}
    b, t = ids["Green capex"], ids["Taxonomy-aligned capex"]
    (rule,) = next(f for f in copy.fields if f.field_id == b).rules
    assert {b, t}.isdisjoint({"b", "t"}) and set(rule.examples[0].values) == {b, f"{b}@-1", t}
    assert write(rule.test, copy.formula_fields()) == "[Green capex] > year_before([Green capex]) + [Taxonomy-aligned capex]"


@pytest.mark.parametrize("rule, message", [
    ({"test": {**AT_MOST_THREE, "code": "x"}}, "code"),  # AC-26
    ({"test": {"left": {"field": "b"}, "op": "<=", "right": {"field": "nope"}}}, "No field “nope” in this schema."),
    ({"examples": [{"values": {"g": 1}, "expect": "kept"}]}, "Example 1 has a value the rule does not read: g."),
    ({"colour": "red"}, "colour"),
    ({"test": {}}, "does not fit here"),
    ({"only_if": {}}, "does not fit here"),
    ({"test": {"call": "falls", "field": "b", "years": 10**30}}, "does not fit here"),
    ({"sectors": [" "]}, "sectors"),
    ({"examples": [{"values": {"b": float("nan")}, "expect": "kept"}]}, "finite"),
])
def test_a_wrong_rule_is_not_accepted(rule, message):
    with pytest.raises(ValidationError, match=message):
        _schema(**rule)


KEPT, BROKEN = {"values": {"b": 2.4e9, "t": 1.9e9}, "expect": "kept"}, {"values": {"b": 6e9, "t": 1.9e9}, "expect": "broken"}
NAME = "Rule “Green capex is not larger than 3 × Taxonomy-aligned capex”"


@pytest.mark.parametrize("examples, problem", [
    ([KEPT, BROKEN], None),  # AC-30
    ([], f"{NAME} needs one example that is kept and one that is broken."),  # AC-28
    ([KEPT], f"{NAME} needs one example that is kept and one that is broken."),
    ([KEPT, {**KEPT, "expect": "broken"}], f"{NAME}: example 2 gives Kept, not Broken."),  # AC-29
    ([KEPT, BROKEN, {"values": {"b": 1}, "expect": "kept"}], f"{NAME}: example 3 gives Not checked, not Kept."),
])
def test_what_stands_against_a_release(examples, problem):
    assert _schema(examples=examples).release_problem() == problem
