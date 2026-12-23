"""Rules that apply during extraction (spec schema-workbench-a, "During extraction"): the question about a field names the rules its
answer must keep, and a field whose answer breaks one of them is read once more."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace

from arp.checks.field_rules import SchemaRule, rule_outcome, schema_rules
from arp.checks.rules import format_value, pick
from arp.checks.types import CheckContext
from arp.schemas.datapoints import CheckOutcome, DataPointSchema, ExtractedField, FieldDefinition, SecondReading, ValueState

logger = logging.getLogger(__name__)

Read = Callable[[FieldDefinition], Awaitable[list[ExtractedField]]]


@dataclass(frozen=True)
class _Break:
    """A row of the field in question that breaks a rule, and the row the rule was checked on: another field's for "A needs B"."""

    row: ExtractedField
    rule: SchemaRule
    checked: ExtractedField

    def key(self) -> str:
        own = self.rule.field_id == self.row.field_id
        return self.rule.key if own else f"{self.rule.field_id}/{self.rule.key}"


def rules_to_keep(schema: DataPointSchema) -> dict[str, list[SchemaRule]]:
    """The rules that apply during extraction, by the field whose answer must keep them."""
    out: dict[str, list[SchemaRule]] = {}
    for rule in schema_rules(schema):
        if rule.during:
            out.setdefault(rule.asked_of, []).append(rule)
    return out


def _lines(items: list[str]) -> str:
    return "\n".join(f"- {i}" for i in dict.fromkeys(items))


def with_rules(field: FieldDefinition, rules: list[SchemaRule]) -> FieldDefinition:
    """The field as the model is asked about it: its instructions, then the rules the answer must keep."""
    text = f"{field.extraction_instructions}\n\nRules this answer must keep:\n{_lines([r.sentence for r in rules])}"
    return field.model_copy(update={"extraction_instructions": text})


def _answer(row: ExtractedField) -> str:
    if not _found(row):
        return "no answer"
    return f"{format_value(row.value)}{f' {row.unit}' if row.unit else ''}{f' for {row.period_end}' if row.period_end else ''}"


def _asked_again(field: FieldDefinition, breaks: list[_Break]) -> FieldDefinition:
    text = (
        f"{field.extraction_instructions}\n\nThis is a second reading. The first answer was:\n{_lines([_answer(b.row) for b in breaks])}\n"
        f"It breaks:\n{_lines([b.rule.sentence for b in breaks])}\n"
        "Read the evidence again and answer with what it says. Never change a value only to keep a rule."
    )
    return field.model_copy(update={"extraction_instructions": text})


def _found(row: ExtractedField) -> bool:
    return row.value_state in (ValueState.FOUND, ValueState.ZERO)


def _settled(row: ExtractedField) -> bool:
    """A value that is not read again: from a tagged filing, reused from an earlier run, or corrected."""
    return row.method == "tagged" or row.reused_from_run is not None or bool(row.corrections)


class _Checked:
    """The rules about one field's answer, checked against whatever rows stand."""

    def __init__(self, schema: DataPointSchema, ctx: CheckContext, field_id: str) -> None:
        self.specs = {f.field_id: f for f in schema.fields}
        self.ctx, self.rules = ctx, [r for r in schema_rules(schema) if r.asked_of == field_id]

    def outcome(self, rule: SchemaRule, row: ExtractedField, rows: list[ExtractedField]) -> CheckOutcome:
        return rule_outcome(rule.key, self.specs[rule.field_id], row, replace(self.ctx, record_fields=rows))

    def breaks(self, rows: list[ExtractedField]) -> list[_Break]:
        out = []
        for rule in self.rules:
            for checked in rows:
                if checked.field_id != rule.field_id or self.outcome(rule, checked, rows) != CheckOutcome.FAIL:
                    continue
                own = rule.asked_of == rule.field_id
                row = checked if own else pick(rule.asked_of, checked, replace(self.ctx, record_fields=rows))
                if row is not None:
                    out.append(_Break(row, rule, checked))
        return out

    def better(self, fixed: list[_Break], new: list[ExtractedField], before: list[ExtractedField], after: list[ExtractedField]) -> bool:
        """With `new` in place every rule of `fixed` was checked and is kept, and `after` breaks no rule that `before` keeps."""
        for b in fixed:
            checked = b.checked if any(r is b.checked for r in after) else new[0]
            if self.outcome(b.rule, checked, after) != CheckOutcome.PASS:
                return False
        known = {(b.key(), b.row.period_end) for b in self.breaks(before)}
        return all((b.key(), b.row.period_end) in known for b in self.breaks(after))


def _note(used: bool, other: ExtractedField | None, breaks: list[_Break]) -> dict:
    """The mark on a row that had a broken rule; `other` is the reading that was not kept."""
    found = other is not None and _found(other)
    page = other.citations[0].page if found and other.citations else None
    return {"second_reading": SecondReading(
        used=used, value=other.value if found else None, unit=other.unit if found else None, page=page,
        rules=list(dict.fromkeys(b.key() for b in breaks)))}


def _swapped(rows: list[ExtractedField], old: list[ExtractedField], new: list[ExtractedField]) -> list[ExtractedField]:
    """`rows` with `new` where the first of `old` stood, and the others of `old` gone."""
    gone = {id(r) for r in old}
    at = next(i for i, r in enumerate(rows) if id(r) in gone)
    return [*rows[:at], *new, *(r for r in rows[at:] if id(r) not in gone)]


def _judge_unanswered(checked: _Checked, breaks: list[_Break], second: list[ExtractedField], rows: list[ExtractedField],
                      field_id: str) -> list[ExtractedField]:
    """The first reading found nothing at all: the second one's rows stand in its place together, or not at all."""
    first = [r for r in rows if r.field_id == field_id]
    covered = {r.period_end for r in second}
    new = [*second, *(r for r in first if r.period_end is not None and r.period_end not in covered)]
    trial = _swapped(rows, first, new)
    if second and checked.better(breaks, second, rows, trial):
        note = _note(True, None, breaks)
        return _swapped(trial, second, [r.model_copy(update=note) for r in second])
    for row in {id(b.row): b.row for b in breaks}.values():
        mine = [b for b in breaks if b.row is row]
        other = next((r for r in second if r.period_end == row.period_end), second[0] if second else None)
        rows = _swapped(rows, [row], [row.model_copy(update=_note(False, other, mine))])
    return rows


def _judge(checked: _Checked, breaks: list[_Break], second: list[ExtractedField], rows: list[ExtractedField]) -> list[ExtractedField]:
    """Each row with a broken rule is replaced by the second reading of its period, when that one is better."""
    for old in {id(b.row): b.row for b in breaks}.values():
        mine = [b for b in breaks if b.row is old]
        new = next((r for r in second if r.period_end == old.period_end), None)
        trial = _swapped(rows, [old], [new]) if new else rows
        if new and checked.better(mine, [new], rows, trial):
            rows = _swapped(rows, [old], [new.model_copy(update=_note(True, old, mine))])
        else:
            rows = _swapped(rows, [old], [old.model_copy(update=_note(False, new, mine))])
    return rows


async def read_again(
    schema: DataPointSchema, rows: list[ExtractedField], ctx: CheckContext, asked: dict[str, FieldDefinition], read: Read
) -> list[ExtractedField]:
    """`rows` after the second readings. `asked` holds the fields that were read in this run, as the model was asked about them;
    `read` reads one of them. At most one second reading per field, in schema order, each against the values that stand then. A reading
    that fails counts as one without an answer."""
    to_keep = rules_to_keep(schema)
    for field in schema.fields:
        if field.field_id not in asked or field.field_id not in to_keep:
            continue
        checked = _Checked(schema, ctx, field.field_id)
        breaks = [b for b in checked.breaks(rows) if b.rule.during and not _settled(b.row)]
        if not breaks:
            continue
        try:
            second = [r for r in await read(_asked_again(asked[field.field_id], breaks)) if _found(r)]
        except Exception as exc:  # noqa: BLE001 -- the first reading stands, and the run goes on
            logger.warning("second reading of %s failed: %s", field.field_id, exc)
            second = []
        if any(_found(r) for r in rows if r.field_id == field.field_id):
            rows = _judge(checked, breaks, second, rows)
        else:
            rows = _judge_unanswered(checked, breaks, second, rows, field.field_id)
    return rows
