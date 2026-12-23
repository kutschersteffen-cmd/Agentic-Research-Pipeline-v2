"""Writing a rule formula (spec rule-formulas): what a text means, what it reads and what it says about examples, and a formula for a
sentence in plain words. Nothing is stored."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from arp.api.auth import Principal, require_role
from arp.api.deps import get_llm_client
from arp.core.rule_formula import MAX_CHARACTERS, FormulaError, Outcome, Reason, Tree, parse, write
from arp.extraction.formula_draft import FormulaDraft, draft_formula
from arp.schemas.datapoints import DataPointSchema
from arp.schemas.rules import ExampleValue, FormulaRule, SectorPrefix

router = APIRouter(prefix="/api/extraction/rules/formula", tags=["extraction"])


class TriedExample(BaseModel):
    values: dict[str, ExampleValue] = Field(default={}, description="By the `key` of `reads`; others are ignored.")


class FormulaCheck(BaseModel):
    schema_: DataPointSchema = Field(alias="schema")  # `schema` is a BaseModel attribute
    field_id: str | None = Field(default=None, description="The field the rule is checked at; null while none is chosen.")
    formula: str = ""
    only_if: str | None = None
    sectors: list[SectorPrefix] = []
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


@router.post("/check", response_model=FormulaChecked)
def check_formula(body: FormulaCheck, _: Principal = Depends(require_role("analyst"))) -> FormulaChecked:
    """The formula as a tree, a sentence and its results on the examples, or the one mistake to show."""
    fields = body.schema_.formula_fields()
    formula, condition, sectors, examples, limit = body.formula, body.only_if or "", body.sectors, body.examples, MAX_CHARACTERS
    if stored := body.rule:  # its text may have grown with a field's name since it was typed
        formula, condition = write(stored.test, fields), write(stored.only_if, fields) if stored.only_if else ""
        sectors, examples, limit = stored.sectors, stored.examples, None
    part = "formula"
    try:
        test = parse(formula, fields, limit=limit)
        part = "only_if"
        only_if = parse(condition, fields, limit=limit, beside=test) if condition.strip() else None
    except FormulaError as exc:
        return FormulaChecked(error=FormulaProblem(part=part, message=exc.message, start=exc.start, end=exc.end, unknown=exc.unknown))
    rule = FormulaRule(rule_id="", kind="formula", test=test, only_if=only_if, sectors=sectors)
    return FormulaChecked(
        test=test, only_if=only_if, formula=write(test, fields), only_if_text=only_if and write(only_if, fields), sentence=rule.sentence(fields),
        reads=[FormulaReads(key=r.key, field_id=r.field_id, years_back=r.years_back, list=r.all_rows, question=r.question) for r in rule.reads()],
        results=[ExampleResult.model_validate(rule.try_example(e.values, fields), from_attributes=True) for e in examples])


class FormulaDraftRequest(BaseModel):
    schema_: DataPointSchema = Field(alias="schema")
    text: str = Field(description="What must be true, in plain words; at most 1,000 characters.")


@router.post("/draft", response_model=FormulaDraft)
async def draft_formula_endpoint(body: FormulaDraftRequest, _: Principal = Depends(require_role("analyst"))) -> FormulaDraft:
    """A formula a model wrote for a sentence. It is only a proposal: the person sees what it means before adding the rule."""
    return await draft_formula(body.schema_, body.text, get_llm_client())
