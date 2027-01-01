"""What the latest test of a schema version answered (spec schema-workbench-a, "Test"): per field and company the answer or
why there is none, and per rule and company whether it was kept. Built from the run's stored rows; no model call."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

from pydantic import BaseModel, Field

from arp.checks.field_rules import SchemaRule, rule_outcome, schema_rules
from arp.checks.rules import OTHER_SECTOR, answers_read, facts_for, formula_verdict, pick
from arp.checks.types import Answers, CheckContext
from arp.core.rule_formula import Read, Verdict, values_read
from arp.core.rule_formula import Reason as Unchecked
from arp.grounding import cited_document
from arp.schemas.common import CompanyRef, JobStatus
from arp.schemas.datapoints import CheckOutcome, DataPointSchema, ExtractedField, FieldDefinition, RuleQuestionAnswer, ValueState
from arp.schemas.rules import FormulaRule

Reason = Literal[
    "No passage in the reports matches this field.",
    "The passages found do not give an answer.",
    "Every passage found holds an excluded keyword.",
    "The passages without an excluded keyword do not give an answer.",
    "The reports are held back, because they may belong to another company.",
    "Reading failed.",
    "Not asked for this company.",
    "The fields it is made from were not found.",
    "No answer found.",
]
_REASONS: dict[str, Reason] = {
    "no_passage": "No passage in the reports matches this field.",
    "passages_silent": "The passages found do not give an answer.",
    "all_excluded": "Every passage found holds an excluded keyword.",
    "some_excluded": "The passages without an excluded keyword do not give an answer.",
    "held": "The reports are held back, because they may belong to another company.",
    "extraction_failed": "Reading failed.",
}
_FOUND = {ValueState.FOUND, ValueState.ZERO}

Scalar = str | float | bool | None


class TrialCompany(BaseModel):
    company_id: str
    name: str
    state: Literal["waiting", "reading", "done", "failed"]
    fields_done: int
    fields_total: int


class TrialAnswer(BaseModel):
    company_id: str
    state: Literal["found", "not_found", "pending"]
    value: Scalar = None
    unit: str | None = None
    period_end: str | None = None
    page: int | None = None
    document: str | None = Field(default=None, description="The title of the document the answer is cited from.")
    quote: str | None = None
    src: str | None = Field(default=None, description="The address of that document; none when ARP holds no original.")
    reason: Reason | None = Field(default=None, description="Why there is no answer.")


class TrialField(BaseModel):
    field_id: str
    name: str
    answers: list[TrialAnswer]


class Reading(BaseModel):
    value: Scalar
    unit: str | None
    page: int | None


class RuleValue(Reading):
    field_id: str
    name: str


class RuleOutcome(BaseModel):
    company_id: str
    outcome: Literal["kept", "broken", "no_answer", "pending"]
    values: list[RuleValue] = Field(default=[], description="The answers the outcome was read from: the period that breaks the rule, else the latest one.")
    reason: Unchecked | Literal["does_not_apply"] | None = Field(default=None, description="Formula rules only: why there is no answer.")
    detail: str | None = Field(default=None, description="Formula rules only: the values that break it, or what kept it from being checked.")
    answers: list[RuleQuestionAnswer] = Field(default=[], description="Formula rules only: what the report answered to the rule's questions.")
    read_twice: bool = False
    first: Reading | None = None
    second: Reading | None = None


class TrialRule(BaseModel):
    key: str
    field_id: str
    sentence: str
    applies: Literal["during", "after"]
    outcomes: list[RuleOutcome]


class TrialAnswers(BaseModel):
    trial_id: str
    run_id: str
    state: Literal["running", "done", "failed", "stopped"]
    companies: list[TrialCompany]
    found: int
    total: int
    fields: list[TrialField]
    rules: list[TrialRule]


class CompanyRows:
    """One company of the test with what is stored for it; `rows` is None until its reading has ended with a record."""

    def __init__(self, company: CompanyRef, record: dict | None, *, failed: bool, fields_done: int | None) -> None:
        self.company, self.failed, self.fields_done = company, failed, fields_done  # None: its reading has not begun
        self.company_id = str(company.entity_id or company.company_id)
        self.rows = None if record is None else [ExtractedField.model_validate(f) for f in record.get("fields", [])]
        self.titles = {d["doc_id"]: d.get("title") for d in (record or {}).get("documents", [])}


def _latest(rows: Iterable[ExtractedField]) -> ExtractedField | None:
    return max(rows, key=lambda r: r.period_end or "", default=None)


def _page(row: ExtractedField) -> int | None:
    return row.citations[0].page if row.citations else None


def _reason(field: FieldDefinition, row: ExtractedField | None) -> Reason:
    if row is not None and row.not_found_reason:
        return _REASONS[row.not_found_reason]
    if row is not None and row.value_state == ValueState.NOT_APPLICABLE:
        return "Not asked for this company."
    return "The fields it is made from were not found." if field.computed_from or field.derived_rule else "No answer found."


def _answer(field: FieldDefinition, c: CompanyRows) -> TrialAnswer:
    if c.rows is None:
        return TrialAnswer(company_id=c.company_id, state="not_found", reason="Reading failed.") if c.failed else TrialAnswer(company_id=c.company_id, state="pending")
    mine = [r for r in c.rows if r.field_id == field.field_id]
    row = _latest(r for r in mine if r.value_state in _FOUND)
    if row is None:
        return TrialAnswer(company_id=c.company_id, state="not_found", reason=_reason(field, mine[0] if mine else None))
    cited = row.citations[0] if row.citations else None
    return TrialAnswer(company_id=c.company_id, state="found", value=row.value, unit=row.unit, period_end=row.period_end, page=_page(row),
                       document=c.titles.get(cited.doc_id) if cited else None, quote=cited.quote if cited else None, src=cited_document(cited.model_dump())[1] if cited else None)


def _readings(rule: SchemaRule, rows: list[ExtractedField]) -> dict:
    """Both readings of the latest answer that was read twice because of this rule, in the order they were made."""
    row = _latest(r for r in rows if r.second_reading and rule.key_on(r.field_id) in r.second_reading.rules)
    if row is None:
        return {}
    kept = Reading(value=row.value, unit=row.unit, page=_page(row))
    other = Reading(value=row.second_reading.value, unit=row.second_reading.unit, page=row.second_reading.page)
    first, second = (other, kept) if row.second_reading.used else (kept, other)
    return {"read_twice": True, "first": first, "second": second}


def _values(rule: SchemaRule, row: ExtractedField, ctx: CheckContext, names: dict[str, str]) -> list[RuleValue]:
    others = [other for fid in rule.reads if (other := pick(fid, row, ctx))]
    return [RuleValue(field_id=r.field_id, name=names[r.field_id], value=r.value, unit=r.unit, page=_page(r)) for r in [row, *others] if r.value_state in _FOUND]


def _checked(rule: SchemaRule, field: FieldDefinition, row: ExtractedField, ctx: CheckContext) -> CheckOutcome:
    """What the run itself found for a typed rule: "over several years" needs its documents, which are not here. The other
    rules read rows only."""
    stored = rule.key.replace("rule:", "rule.", 1)
    return next((r.outcome for r in row.checks if r.check_id == stored), None) or rule_outcome(rule.key, field, row, ctx)


def _formula_of(key: str, field: FieldDefinition) -> FormulaRule | None:
    return next((r for r in field.rules if isinstance(r, FormulaRule) and key == f"rule:{r.rule_id}"), None)


def _formula_outcome(rule: FormulaRule, field: FieldDefinition, ctx: CheckContext) -> dict:
    """The latest period that breaks the rule, else the latest that keeps it, else the latest at all."""
    verdicts = [(row, v) for row in ctx.record_fields if row.field_id == field.field_id and (v := formula_verdict(rule, row, ctx))]
    if not verdicts:
        return _spoken(Verdict("not_checked", "missing", f"Not found: {field.name}.") if ctx.company.is_in(rule.sectors) else OTHER_SECTOR)
    weight = {"broken": 2, "kept": 1}
    row, verdict = max(verdicts, key=lambda rv: (weight.get(rv[1].outcome, 0), rv[0].period_end or ""))
    wanted = dict.fromkeys([Read(field.field_id), *rule.reads()])
    values = [
        RuleValue(field_id=read.field_id, name=label, value=fact.value, unit=fact.unit_text() or None, page=fact.page)
        for read, label, fact in values_read((r for r in wanted if not r.question), ctx.formula_fields, facts_for(row, ctx))]
    return {**_spoken(verdict), "values": values, "answers": answers_read(rule, row, ctx)}


def _stored_answers(rows: list[ExtractedField]) -> Answers:
    """The report's answers the run checked its rules with: they stand in the checks, and no model is asked again."""
    return {(row.period_end, a.question): a for row in rows for check in row.checks for a in check.answers}


def _spoken(verdict: Verdict) -> dict:
    outcome = verdict.outcome if verdict.outcome in ("kept", "broken") else "no_answer"
    return {"outcome": outcome, "reason": "does_not_apply" if verdict.outcome == "does_not_apply" else verdict.reason, "detail": verdict.detail}


def _outcome(rule: SchemaRule, field: FieldDefinition, c: CompanyRows, schema: DataPointSchema, names: dict[str, str]) -> RuleOutcome:
    if c.rows is None:
        return RuleOutcome(company_id=c.company_id, outcome="no_answer" if c.failed else "pending")
    ctx = CheckContext(company=c.company, issuer_key="", schema=schema, documents_by_id={}, record_fields=c.rows, answers=_stored_answers(c.rows))
    if formula := _formula_of(rule.key, field):
        return RuleOutcome(company_id=c.company_id, **_formula_outcome(formula, field, ctx), **_readings(rule, c.rows))
    by_outcome: dict[CheckOutcome, list[ExtractedField]] = {}
    for row in c.rows:
        if row.field_id == rule.field_id:
            by_outcome.setdefault(_checked(rule, field, row, ctx), []).append(row)
    broken, kept = by_outcome.get(CheckOutcome.FAIL), by_outcome.get(CheckOutcome.PASS)
    shown = _latest(broken or kept or [])
    return RuleOutcome(
        company_id=c.company_id, outcome="broken" if broken else "kept" if kept else "no_answer",
        values=_values(rule, shown, ctx, names) if shown else [], **_readings(rule, c.rows))


def trial_state(status: JobStatus, *, cancel_requested: bool, companies: list[CompanyRows]) -> str:
    if status == JobStatus.CANCELLED or (cancel_requested and status in (JobStatus.RUNNING, JobStatus.PENDING)):
        return "stopped"
    if status in (JobStatus.RUNNING, JobStatus.PENDING):
        return "running"
    return "failed" if status == JobStatus.FAILED or all(c.failed for c in companies) else "done"


def _company(c: CompanyRows, total: int) -> TrialCompany:
    state = "failed" if c.failed else "done" if c.rows is not None else "waiting" if c.fields_done is None else "reading"
    done = total if state == "done" else min(c.fields_done or 0, total)
    return TrialCompany(company_id=c.company_id, name=c.company.name, state=state, fields_done=done, fields_total=total)


def trial_answers(trial: dict, state: str, schema: DataPointSchema, companies: list[CompanyRows]) -> TrialAnswers:
    fields = [TrialField(field_id=f.field_id, name=f.name, answers=[_answer(f, c) for c in companies]) for f in schema.fields]
    specs, names = {f.field_id: f for f in schema.fields}, {f.field_id: f.name for f in schema.fields}
    return TrialAnswers(
        trial_id=trial["trial_id"], run_id=trial["run_id"], state=state,
        companies=[_company(c, len(schema.fields)) for c in companies],
        found=sum(a.state == "found" for f in fields for a in f.answers), total=len(fields) * len(companies), fields=fields,
        rules=[TrialRule(key=r.key, field_id=r.field_id, sentence=r.sentence, applies="during" if r.during else "after",
                         outcomes=[_outcome(r, specs[r.field_id], c, schema, names) for c in companies]) for r in schema_rules(schema)],
    )
