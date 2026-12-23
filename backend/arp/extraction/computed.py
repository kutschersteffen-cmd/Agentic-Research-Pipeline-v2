"""Computed fields (spec sector-schemas, slice 1): a number or a yes/no made from other fields of the schema by a formula,
never sent to the model. Rows are made after the extracted rows are routed and the project's review rules applied."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from arp.checks import formulas
from arp.checks.runner import run_checks
from arp.checks.types import CheckContext
from arp.extraction.project_review import apply_project_review_rows
from arp.schemas.datapoints import (
    ExtractedField,
    FieldDefinition,
    FieldStatus,
    RouteKind,
    ValueState,
    is_failing,
)
from arp.schemas.rules import PLAN_INPUTS

_FOUND = (ValueState.FOUND, ValueState.ZERO)
ABSENCE = "absence_needs_confirmation"
INPUT_NOT_ACCEPTED = "input_not_accepted"


def _num(r: ExtractedField) -> float | None:
    if r.canonical_value is not None:
        return r.canonical_value
    return 0.0 if r.value_state == ValueState.ZERO else None


def _usable(r: ExtractedField, *, numeric: bool = True) -> bool:
    return r.value_state in _FOUND and r.grounded and (not numeric or _num(r) is not None)


def _year(period_end: str | None) -> int | None:
    return int(period_end[:4]) if period_end else None


def _used(rows: Sequence[ExtractedField]) -> list[dict]:
    """What a computed row was made of, kept on the row so a later change of an input can be seen."""
    return [{"field_id": r.field_id, "period_end": r.period_end, "value": r.value, "unit": r.unit} for r in rows]


def _citations(rows: Sequence[ExtractedField]) -> list:
    seen: dict[str, object] = {}
    for r in rows:
        for c in r.citations:
            seen.setdefault(c.model_dump_json(), c)
    return list(seen.values())


def _base_row(spec: FieldDefinition, **update) -> ExtractedField:
    row = {"value": None, "value_state": ValueState.NOT_FOUND, "grounded": False} | update
    return ExtractedField(field_id=spec.field_id, field_name=spec.name, confidence=1.0, method="extracted", **row)


def _not_found(spec: FieldDefinition, note: str | None = None) -> ExtractedField:
    return _base_row(spec, verifier_notes=note)


def _result_row(spec: FieldDefinition, value: float | bool, period_end: str | None, inputs: Sequence[ExtractedField]) -> ExtractedField:
    ids = ", ".join(spec.computed_from.inputs)
    is_number = not isinstance(value, bool)
    update = {
        "value": value, "value_state": ValueState.ZERO if is_number and value == 0 else ValueState.FOUND, "grounded": True,
        "citations": _citations(inputs), "verifier_notes": f"Computed from {ids}.", "period_end": period_end,
        "computed_used": _used(inputs),
    }
    if is_number:
        update |= {"canonical_value": float(value), "unit": spec.unit, "canonical_unit": spec.unit}
    return _base_row(spec, **update)


def _latest(rows: list[ExtractedField], period_end: str | None) -> ExtractedField | None:
    """The row of this period, else the latest one."""
    same = next((r for r in rows if r.period_end == period_end), None)
    return same or max((r for r in rows if r.period_end), key=lambda r: r.period_end, default=None) or (rows[0] if rows else None)


def _numeric_rows(spec: FieldDefinition, rows: list[ExtractedField]) -> list[ExtractedField]:
    cf = spec.computed_from
    plan = PLAN_INPUTS.get(cf.formula, frozenset())
    by_field = {fid: [r for r in rows if r.field_id == fid and _usable(r)] for fid in cf.inputs}
    yearly = [fid for i, fid in enumerate(cf.inputs) if i not in plan]
    if yearly:
        sets = [{r.period_end for r in by_field[fid]} for fid in yearly]
        periods = sorted(set.intersection(*sets), key=lambda p: (p is not None, p or ""))
    else:  # a plan alone: one row, dated like the latest reduction
        latest = _latest(by_field[cf.inputs[0]], None)
        periods = [latest.period_end] if latest else []
    out: list[ExtractedField] = []
    for period in periods:
        picked = [_latest(by_field[fid], period) if i in plan else next(r for r in by_field[fid] if r.period_end == period)
                  for i, fid in enumerate(cf.inputs)]
        if any(p is None for p in picked) or len({p.canonical_unit for p in formulas.unit_group(cf.formula, picked)}) > 1:
            continue
        result = formulas.apply(cf.formula, [_num(p) for p in picked], factor=cf.factor, row_year=_year(period))
        if result is not None:
            out.append(_result_row(spec, result, period, picked))
    return out


def latest_past(periods) -> str | None:
    """The latest period end that is not after today: a year in a document's title can name a target, not the report's period."""
    today = date.today().isoformat()
    return max((p for p in periods if p and p <= today), default=None)


def _all_found_row(spec: FieldDefinition, rows: list[ExtractedField], report_period: str | None) -> ExtractedField:
    per_input = [[r for r in rows if r.field_id == fid] for fid in spec.computed_from.inputs]
    found = [next((r for r in rs if _usable(r, numeric=False)), None) for rs in per_input]
    # a yes/no fact is about the report's period, not about a target year its rows may carry
    period = report_period or latest_past(r.period_end for rs in per_input for r in rs)
    if all(found):
        return _result_row(spec, True, period, found)
    undecided = any(
        not rs or any(r.not_found_reason in ("extraction_failed", "held") or r.route == RouteKind.HOLD
                      or r.value_state in (ValueState.NOT_APPLICABLE, *_FOUND) for r in rs)  # found but not grounded: not "absent"
        for rs, hit in zip(per_input, found, strict=True) if hit is None
    )
    if undecided:
        return _not_found(spec)
    return _result_row(spec, False, period, [r for r in found if r])


def computed_rows(spec: FieldDefinition, rows: list[ExtractedField], report_period: str | None = None) -> list[ExtractedField]:
    """The unrouted rows of one computed field; a single `not_found` row when no period has a result."""
    cf = spec.computed_from
    made = [_all_found_row(spec, rows, report_period)] if cf.formula == "all_found" else _numeric_rows(spec, rows)
    return made or [_not_found(spec)]


def _input_rows(spec: FieldDefinition, row: ExtractedField, rows: list[ExtractedField]) -> list[ExtractedField]:
    keys = {(u["field_id"], u["period_end"]) for u in row.computed_used}
    return [r for r in rows if (r.field_id, r.period_end) in keys and r.field_id in spec.computed_from.inputs]


def route_computed(spec: FieldDefinition, row: ExtractedField, inputs: list[ExtractedField], *, trial: bool) -> ExtractedField:
    """Auto-accept unless the run is a trial, the field is not released, an input is not auto-accepted or the row's own
    checks fail. The rules on audits, confidence and high-risk fields do not apply."""
    reasons: list[str] = []
    if trial or spec.status != FieldStatus.RELEASED:
        reasons.append("unreleased_version")
    if any(r.route not in (None, RouteKind.AUTO_ACCEPT) for r in inputs):
        reasons.append(INPUT_NOT_ACCEPTED)
    reasons += [f"check:{c.check_id}" for c in row.checks if is_failing(c)]
    if spec.computed_from.formula == "all_found" and row.value is False:
        reasons.append(ABSENCE)
    kind = RouteKind.REVIEW if reasons else RouteKind.AUTO_ACCEPT
    return row.model_copy(update={"route": kind, "route_reasons": reasons})


def _settle(schema, rows: list[ExtractedField]) -> list[ExtractedField]:
    """The inputs of a computed row whose own check failed go to review, with the reason `check:computed.<field>`; then a
    computed row that is still `auto_accept` goes to review too when one of its inputs is not accepted any more."""
    specs = {f.field_id: f for f in schema.fields if f.computed_from}
    plain = [r for r in rows if r.field_id not in specs]
    failed: dict[tuple[str, str | None], list[str]] = {}
    for r in rows:
        if r.field_id in specs and any(is_failing(c) for c in r.checks):
            for i in _input_rows(specs[r.field_id], r, plain):
                failed.setdefault((i.field_id, i.period_end), []).append(f"check:computed.{r.field_id}")
    out = []
    for r in rows:
        why = failed.get((r.field_id, r.period_end))
        if why and r.route != RouteKind.HOLD:
            r = r.model_copy(update={"route": RouteKind.REVIEW, "route_reasons": [*r.route_reasons, *(w for w in why if w not in r.route_reasons)]})
        out.append(r)
    inputs = {(r.field_id, r.period_end): r for r in out if r.field_id not in specs}
    for n, r in enumerate(out):
        if r.field_id in specs and r.route == RouteKind.AUTO_ACCEPT and any(
            i.route not in (None, RouteKind.AUTO_ACCEPT) for i in (inputs.get((u["field_id"], u["period_end"])) for u in r.computed_used) if i
        ):
            out[n] = r.model_copy(update={"route": RouteKind.REVIEW, "route_reasons": [*r.route_reasons, INPUT_NOT_ACCEPTED]})
    return out


async def add_computed_rows(
    schema, rows: list[ExtractedField], ctx: CheckContext, *, trial: bool, project_review: dict | None, run_id: str, company_id: str,
    report_period: str | None = None,
) -> list[ExtractedField]:
    """`rows` plus the rows of every computed field the planner and the held-document rule left without one. `report_period`
    is the period end of the report the run read: the period of a yes/no (`all_found`) row."""
    have = {r.field_id for r in rows}
    out = list(rows)
    for spec in schema.fields:
        if spec.computed_from is None or spec.field_id in have:
            continue
        made = []
        for row in computed_rows(spec, out, report_period):
            ctx.record_fields = [*out, *made, row]
            checked = row.model_copy(update={"checks": await run_checks(spec, row, ctx)})
            inputs = _input_rows(spec, row, out)
            made.append(route_computed(spec, checked, inputs, trial=trial))
        made = apply_project_review_rows(made, project_review, run_id=run_id, company_id=company_id)
        out += made
    ctx.record_fields = out
    return _settle(schema, out)


def reroute_computed(
    schema, rows: list[ExtractedField], *, project_review: dict | None, run_id: str, company_id: str
) -> list[ExtractedField]:
    """Stored computed rows routed again from the routed inputs (a workbench variant), then the review rules. Their own
    checks are the stored ones."""
    computed = {f.field_id: f for f in schema.fields if f.computed_from}
    plain = [r for r in rows if r.field_id not in computed]
    again = [route_computed(computed[r.field_id], r, _input_rows(computed[r.field_id], r, plain), trial=False)
             for r in rows if r.field_id in computed]
    return _settle(schema, [*plain, *apply_project_review_rows(again, project_review, run_id=run_id, company_id=company_id)])
