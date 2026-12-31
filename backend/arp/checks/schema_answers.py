"""Readers that sit in code take the meaning and the check rules of their fields from the schema (spec schema-per-extraction).

`question_lines` puts the fields' meaning into a prompt. `check_answers` calculates the three check levels on a reader's answers, and
`read_checked` asks once more when a level 1 or 2 rule is broken. Readers outside the argus domain import these through
`arp.domains.argus.public`."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field

from arp.checks.field_rules import rule_level, rule_outcome, schema_rules
from arp.checks.rules import format_value
from arp.checks.runner import check_format
from arp.checks.types import CheckContext
from arp.schemas.common import CompanyRef
from arp.schemas.datapoints import CheckOutcome, DataPointSchema, ExtractedField, FieldDefinition, ValueState, is_failing
from arp.schemas.template_fill import NOTE

Values = Mapping[str, str | float | bool | None]


@dataclass(frozen=True)
class Row:
    """One thing a model answered about (a business, a pair, a mention, a question): `values` maps field ids to the answers."""

    key: str
    values: Values


@dataclass(frozen=True)
class Finding:
    row: str
    field_id: str
    rule: str  # a key of `FieldDefinition.rule_keys()`, or `data_type`, `allowed_values`, `prior_change_max`
    level: int
    sentence: str


@dataclass(frozen=True)
class Checked:
    rows: list[Row]
    findings: list[Finding]  # after the last call: level 1 to 3
    asked_again: bool = False
    review: list[tuple[str, str]] = field(default_factory=list)  # (row key, field id) still broken at level 1 or 2


def question_lines(schema: DataPointSchema, field_ids: list[str] | None = None, header: bool = False) -> str:
    """For each asked field its id, name and what it means (`model_instructions`); `header`: the schema's description first."""
    wanted = set(field_ids) if field_ids is not None else None
    lines = [f"- {f.field_id} ({f.name}): {f.model_instructions}" for f in schema.fields if wanted is None or f.field_id in wanted]
    return "\n".join([schema.description.removesuffix(NOTE).strip(), *lines] if header else lines)


def _plain_row(f: FieldDefinition, value) -> ExtractedField:
    number = float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
    return ExtractedField(
        field_id=f.field_id, field_name=f.name, value=value, confidence=1.0, grounded=True, value_state=ValueState.FOUND,
        unit=f.unit, canonical_value=number, canonical_unit=f.unit)


def _ctx(schema: DataPointSchema, rows: list[ExtractedField]) -> CheckContext:
    return CheckContext(company=CompanyRef(company_id="-", name="-"), issuer_key="-", schema=schema, documents_by_id={}, record_fields=rows)


def _format_findings(f: FieldDefinition, row: ExtractedField, ctx: CheckContext, key: str) -> list[Finding]:
    out = []
    for result in check_format(f, row, ctx):
        if is_failing(result):
            rule = result.check_id.removeprefix("format.")
            sentence = (f"{f.name} is one of {', '.join(f.allowed_values or [])}" if rule == "allowed_values"
                        else f"{f.name} is a {f.data_type.value.replace('_', ' ')}")
            out.append(Finding(key, f.field_id, rule, 1, sentence))
    return out


def _prior_finding(f: FieldDefinition, row_key: str, value, old) -> list[Finding]:
    limit = f.check_config.prior_change_max
    if limit is None or old is None or isinstance(value, bool) or not isinstance(value, (int, float)) or not isinstance(old, (int, float)):
        return []
    if abs(value - old) / max(abs(old), 1e-9) <= limit:
        return []
    return [Finding(row_key, f.field_id, "prior_change_max", 3,
                    f"{f.name} changed by more than {format_value(limit * 100)}% since the last run ({format_value(old)} to {format_value(value)})")]


def check_answers(schema: DataPointSchema, rows: list[Row], previous: Mapping[str, Values] | None = None) -> list[Finding]:
    """The broken rules of the answers, level 1 to 3. `previous` maps a row key to that row's values in the last run."""
    by_id = {f.field_id: f for f in schema.fields}
    sentences = {(r.field_id, r.key): r.sentence for r in schema_rules(schema)}
    findings: list[Finding] = []
    for row in rows:
        plain = [_plain_row(by_id[i], v) for i, v in row.values.items() if i in by_id and v is not None]
        ctx = _ctx(schema, plain)
        for answer in plain:
            f = by_id[answer.field_id]
            broken = _format_findings(f, answer, ctx, row.key)
            findings += broken
            if any(b.rule == "data_type" for b in broken):
                continue
            for key in f.rule_keys():
                if rule_outcome(key, f, answer, ctx) == CheckOutcome.FAIL:
                    findings.append(Finding(row.key, f.field_id, key, rule_level(key, f), sentences[(f.field_id, key)]))
            findings += _prior_finding(f, row.key, answer.value, ((previous or {}).get(row.key) or {}).get(f.field_id))
    return findings


async def read_checked(
    schema: DataPointSchema, ask: Callable[[list[str]], Awaitable[list[Row]]], previous: Mapping[str, Values] | None = None,
) -> Checked:
    """Ask, check, and ask once more with the sentences of the broken level 1 and 2 rules; the last answer counts."""
    rows = await ask([])
    findings = check_answers(schema, rows, previous)
    blocking = [x for x in findings if x.level < 3]
    asked_again = bool(blocking)
    if asked_again:
        rows = await ask([f"{x.row}: {x.sentence}" for x in blocking])
        findings = check_answers(schema, rows, previous)
    review = [(x.row, x.field_id) for x in findings if x.level < 3]
    return Checked(rows, findings, asked_again, list(dict.fromkeys(review)))
