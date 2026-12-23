"""Trying a rule formula while it is written (spec rule-formulas): what it means, what it reads and what it says about examples.
Nothing is stored and no model is called."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from arp.api.auth import Principal, require_role
from arp.core.rule_formula import (
    MAX_CHARACTERS,
    FormulaError,
    FormulaField,
    Outcome,
    Reason,
    Tree,
    example_facts,
    parse,
    reads,
    rule_sentence,
    run_rule,
    write,
)
from arp.schemas.datapoints import DataPointSchema
from arp.schemas.rules import FormulaRule

router = APIRouter(prefix="/api/extraction/rules/formula", tags=["extraction"])


class TriedExample(BaseModel):
    values: dict[str, bool | float | str | list[float]] = Field(default={}, description="By the `key` of `reads`; others are ignored.")


class FormulaCheck(BaseModel):
    schema_: DataPointSchema = Field(alias="schema")  # `schema` is a BaseModel attribute
    field_id: str | None = Field(default=None, description="The field the rule is checked at; null while none is chosen.")
    formula: str = ""
    only_if: str | None = None
    sectors: list[str] = []
    examples: list[TriedExample] = []
    rule: FormulaRule | None = Field(default=None, description="A stored rule, in place of the formula, condition, sectors and examples.")


class FormulaReads(BaseModel):
    key: str = Field(description="Names the value in an example.")
    field_id: str | None
    years_back: int
    list: bool
    question: str | None = None


class FormulaProblem(BaseModel):
    part: Literal["formula", "only_if"]
    message: str
    start: int
    end: int
    unknown: str | None = Field(description="The name no single field has.")


class ExampleResult(BaseModel):
    outcome: Outcome
    reason: Reason | None
    detail: str


class FormulaChecked(BaseModel):
    test: Tree | None = None
    only_if: Tree | None = None
    formula: str | None = None
    only_if_text: str | None = None
    sentence: str | None = None
    reads: list[FormulaReads] = []
    error: FormulaProblem | None = None
    results: list[ExampleResult] = []


def _parsed(part: Literal["formula", "only_if"], text: str | None, fields: list[FormulaField], limit: int | None) -> tuple[Tree | None, FormulaProblem | None]:
    if part == "only_if" and not (text and text.strip()):
        return None, None
    try:
        return parse(text or "", fields, limit=limit), None
    except FormulaError as exc:
        return None, FormulaProblem(part=part, message=exc.message, start=exc.start, end=exc.end, unknown=exc.unknown)


@router.post("/check", response_model=FormulaChecked)
def check_formula(body: FormulaCheck, _: Principal = Depends(require_role("analyst"))) -> FormulaChecked:
    """The formula as a tree, a sentence and its results on the examples, or the one mistake to show."""
    fields = body.schema_.formula_fields()
    rule = body.rule or body
    formula, condition, limit = body.formula, body.only_if, MAX_CHARACTERS
    if body.rule:  # its text may have grown with a field's name since it was typed
        formula, condition, limit = write(rule.test, fields), rule.only_if and write(rule.only_if, fields), None
    test, error = _parsed("formula", formula, fields, limit)
    only_if, condition_error = _parsed("only_if", condition, fields, limit)
    if error or condition_error:
        return FormulaChecked(error=error or condition_error)
    return FormulaChecked(
        test=test, only_if=only_if, formula=write(test, fields), only_if_text=only_if and write(only_if, fields),
        sentence=rule_sentence(test, only_if, rule.sectors, fields),
        reads=[FormulaReads(key=r.key, field_id=r.field_id, years_back=r.years_back, list=r.all_rows) for r in reads(only_if, test)],
        results=[ExampleResult.model_validate(run_rule(test, only_if, rule.sectors, fields, example_facts(e.values, fields), codes=[]), from_attributes=True)
                 for e in rule.examples])
