from __future__ import annotations

import operator
from itertools import product
from typing import TYPE_CHECKING

from arp.checks.formulas import apply as apply_formula
from arp.checks.formulas import roll_forward, unit_group
from arp.core.rule_formula import Fact, Facts, FormulaField, Read, Verdict, read_unit
from arp.schemas.datapoints import (
    CheckOutcome,
    CheckResult,
    DataPointSchema,
    ExtractedField,
    FieldDefinition,
    RuleQuestionAnswer,
    Severity,
    ValueState,
)
from arp.schemas.object_types import BASIS_PREFIX
from arp.schemas.rules import (
    ComputedRule,
    FieldRule,
    FormulaRule,
    LabelRule,
    RequiresRule,
    SeriesRule,
    ThresholdRule,
    rule_inputs,
)

if TYPE_CHECKING:
    from arp.checks.types import CheckContext


def format_value(v: bool | float | str | None) -> str:
    """Booleans as YES/NO, whole numbers without a decimal point, anything else as stored."""
    if isinstance(v, bool):
        return "YES" if v else "NO"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


_EXPRESSIONS = {
    "ratio_pct": lambda i: f"{i[0]} ÷ {i[1]} × 100",
    "sum": lambda i: " + ".join(i),
    "difference": lambda i: f"{i[0]} − {i[1]}",
    "quotient": lambda i: f"{i[0]} ÷ {i[1]}",
    "roll_forward": lambda i: f"its value a year earlier + {i[0]} − {i[1]}",
}


def rule_sentence(rule: FieldRule, field_id: str, schema: DataPointSchema) -> str:
    if isinstance(rule, FormulaRule):
        return rule.sentence(schema.formula_fields())
    names = {f.field_id: f.name for f in schema.fields}
    n = lambda fid: names.get(fid, fid)  # noqa: E731 - unknown ids fall back to the id
    if isinstance(rule, RequiresRule) and rule.equals is None:
        if rule.when is None:
            return f"{n(field_id)} needs {n(rule.field)}"
        body = f"needs {n(rule.field)}."
    elif isinstance(rule, RequiresRule):
        body = f"needs {n(rule.field)} to be {format_value(rule.equals)}."
    elif isinstance(rule, ThresholdRule):
        body = "needs " + " and ".join(f"{n(c.field)} {c.op} {format_value(c.value)}" for c in rule.conditions) + "."
    elif isinstance(rule, SeriesRule):
        trend = {"down": ", falling", "up": ", rising"}.get(rule.trend, "")
        body = f"needs {n(rule.field)} for {rule.years} years up to the report year{trend}."
    elif isinstance(rule, LabelRule):
        body = f"{n(rule.field)} must not be " + " or ".join(rule.not_in) + "."
    elif isinstance(rule, ComputedRule):
        ins = [n(i) for i in rule.inputs]
        expr = _EXPRESSIONS.get(rule.formula, lambda i: f"{rule.formula}({', '.join(i)})")(ins)
        within = format_value(rule.tolerance) if rule.tolerance_pct is None else f"{format_value(rule.tolerance_pct)} %"
        body = f"{n(field_id)} should equal {expr}, within {within}."
    if rule.when is None:
        return body[0].upper() + body[1:]
    return f"When {n(field_id)} is {format_value(rule.when)}: {body}"


_FOUND = (ValueState.FOUND, ValueState.ZERO)
_OPS = {">=": operator.ge, "<=": operator.le, ">": operator.gt, "<": operator.lt, "=": operator.eq}


def report_year(ctx: CheckContext) -> int | None:
    """The latest period-end year in the run's period plans, or None without one."""
    years = [int(d.period_plan.current[:4]) for d in ctx.documents_by_id.values() if d.period_plan and d.period_plan.current]
    return max(years, default=None)


def _num(r: ExtractedField) -> float | None:
    # canonical_value only: None means unit conversion failed, so `value` is in the wrong unit
    if r.canonical_value is not None:
        return r.canonical_value
    return 0.0 if r.value_state == ValueState.ZERO else None


def _found(r: ExtractedField | None, numeric: bool = False) -> bool:
    """Spec "Not found" inverted; `numeric` also needs a number to compare."""
    return r is not None and r.value_state in _FOUND and r.grounded and (not numeric or _num(r) is not None)


def _shown(r: ExtractedField) -> bool | float | str | None:
    return 0 if r.value_state == ValueState.ZERO and r.value is None else r.value


def _same(a, b) -> bool:
    """Typed equality: a bool only equals a bool and a string only a string."""
    if isinstance(a, bool) or isinstance(b, bool) or isinstance(a, str) or isinstance(b, str):
        return type(a) is type(b) and a == b
    return a == b


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _matches(r: ExtractedField, target) -> bool:
    """`when`/`equals` against a row: a number compares as canonical_value (spec "Numbers"), the rest typed."""
    return _num(r) == target if _is_num(target) else _same(_shown(r), target)


def pick(fid: str, row: ExtractedField, ctx: CheckContext, *, exact: bool = False) -> ExtractedField | None:
    """The other field's row for this checked row (spec "Periods", order 1-4), or None. `exact`: only the row with the
    checked row's own period end counts."""
    rows = [r for r in ctx.record_fields if r.field_id == fid]
    same = [r for r in rows if r.period_end == row.period_end]
    if same:
        return same[0]
    if exact:
        return None
    if len(rows) == 1:
        return rows[0]
    dated = [r for r in rows if r.period_end]
    if row.period_end is None and dated:
        return max(dated, key=lambda r: r.period_end)
    return None


def _cited(name: str, r: ExtractedField) -> str:
    page = r.citations[0].page if r.citations else None
    return f"{name} = {format_value(_shown(r))}" + (f" (p. {page})" if page is not None else "")


def _found_part(ids: list[str], picked: dict, names: dict[str, str], numeric: bool) -> tuple[list[str], list[str]]:
    """`<name> = <value> (p. N)` for found inputs, and the names of missing ones, in rule order."""
    found = [_cited(names[i], picked[i]) for i in ids if _found(picked[i], numeric)]
    missing = [names[i] for i in ids if not _found(picked[i], numeric)]
    return found, missing


def _detail(found: list[str], missing: list[str], tail: str = "") -> str:
    parts = [f"Found {', '.join(found)}." if found else "", f"Not found: {', '.join(missing)}." if missing else "", tail]
    return " ".join(p for p in parts if p)


def _eval_series(rule: SeriesRule, ctx: CheckContext, names: dict[str, str]) -> tuple[bool, str]:
    year = report_year(ctx)
    if year is None:
        return False, "Report year unknown."
    window = range(year - rule.years + 1, year + 1)
    by_year: dict[int, ExtractedField] = {}
    for r in ctx.record_fields:
        if r.field_id == rule.field and r.period_end:
            by_year.setdefault(int(r.period_end[:4]), r)  # first row for a year wins
    rows = {y: by_year.get(y) for y in window}
    have = [y for y in window if _found(rows[y], numeric=True)]
    missing = [y for y in window if y not in have]
    found = [f"{y} = {format_value(_shown(rows[y]))}" for y in have]
    missing_s = [str(y) for y in missing]
    for part in (found, missing_s):  # the name leads only the first year: "Scope 1 intensity 2020 = 10, 2021 = 9"
        if part:
            part[0] = f"{names[rule.field]} {part[0]}"
    units_differ = len({rows[y].canonical_unit for y in have}) > 1
    ok = not missing and not units_differ
    if ok and rule.trend != "none":
        first, last = _num(rows[window[0]]), _num(rows[window[-1]])
        ok = last < first if rule.trend == "down" else last > first
    return ok, _detail(found, missing_s, "Units differ." if units_differ else "")


def _year(period_end: str | None) -> int | None:
    return int(period_end[:4]) if period_end else None


def _previous(row: ExtractedField, ctx: CheckContext) -> ExtractedField | None:
    """The same field's row one year earlier."""
    year = _year(row.period_end)
    return next((r for r in ctx.record_fields if r.field_id == row.field_id and year is not None and _year(r.period_end) == year - 1), None)


def _expected(rule: ComputedRule, ins: list[ExtractedField], row: ExtractedField, previous: ExtractedField | None) -> float | None:
    values = [_num(r) for r in ins]
    if rule.formula == "roll_forward":
        return roll_forward(_num(previous), *values)
    return apply_formula(rule.formula, values, factor=rule.factor, row_year=_year(row.period_end))


def _eval_computed(
    rule: ComputedRule, row: ExtractedField, ctx: CheckContext, names: dict[str, str], field_id: str
) -> tuple[bool | None, str]:
    """(passed, found part); passed is None when `skip_missing` and an input is missing."""
    picked = {i: pick(i, row, ctx, exact=rule.skip_missing) for i in rule.inputs}
    found, missing = _found_part(rule.inputs, picked, names, numeric=True)
    if _num(row) is None:
        missing.append(names[field_id])
    else:
        found.append(_cited(names[field_id], row))
    previous = _previous(row, ctx) if rule.formula == "roll_forward" else None
    if rule.formula == "roll_forward":
        label = f"{names[field_id]} a year earlier"
        if _found(previous, numeric=True):
            found.append(_cited(label, previous))
        else:
            missing.append(label)
    if missing:
        return (None if rule.skip_missing else False), _detail(found, missing)
    ins = [picked[i] for i in rule.inputs]
    if len({r.canonical_unit for r in unit_group(rule.formula, ins, row, previous)}) > 1:
        return False, _detail(found, [], "Units differ.")
    expected = _expected(rule, ins, row, previous)
    if expected is None:
        zero = rule.formula in ("ratio_pct", "quotient") and _num(ins[1]) == 0
        return False, _detail(found, [], "Cannot divide by zero." if zero else "No result.")
    allowed = max(rule.tolerance, 0 if rule.tolerance_pct is None else rule.tolerance_pct / 100 * abs(expected))
    if abs(_num(row) - expected) <= allowed:
        return True, ""
    return False, f"{_detail(found, [])} Expected {format_value(round(expected, 2))}."


def _eval(rule: FieldRule, row: ExtractedField, ctx: CheckContext, names: dict[str, str], field_id: str) -> tuple[bool | None, str]:
    """(passed, found part) for a rule that applies to this row; passed None = not applicable."""
    if isinstance(rule, SeriesRule):
        return _eval_series(rule, ctx, names)
    if isinstance(rule, ComputedRule):
        return _eval_computed(rule, row, ctx, names, field_id)
    ids = rule_inputs(rule)
    picked = {i: pick(i, row, ctx) for i in ids}
    numeric = isinstance(rule, ThresholdRule) or (isinstance(rule, RequiresRule) and _is_num(rule.equals))
    found, missing = _found_part(ids, picked, names, numeric=numeric)
    if missing:
        return False, _detail(found, missing)
    if isinstance(rule, ThresholdRule):
        ok = all(_OPS[c.op](_num(picked[c.field]), c.value) for c in rule.conditions)
    elif isinstance(rule, RequiresRule):
        ok = rule.equals is None or _matches(picked[rule.field], rule.equals)
    else:  # LabelRule
        v = _shown(picked[rule.field])
        ok = not (isinstance(v, str) and v in rule.not_in)
    return ok, _detail(found, [])


def _fact(r: ExtractedField, f: FormulaField) -> Fact:
    page = r.citations[0].page if r.citations else None
    if f.kind != "number":
        shown = _shown(r)
        return Fact(shown if isinstance(shown, bool if f.kind == "yes_no" else str) else None, page=page)
    unit = None if r.canonical_value is None else read_unit(r.canonical_unit, percent=f.percent)  # a plain zero fits any unit
    return Fact(_num(r), unit, page)


def _object_and_answers(basis: str | None) -> tuple[list[str], dict[str, str]]:
    """`object:<type_id>:<slug>[:<key>=<answer>...]` as ([type_id, slug], {key: answer})."""
    parts = (basis or "").removeprefix(BASIS_PREFIX).split(":")
    return parts[:2], dict(p.split("=", 1) for p in parts[2:] if "=" in p)


def same_object(a: ExtractedField, b: ExtractedField) -> bool:
    """Rows of one object: equal type and slug, and no answer to a distinction that both give differs. One that only a row gives does not tell them apart."""
    (object_a, answers_a), (object_b, answers_b) = _object_and_answers(a.basis), _object_and_answers(b.basis)
    return object_a == object_b and all(answers_b.get(k, v) == v for k, v in answers_a.items())


def facts_for(row: ExtractedField, ctx: CheckContext) -> Facts:
    """The rows a formula checked on `row` reads: of the row's period, or of the year it names. Never a value of another year.
    A row without a period stands in for one of the row's period, but not where years are compared: it can be of any year.
    A row of an object is checked against rows of the same object (`same_object`)."""
    fields = {f.id: f for f in ctx.formula_fields}

    def rows_of(read: Read) -> list[ExtractedField]:
        rows = [r for r in ctx.record_fields if r.field_id == read.field_id and _found(r) and (not row.object_type or same_object(r, row))]
        same_period = [r for r in rows if r.period_end == row.period_end]
        if read.all_rows:
            return same_period
        if read.years_back:
            year = _year(row.period_end)
            rows = [r for r in rows if year is not None and _year(r.period_end) == year - read.years_back]
        elif read.field_id == row.field_id:
            return [row]
        else:
            rows = same_period or [r for r in rows if r.period_end is None and not read.dated]
        same_basis = [r for r in rows if r.basis == row.basis]
        return same_basis if len(rows) > 1 and len(same_basis) == 1 else rows

    def facts(read: Read) -> list[Fact]:
        if not read.question:
            return [_fact(r, fields[read.field_id]) for r in rows_of(read)]
        answer = ctx.answers.get((row.period_end, read.question))
        return [Fact(answer.answer == "yes", page=answer.page)] if answer else []

    return facts


OTHER_SECTOR = Verdict("does_not_apply", detail="Other sector.")


def formula_verdict(rule: FormulaRule, row: ExtractedField, ctx: CheckContext) -> Verdict | None:
    """What a formula rule says about one row of the field that holds it; None for a row without a value."""
    if not ctx.company.is_in(rule.sectors):
        return OTHER_SECTOR
    return rule.verdict(ctx.formula_fields, facts_for(row, ctx)) if _found(row) else None


def answers_read(rule: FormulaRule, row: ExtractedField, ctx: CheckContext) -> list[RuleQuestionAnswer]:
    return [ctx.answers[key] for question in rule.questions() if (key := (row.period_end, question)) in ctx.answers]


def question_to_ask(rule: FormulaRule, row: ExtractedField, ctx: CheckContext, asked: set[str]) -> str | None:
    """The next question whose answer can change the result on this row, whatever the others turn out to be. `asked` holds the ones the
    report was already asked, with or without an answer."""
    if formula_verdict(rule, row, ctx) in (None, OTHER_SECTOR):
        return None
    still_open = [q for q in rule.questions() if q not in asked]
    facts = facts_for(row, ctx)
    results = {}
    for guess in product((True, False), repeat=len(still_open)):
        said = dict(zip(still_open, guess, strict=True))
        results[guess] = rule.verdict(ctx.formula_fields, lambda read, said=said: [Fact(said[read.question])] if read.question in said else facts(read)).outcome
    for i, question in enumerate(still_open):
        if any(result != results[(*guess[:i], not guess[i], *guess[i + 1:])] for guess, result in results.items()):
            return question
    return None


def _formula_result(rule: FormulaRule, row: ExtractedField, ctx: CheckContext) -> dict:
    """The parts of the stored check; a broken rule with `note` and an unchecked one without `review` leave the value's way alone."""
    verdict = formula_verdict(rule, row, ctx)
    if verdict is None:
        return {"outcome": CheckOutcome.NOT_APPLICABLE}
    if verdict.outcome == "broken":
        detail = f"{rule.sentence(ctx.formula_fields)}. Failed. {verdict.detail}".rstrip()
        return {"outcome": CheckOutcome.FAIL, "severity": Severity.INFO if rule.if_broken == "note" else Severity.WARN, "detail": detail}
    if verdict.outcome == "not_checked":
        outcome = CheckOutcome.FAIL if rule.if_missing == "review" else CheckOutcome.NOT_APPLICABLE
        return {"outcome": outcome, "reason": verdict.reason, "detail": f"Not checked. {verdict.detail}"}
    return {"outcome": CheckOutcome.PASS if verdict.outcome == "kept" else CheckOutcome.NOT_APPLICABLE}


def _rule_result(rule: FieldRule, spec: FieldDefinition, row: ExtractedField, ctx: CheckContext, names: dict[str, str]) -> dict:
    if isinstance(rule, FormulaRule):
        return {**_formula_result(rule, row, ctx), "answers": answers_read(rule, row, ctx)}
    if not _found(row) or not (rule.when is None or _matches(row, rule.when)):
        return {"outcome": CheckOutcome.NOT_APPLICABLE}
    ok, part = _eval(rule, row, ctx, names, spec.field_id)
    if ok is False:
        return {"outcome": CheckOutcome.FAIL, "detail": f"{rule_sentence(rule, spec.field_id, ctx.schema).removesuffix('.')}. Failed. {part}"}
    return {"outcome": CheckOutcome.NOT_APPLICABLE if ok is None else CheckOutcome.PASS}


def evaluate_rules(spec: FieldDefinition, row: ExtractedField, ctx: CheckContext) -> list[CheckResult]:
    """One result per rule of `spec` for this row; FAIL details follow the spec's "Running rules"."""
    names = {f.field_id: f.name for f in ctx.schema.fields}
    return [
        CheckResult(**{
            "check_id": f"rule.{rule.rule_id}", "layer": 3, "severity": Severity.WARN,
            "threshold_ref": f"{spec.field_id}:v{spec.version}:rules.{rule.rule_id}", **_rule_result(rule, spec, row, ctx, names)})
        for rule in spec.rules
    ]
