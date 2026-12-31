"""A broken rule of the schema goes back to the model before it goes to a person: the field is read once more (spec argus-checked-reading).
The rules a schema lists as "during extraction" are also named in the first question."""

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
        return self.rule.key_on(self.row.field_id)


def _by_asked(rules: list[SchemaRule]) -> dict[str, list[SchemaRule]]:
    out: dict[str, list[SchemaRule]] = {}
    for rule in rules:
        out.setdefault(rule.asked_of, []).append(rule)
    return out


def rules_to_keep(schema: DataPointSchema) -> dict[str, list[SchemaRule]]:
    """The rules the first question names, by the field whose answer must keep them."""
    if not any(f.during_extraction for f in schema.fields):
        return {}
    return _by_asked([r for r in schema_rules(schema) if r.during])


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
    """A value that is not read again: from a tagged filing, reused from an earlier run, or corrected. A period that code filled in is no correction of the value."""
    return row.method == "tagged" or row.reused_from_run is not None or any(c.rule != "period_fill" for c in row.corrections)


@dataclass(frozen=True)
class _FieldRules:
    """The rules about one field's answer, checked against whatever rows stand."""

    rules: list[SchemaRule]
    specs: dict[str, FieldDefinition]
    ctx: CheckContext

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


def _by_row(breaks: list[_Break]) -> list[list[_Break]]:
    rows: dict[int, list[_Break]] = {}
    for b in breaks:
        rows.setdefault(id(b.row), []).append(b)
    return list(rows.values())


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


def _judge_unanswered(rules: _FieldRules, breaks: list[_Break], second: list[ExtractedField], rows: list[ExtractedField],
                      field_id: str) -> list[ExtractedField]:
    """The first reading found nothing at all: the second one's rows stand in its place together, or not at all."""
    first = [r for r in rows if r.field_id == field_id]
    covered = {r.period_end for r in second}
    new = [*second, *(r for r in first if r.period_end is not None and r.period_end not in covered)]
    trial = _swapped(rows, first, new)
    if second and rules.better(breaks, second, rows, trial):
        note = _note(True, None, breaks)
        return _swapped(trial, second, [r.model_copy(update=note) for r in second])
    for mine in _by_row(breaks):
        row = mine[0].row
        other = next((r for r in second if r.period_end == row.period_end), second[0] if second else None)
        rows = _swapped(rows, [row], [row.model_copy(update=_note(False, other, mine))])
    return rows


def _judge(rules: _FieldRules, breaks: list[_Break], second: list[ExtractedField], rows: list[ExtractedField]) -> list[ExtractedField]:
    """Each row with a broken rule is replaced by the second reading of its period, when that one is better."""
    for mine in _by_row(breaks):
        old = mine[0].row
        new = next((r for r in second if r.period_end == old.period_end), None)
        used = new is not None and rules.better(mine, [new], rows, _swapped(rows, [old], [new]))
        kept, other = (new, old) if used else (old, new)
        rows = _swapped(rows, [old], [kept.model_copy(update=_note(used, other, mine))])
    return rows


async def read_again(ctx: CheckContext, asked: dict[str, FieldDefinition], read: Read) -> list[ExtractedField]:
    """The company's rows (`ctx.record_fields`) after the second readings. `asked` holds the fields that were read in this run, as the model was asked about them;
    `read` reads one of them. At most one second reading per field, in schema order, each against the values that stand then. A reading
    that fails counts as one without an answer."""
    rows, by_asked, specs = ctx.record_fields, _by_asked(schema_rules(ctx.schema)), {f.field_id: f for f in ctx.schema.fields}
    for field in ctx.schema.fields:
        if field.field_id not in asked or not any(r.asked_again for r in by_asked.get(field.field_id, [])):
            continue
        rules = _FieldRules(by_asked[field.field_id], specs, ctx)
        breaks = [b for b in rules.breaks(rows) if b.rule.asked_again and not _settled(b.row)]
        if not breaks:
            continue
        try:
            second = [r for r in await read(_asked_again(asked[field.field_id], breaks)) if _found(r)]
        except Exception as exc:  # noqa: BLE001 -- the first reading stands, and the run goes on
            logger.warning("second reading of %s failed: %s", field.field_id, exc)
            second = []
        if any(_found(r) for r in rows if r.field_id == field.field_id):
            rows = _judge(rules, breaks, second, rows)
        else:
            rows = _judge_unanswered(rules, breaks, second, rows, field.field_id)
    return rows
