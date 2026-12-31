"""The rules of a schema's fields as one list: the checks a person can set in `check_config` and the typed `rules`.

Everything that shows, asks or tests a rule reads it here, so a rule has one key, one sentence and one outcome everywhere. The
browser's copy of the list is `frontend/src/lib/fieldRules.ts`; both are tested on `tests/fixtures/field_rules.json`."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from arp.checks import plausibility
from arp.checks.rules import evaluate_rules, format_value, rule_sentence
from arp.checks.types import Check, CheckContext
from arp.schemas.datapoints import CheckOutcome, DataPointSchema, ExtractedField, FieldDataType, FieldDefinition
from arp.schemas.rules import FormulaRule, RequiresRule, rule_inputs


@dataclass(frozen=True)
class SchemaRule:
    key: str  # unique within the field: `le_of:<field id>`, `sum_of`, `range`, …, `rule:<rule id>`
    field_id: str  # the field that holds the rule
    sentence: str
    reads: tuple[str, ...]  # the other fields it reads
    during: bool  # the first question already names it
    level: int  # `rule_level`
    asked_again: bool  # broken, it is read again before a person sees it: level 1 or 2, and not a formula that asks the report itself
    asked_of: str  # the field whose answer it is about: the holder, or for "A needs B" the needed field B

    def key_on(self, field_id: str) -> str:
        """How a row of `field_id` names the rule: by its key alone when that field holds it, else as `<holder>/<key>`."""
        return self.key if field_id == self.field_id else f"{self.field_id}/{self.key}"


_CHECKS: dict[str, Check] = {
    "le_of": plausibility.check_less_or_equal, "sum_of": plausibility.check_sum_identity, "range": plausibility.check_range,
    "non_negative": plausibility.check_sign, "part_of": plausibility.check_part_of_whole, "ratio_of": plausibility.check_ratio,
    "sum_target": plausibility.check_sum_to_target,
}


def _with_unit(value: float, field: FieldDefinition) -> str:
    unit = field.unit or ("%" if field.data_type == FieldDataType.PERCENTAGE else "")
    return f"{format_value(value)} {unit}".rstrip()


def _range_sentence(f: FieldDefinition) -> str:
    low, high = f.check_config.min_value, f.check_config.max_value
    if low is None:
        return f"{f.name} is at most {_with_unit(high, f)}"
    if high is None:
        return f"{f.name} is at least {_with_unit(low, f)}"
    return f"{f.name} is between {format_value(low)} and {_with_unit(high, f)}"


def _check_sentence(kind: str, target: str, f: FieldDefinition, name: Callable[[str], str]) -> str:
    c = f.check_config
    if kind == "range":
        return _range_sentence(f)
    if kind == "non_negative":
        return f"{f.name} is not negative"
    if kind == "sum_of":
        return f"{' + '.join(map(name, c.sum_of))} add up to {f.name}"
    if kind == "ratio_of":
        return f"{f.name} is {name(c.ratio_of[0])} as a share of {name(c.ratio_of[1])}"
    if kind == "sum_target":
        total = name(c.sum_target_field) if c.sum_target_field else _with_unit(c.sum_target, f)
        return f"{', '.join(map(name, c.sum_of))} and {f.name} add up to {total}"
    return f"{f.name} is not larger than {name(target if kind == 'le_of' else c.part_of)}"


def _check_reads(kind: str, target: str, f: FieldDefinition) -> tuple[str, ...]:
    c = f.check_config
    reads = {
        "range": [], "non_negative": [], "le_of": [target], "sum_of": c.sum_of, "part_of": [c.part_of], "ratio_of": c.ratio_of,
        "sum_target": [*c.sum_of, *([c.sum_target_field] if c.sum_target_field else [])],
    }
    return tuple(reads[kind])


_EACH_VALUE = ("range", "non_negative", "data_type", "allowed_values")
_PLAUSIBILITY = ("prior_change_max", "cross_source_tolerance")


def rule_level(key: str, field: FieldDefinition) -> int:
    """The level of the template's check rules that `key` of `field` belongs to: 1 each value, 2 values against each other, 3 plausibility,
    which only leaves a note. Takes the keys of `rule_keys` and those of the checks that every value gets."""
    if key in _EACH_VALUE:
        return 1
    notes = {f"rule:{r.rule_id}" for r in field.rules if isinstance(r, FormulaRule) and r.if_broken == "note"}
    return 3 if key in _PLAUSIBILITY or key in notes else 2


def _field_rules(field: FieldDefinition, schema: DataPointSchema, names: dict[str, str]) -> list[SchemaRule]:
    typed = {r.rule_id: r for r in field.rules}
    out = []
    for key in field.rule_keys():
        kind, _, target = key.partition(":")
        asked_of, asks_itself = field.field_id, False
        if kind == "rule":
            rule = typed[target]
            sentence, reads = rule_sentence(rule, field.field_id, schema), tuple(i for i in rule_inputs(rule) if i != field.field_id)
            if isinstance(rule, RequiresRule) and rule.equals is None:
                asked_of = rule.field
            asks_itself = isinstance(rule, FormulaRule) and bool(rule.questions())
        else:
            sentence, reads = _check_sentence(kind, target, field, lambda i: names.get(i, i)), _check_reads(kind, target, field)
        level = rule_level(key, field)
        out.append(SchemaRule(key, field.field_id, sentence, reads, key in field.during_extraction, level, level < 3 and not asks_itself, asked_of))
    return out


def schema_rules(schema: DataPointSchema) -> list[SchemaRule]:
    """Every rule of the schema: in schema order of the field that holds it, then in the order of that field's `rule_keys`."""
    names = {f.field_id: f.name for f in schema.fields}
    return [rule for f in schema.fields for rule in _field_rules(f, schema, names)]


def rule_outcome(key: str, field: FieldDefinition, row: ExtractedField, ctx: CheckContext) -> CheckOutcome:
    """What one rule of `field` says about one of its rows; `not_applicable` when it could not be checked."""
    kind, _, target = key.partition(":")
    if kind == "rule":
        only = field.model_copy(update={"rules": [r for r in field.rules if r.rule_id == target]})
        result = evaluate_rules(only, row, ctx)[0]
        return CheckOutcome.NOT_APPLICABLE if result.reason else result.outcome  # with a reason: a formula that could not be checked
    if kind == "le_of":  # the check reads the whole list; here one entry counts
        field = field.model_copy(update={"check_config": field.check_config.model_copy(update={"le_of": [target]})})
    return _CHECKS[kind](field, row, ctx)[0].outcome
