"""Layer 3 checks over the rows of `sch_segment_revenue` (spec sector-schemas, slice 3). They compare rows of one company and
period, so they read `ctx.record_fields`; a project copy of the schema is found by `source_field_id`."""

from __future__ import annotations

from arp.checks.plausibility import numeric_of
from arp.schemas.datapoints import CheckOutcome, CheckResult, ExtractedField, FieldDefinition, Severity
from arp.schemas.segment_fields import ACT_HIGH, ACT_LOW, CALCULATED, EXTERNAL, GROUP, NACE_SHARE, OTHER, canonical_id

SUM_TOLERANCE = 0.01  # share of group revenue
SHARE_TOLERANCE = 0.5  # percentage points around 100


def _result(check_id: str, outcome: CheckOutcome, detail: str = "") -> list[CheckResult]:
    return [CheckResult(check_id=check_id, layer=3, outcome=outcome, severity=Severity.WARN, detail=detail)]


def _rows(ctx, canonical: str, period_end: str | None) -> list[ExtractedField]:
    """The record's rows of one schema field (or a copy of it) for the period that carry a number."""
    ids = {f.field_id for f in ctx.schema.fields if canonical_id(f) == canonical}
    return [r for r in ctx.record_fields if r.field_id in ids and r.period_end == period_end and numeric_of(r) is not None]


def _segment_of(basis: str) -> str:
    return basis.removeprefix("segment:").partition(" nace:")[0]


def _check_sum(field: ExtractedField, ctx) -> list[CheckResult]:
    cid = "segments.sum"
    groups = _rows(ctx, GROUP, field.period_end)
    if not groups:
        return _result(cid, CheckOutcome.NOT_APPLICABLE)
    group, external, other = groups[0], _rows(ctx, EXTERNAL, field.period_end), _rows(ctx, OTHER, field.period_end)
    rows = [*external, *other[:1], group]
    if len({r.canonical_unit for r in rows}) > 1 or not numeric_of(group) or CALCULATED in group.qualifiers:  # a calculated total agrees by construction
        return _result(cid, CheckOutcome.NOT_APPLICABLE)
    total = sum(numeric_of(r) for r in external) + (numeric_of(other[0]) if other else 0.0)
    gap = abs(total - numeric_of(group)) / abs(numeric_of(group))
    if gap > SUM_TOLERANCE:
        return _result(cid, CheckOutcome.FAIL, f"segments {total:g} + other differ from group revenue {numeric_of(group):g} by {gap:.1%}")
    return _result(cid, CheckOutcome.PASS)


def _check_nace_shares(field: ExtractedField, ctx) -> list[CheckResult]:
    cid, segment = "segments.nace_shares", _segment_of(field.basis or "")
    shares = [r for r in _rows(ctx, NACE_SHARE, field.period_end) if _segment_of(r.basis or "") == segment]
    total = sum(numeric_of(r) for r in shares)
    if abs(total - 100) > SHARE_TOLERANCE:
        return _result(cid, CheckOutcome.FAIL, f"the NACE shares of segment {segment} add up to {total:g}, not 100")
    return _result(cid, CheckOutcome.PASS)


def _check_activity(field: ExtractedField, ctx) -> list[CheckResult]:
    cid = "segments.activity"
    low, high = (next((r for r in _rows(ctx, c, field.period_end) if r.basis == field.basis), None) for c in (ACT_LOW, ACT_HIGH))
    groups = _rows(ctx, GROUP, field.period_end)
    group = groups[0] if groups and groups[0].canonical_unit == field.canonical_unit else None
    if low is None or high is None or low.canonical_unit != high.canonical_unit:
        return _result(cid, CheckOutcome.NOT_APPLICABLE)
    if numeric_of(low) > numeric_of(high):
        return _result(cid, CheckOutcome.FAIL, f"the lower figure {numeric_of(low):g} is above the higher {numeric_of(high):g}")
    if group is not None and numeric_of(high) > numeric_of(group):
        return _result(cid, CheckOutcome.FAIL, f"the higher figure {numeric_of(high):g} is above group revenue {numeric_of(group):g}")
    return _result(cid, CheckOutcome.PASS)


def check_segments(spec: FieldDefinition, field: ExtractedField, ctx) -> list[CheckResult]:
    kind = canonical_id(spec)
    if kind is None:
        return []
    if numeric_of(field) is None:
        return _result({EXTERNAL: "segments.sum", OTHER: "segments.sum", GROUP: "segments.sum", NACE_SHARE: "segments.nace_shares"}.get(kind, "segments.activity"), CheckOutcome.NOT_APPLICABLE)
    if kind in (EXTERNAL, OTHER, GROUP):
        return _check_sum(field, ctx)
    if kind == NACE_SHARE:
        return _check_nace_shares(field, ctx)
    return _check_activity(field, ctx)
