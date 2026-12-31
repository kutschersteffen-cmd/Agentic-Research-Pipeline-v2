"""Checking the values that were read again, without a model, and the warnings of Theme Lab (spec theme-lab-schema-rules, slice 2).

A row keeps what was read; what the rules of the released schema say about it is worked out when it is shown, from the rows of the company that
were read in its newest reading. So a new rule or limit counts at once, and a value is never read again for it. Checks that need the report
(the quote, the caption, the row label) keep the result of the reading. The checks `prior.*` set no failure: a big change from the year
before is a warning in plain words, from this value and the one before."""

from __future__ import annotations

from arp.domains.argus.public import (
    CheckContext,
    check_format,
    check_less_or_equal,
    check_part_of_whole,
    check_percentage,
    check_range,
    check_ratio,
    check_sign,
    check_sum_identity,
    check_sum_to_target,
    evaluate_rules,
)
from arp.domains.rd_lab.theme_builder.values import Stored, StoredCheck, StoredValue
from arp.schemas.common import CompanyRef
from arp.schemas.datapoints import DataPointSchema, ExtractedField, FieldDefinition, ValueState, is_failing

RECHECKED = (check_format, check_range, check_sign, check_percentage, check_part_of_whole, check_sum_identity, check_less_or_equal, check_sum_to_target, check_ratio)
DROPPED = ("rule.", "prior.")  # a stored result of these never counts: rules are checked again, `prior.*` is a warning
DEFAULT_JUMP = 0.5
CHECK_FAILED = "check_failed"


def _as_field(row: StoredValue, spec: FieldDefinition) -> ExtractedField:
    return ExtractedField(
        field_id=row.field_id, field_name=spec.name, value=row.value, confidence=row.confidence, grounded=row.grounded, value_state=ValueState(row.state),
        unit=row.unit, canonical_value=row.canonical_value, canonical_unit=row.canonical_unit, period_text=row.period, period_end=row.period_end)


def _earlier_field(row: StoredValue, spec: FieldDefinition, before: StoredValue) -> ExtractedField:
    return ExtractedField(
        field_id=row.field_id, field_name=spec.name, value=before.value, confidence=row.confidence, unit=before.unit, canonical_value=before.canonical_value,
        canonical_unit=before.canonical_unit, period_end=before.period_end, value_state=ValueState.FOUND if before.value is not None else ValueState.NOT_FOUND)


def recheck(schema: DataPointSchema, company: CompanyRef, rows: dict[str, StoredValue]) -> dict[str, StoredValue]:
    """The rows of one company (field id -> row) with the failing checks of the released schema in place of those the reading stored."""
    specs = {f.field_id: f for f in schema.fields}
    fields: dict[str, ExtractedField] = {}
    record: list[ExtractedField] = []
    for field_id, row in rows.items():
        if (spec := specs.get(field_id)) is not None:
            fields[field_id] = _as_field(row, spec)
            record += [fields[field_id], *(_earlier_field(row, spec, e) for e in row.earlier)]
    ctx = CheckContext(company=company, issuer_key=company.company_id, schema=schema, documents_by_id={}, record_fields=record)
    out = {}
    for field_id, row in rows.items():
        spec = specs.get(field_id)
        if spec is None:
            out[field_id] = row
            continue
        results = [*(r for check in RECHECKED for r in check(spec, fields[field_id], ctx)), *evaluate_rules(spec, fields[field_id], ctx)]
        again = {r.check_id for r in results}
        kept = [c for c in row.checks if c.check_id not in again and not c.check_id.startswith(DROPPED)]
        failed = [StoredCheck(check_id=r.check_id, layer=r.layer, severity=r.severity.value, detail=r.detail) for r in results if is_failing(r)]
        checks = [*kept, *failed]
        # The reading sets `check_failed` for a jump from the year before too; that is a warning here, so without another failing check it goes.
        reasons = [r for r in row.review_reasons if r != CHECK_FAILED or checks]
        out[field_id] = row.model_copy(update={"checks": checks, "review_reasons": reasons})
    return out


def _number(value: float | str | bool | None, canonical: float | None) -> float | None:
    if canonical is not None:
        return canonical
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _amount(x: float) -> str:
    return f"{x:,.2f}".rstrip("0").rstrip(".")


def _sentence(old: float, new: float, when: str) -> str:
    """"70 % more than the year before (100 to 170)." or "... than in the report before (...)"."""
    said = "the year before" if when == "the year before" else "in the report before"
    return f"{round(abs(new - old) / max(abs(old), 1e-9) * 100)} % {'more' if new > old else 'less'} than {said} ({_amount(old)} to {_amount(new)})."


def warnings_of(row: StoredValue, spec: FieldDefinition, before: StoredValue | None, new_value: float | None = None) -> list[str]:
    """The sentence for a value of the kind `actual` that moved more than the limit of its field from the year before, or from the report before.
    Both only in the same unit. `new_value` is a corrected value, which counts as itself."""
    limit = spec.check_config.prior_change_max
    new = new_value if new_value is not None else _number(row.value, row.canonical_value)
    if spec.value_kind != "actual" or limit is None or new is None or row.period_end is None:
        return []
    unit = row.canonical_unit or row.unit

    def same(unit_of: str | None) -> bool:
        return (unit_of or None) == (unit or None)

    pool = [(e.period_end, _number(e.value, e.canonical_value), "the year before") for e in row.earlier if same(e.canonical_unit or e.unit)]
    if before is not None and same(before.canonical_unit or before.unit):
        pool += [(before.period_end, _number(before.value, before.canonical_value), "the report before")]
    older = [(end, old, when) for end, old, when in pool if end and end < row.period_end and old is not None]
    if not older:
        return []
    _, old, when = max(older, key=lambda p: (p[2] == "the year before", p[0]))
    if abs(new - old) / max(abs(old), 1e-9) <= limit:
        return []
    return [_sentence(old, new, when)]


def shown(schema: DataPointSchema, companies: dict[str, CompanyRef], stored: Stored) -> dict[tuple[str, str], StoredValue]:
    """The stored rows of the given companies as they are shown: checked again by the released schema, with the warnings the reading leads to."""
    by_company: dict[str, dict[str, StoredValue]] = {}
    for (company_id, field_id), row in stored.rows.items():
        if company_id in companies:
            by_company.setdefault(company_id, {})[field_id] = row
    specs = {f.field_id: f for f in schema.fields}
    out = {}
    for company_id, rows in by_company.items():
        for field_id, row in recheck(schema, companies[company_id], rows).items():
            spec = specs.get(field_id)
            out[(company_id, field_id)] = row.model_copy(update={"warnings": warnings_of(row, spec, stored.before.get((company_id, field_id)))}) if spec else row
    return out


def decided(row: StoredValue, spec: FieldDefinition | None, before: StoredValue | None, state: str | None, corrected: float | str | bool | None) -> StoredValue:
    """The row with the warnings a decision leaves: a rejected value is not compared, a corrected one counts as corrected."""
    if state == "rejected":
        return row.model_copy(update={"warnings": []})
    if state == "corrected" and spec is not None:
        number = _number(corrected, None)
        return row.model_copy(update={"warnings": warnings_of(row, spec, before, new_value=number) if number is not None else []})
    return row
