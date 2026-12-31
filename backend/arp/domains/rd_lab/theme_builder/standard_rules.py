"""The standard rules between the values of an activity (spec theme-lab-schema-rules, slice 2).

Level 2 of the rules of a schema: a number that says "on the market" needs the answer "yes" for it, and the shares of all activities
add up to at most 101. A rule is made when all its values are on. One that was not changed by a person ("untouched": it reads as the
code would write it from its own values) leaves with a value it names and is written again when an activity comes or goes; a changed
one stays, so that switching off its value is refused and names it."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from arp.core.rule_formula import FormulaError, FormulaField, parse
from arp.schemas.datapoints import FieldDefinition
from arp.schemas.rules import FieldRule, FormulaExample, FormulaRule, rule_inputs
from arp.schemas.schema_template import MIN_WORDS

STAGE = "stage_commercial"
SHARES = ("revenue_pct", "capex_pct")
PREFIX = "std_"
ROUNDING = 101  # the shares of all activities add up to 100, one point for rounding
_ON_THE_MARKET = '[{h}] = "first_commercial" or [{h}] = "series_production"'

# The instruction a schema from before slice 1 holds for these three values: brought to the new one when a person did not change it.
_GUARD = "Extract only what the company explicitly states about this specific activity, with a verbatim quote. Never estimate, infer or compute a value."
OLD_INSTRUCTION = {
    "capacity": f"{_GUARD} Installed or planned capacity for this activity, with its unit and whether installed or planned, in raw_value_text.",
    "capex_amount": f"{_GUARD} The stated amount for this activity, with currency and fiscal year in raw_value_text; company-wide totals do not count.",
    "rd_pct": (
        "Extract an EXPLICITLY stated R&D-spend-as-percentage-of-revenue figure, but only when the disclosure also names or clearly describes R&D "
        "effort specifically tied to this activity (a named program, product line, or research focus area) -- not just a bare company-wide R&D % "
        "with no connection to this activity. If the company discloses a company-wide R&D % alongside explicit commentary on this activity's R&D "
        "effort, extract the company-wide % and note in raw_value_text that it is company-wide, not activity-specific. NEVER estimate, infer, or "
        "compute a figure that isn't explicitly stated."),
}


@dataclass(frozen=True)
class _Own:
    """A rule of one activity: the value that holds it, a condition on that value, and the answer it needs for "on the market"."""

    name: str
    holder: str
    only_if: str
    kept: dict[str, object]  # the holder's example value and the answer, for the example that is kept
    broken: dict[str, object]


_OWN = (
    _Own("market_share", "revenue_pct", "[{h}] > 0", {"h": 50.0, "s": True}, {"h": 50.0, "s": False}),
    _Own("market_revenue", "revenue_amount", "[{h}] > 0", {"h": 40.0, "s": True}, {"h": 40.0, "s": False}),
    _Own("market_milestone", "milestone", _ON_THE_MARKET, {"h": "series_production", "s": True}, {"h": "first_commercial", "s": False}),
)
_NAMES = {r.name for r in _OWN} | {f"{key}_sum" for key in SHARES}


def rule_id(name: str, activity_id: str) -> str:
    return f"{PREFIX}{name}_{activity_id}"


def name_of(rule: FormulaRule) -> str | None:
    """"market_share" of "std_market_share_a1"; None for a rule that is not one of ours."""
    return next((n for n in _NAMES if rule.rule_id.startswith(f"{PREFIX}{n}_")), None)


def is_standard(rule: object) -> bool:
    return isinstance(rule, FormulaRule) and name_of(rule) is not None


def _make(rule_id_: str, test: str, only_if: str | None, examples: list[tuple[dict[str, object], str]], fields: list[FormulaField]) -> FormulaRule | None:
    try:
        tree = parse(test, fields)
        condition = parse(only_if, fields, beside=tree) if only_if else None
    except FormulaError:
        return None  # a value that a person changed to another type cannot take the rule
    return FormulaRule(rule_id=rule_id_, kind="formula", test=tree, only_if=condition, examples=[FormulaExample(values=v, expect=e) for v, e in examples])


def _own_rule(spec: _Own, activity_id: str, holder: str, stage: str, fields: list[FormulaField]) -> FormulaRule | None:
    keyed = lambda example: {holder if k == "h" else stage: v for k, v in example.items()}  # noqa: E731
    return _make(rule_id(spec.name, activity_id), f"[{stage}] = yes", spec.only_if.format(h=holder),
                 [(keyed(spec.kept), "kept"), (keyed(spec.broken), "broken")], fields)


def _sum_rule(key: str, activity_id: str, parts: list[str], fields: list[FormulaField]) -> FormulaRule | None:
    test = f"sum_found({', '.join(f'[{p}]' for p in parts)}) <= {ROUNDING}"
    return _make(rule_id(f"{key}_sum", activity_id), test, None, [({parts[0]: 50.0, parts[1]: 50.0}, "kept"), ({parts[0]: 60.0, parts[1]: 60.0}, "broken")], fields)


class Standard:
    """The standard rules of a theme for a list of fields: `wanted` is what a schema should hold, `untouched` whether a stored
    rule still reads as the code writes it from the values it names."""

    def __init__(self, taxonomy_id: str, activity_ids: list[str], fields: list[FieldDefinition]) -> None:
        self.taxonomy_id, self.activity_ids = taxonomy_id, activity_ids
        self.present = {f.field_id for f in fields}
        self.formula_fields = [f.for_formulas() for f in fields]

    def _fid(self, activity_id: str, key: str) -> str:
        return f"{self.taxonomy_id}_{activity_id}_{key}"

    def wanted(self) -> dict[tuple[str, str], FormulaRule]:
        """(the value that holds it, the rule id) -> the rule, for every standard rule whose values are all on."""
        out: list[tuple[str, FormulaRule | None]] = []
        for a in self.activity_ids:
            stage = self._fid(a, STAGE)
            for spec in _OWN:
                holder = self._fid(a, spec.holder)
                if holder in self.present and stage in self.present:
                    out.append((holder, _own_rule(spec, a, holder, stage, self.formula_fields)))
        for key in SHARES:
            having = [(a, self._fid(a, key)) for a in self.activity_ids if self._fid(a, key) in self.present]
            if len(having) >= 2:
                parts = [fid for _, fid in having]
                out += [(fid, _sum_rule(key, a, parts, self.formula_fields)) for a, fid in having]
        return {(h, r.rule_id): r for h, r in out if r is not None}

    def untouched(self, rule: FormulaRule, holder: str, inputs: list[str] | None = None) -> bool:
        """Whether the rule reads as the code writes it from the values it names."""
        name = name_of(rule)
        activity_id = rule.rule_id.removeprefix(f"{PREFIX}{name}_")
        named = rule_inputs(rule) if inputs is None else inputs
        if name.endswith("_sum"):
            again = _sum_rule(name.removesuffix("_sum"), activity_id, named, self.formula_fields) if len(named) >= 2 else None
        else:
            stage = next((i for i in named if i != holder), None)
            again = _own_rule(next(s for s in _OWN if s.name == name), activity_id, holder, stage, self.formula_fields) if stage else None
        return again is not None and again.model_dump(mode="json") == rule.model_dump(mode="json")


def missing(taxonomy_id: str, activity_ids: list[str], fields: list[FieldDefinition]) -> int:
    """How many standard rules a schema lacks or holds in an outdated form, the same rule in several activities counted once."""
    std = Standard(taxonomy_id, activity_ids, fields)
    held = {f.field_id: {r.rule_id: r for r in f.rules if is_standard(r)} for f in fields}
    lacking: set[str] = set()
    for (holder, rid), rule in std.wanted().items():
        stored = held.get(holder, {}).get(rid)
        if stored is None or (_dump(stored) != _dump(rule) and std.untouched(stored, holder)):
            lacking.add(name_of(rule))
    return len(lacking)


def _dump(rule: FormulaRule) -> dict:
    return rule.model_dump(mode="json")


def settle(
    taxonomy_id: str, activity_ids: list[str], before: list[FieldDefinition], after: list[FieldDefinition], *, add: bool = False,
) -> list[FieldDefinition]:
    """`after` with its standard rules in line with its values. A rule that names a value that is gone leaves with it when it is
    untouched (a share rule is written again for the values that are left, and leaves below two); a changed one stays, and the
    caller refuses to drop its value. With `add`, every missing rule is added and an outdated untouched one is written anew."""
    known = {f.field_id: f for f in [*before, *after]}
    std = Standard(taxonomy_id, activity_ids, list(known.values()))  # reads a rule that names a value that is gone, too
    wanted = Standard(taxonomy_id, activity_ids, after).wanted()
    present = {f.field_id for f in after}
    out = []
    for f in after:
        rules: list[FieldRule] = []
        for rule in f.rules:
            named = rule_inputs(rule)
            if not is_standard(rule) or not std.untouched(rule, f.field_id):
                rules.append(rule)  # not ours, or changed by a person
            elif all(i in present for i in named):
                again = wanted.get((f.field_id, rule.rule_id))
                rules.append(again if add and again is not None else rule)
            elif name_of(rule).endswith("_sum"):
                left = [i for i in named if i in present]
                shorter = _sum_rule(name_of(rule).removesuffix("_sum"), rule.rule_id.removeprefix(f"{PREFIX}{name_of(rule)}_"), left, std.formula_fields) if len(left) >= 2 else None
                if shorter is not None:
                    rules.append(shorter)
        if add:
            held = {r.rule_id for r in rules}
            rules += [r for (holder, rid), r in wanted.items() if holder == f.field_id and rid not in held]
        out.append(f if rules == f.rules else f.with_rules_replaced(rules=rules))
    return out


def fill_template(fields: list[FieldDefinition], generated: Callable[[str], tuple[str, FieldDefinition] | None]) -> list[FieldDefinition]:
    """A generated value of a schema from before gets the entries of the template it lacks, and the new instruction of three values
    if a person did not change it. What a person set stays. `generated(field_id)` is (its key, what the code writes for it now)."""
    out = []
    for f in fields:
        found = generated(f.field_id)
        if found is None:
            out.append(f)
            continue
        key, new = found
        update: dict[str, object] = {}
        for entry in ("group", "whose", "part", "part_words", "does_not_count", "value_kind", "measured_against", "unit_as_printed"):
            if not getattr(f, entry) and getattr(new, entry):
                update[entry] = getattr(new, entry)
        limits = {k: getattr(new.check_config, k) for k in ("min_value", "max_value", "non_negative")
                  if not getattr(f.check_config, k) and getattr(new.check_config, k)}
        if limits:
            update["check_config"] = f.check_config.model_copy(update=limits)
        if len(f.seed_keywords) < MIN_WORDS:
            update["seed_keywords"] = list(dict.fromkeys([*f.seed_keywords, *new.seed_keywords]))
        if f.extraction_instructions == OLD_INSTRUCTION.get(key):
            update["extraction_instructions"] = new.extraction_instructions
        out.append(f.model_copy(update=update) if update else f)
    return out
