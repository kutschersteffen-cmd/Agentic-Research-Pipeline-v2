from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, model_serializer, model_validator

from arp.core.rule_formula import (
    Facts,
    FormulaError,
    FormulaField,
    Read,
    Tree,
    Verdict,
    check_stored,
    check_tree,
    example_facts,
    parse,
    reads,
    rename_fields,
    rename_key,
    run_rule,
)
from arp.core.rule_formula import rule_sentence as formula_sentence

Scalar = bool | str | float


class _RuleBase(BaseModel):
    rule_id: str
    when: Scalar | None = Field(default=None, description="Applies only when the checked field has this value; empty = whenever found.")


class Condition(BaseModel):
    field: str
    op: Literal[">=", "<=", ">", "<", "="]
    value: float


class RequiresRule(_RuleBase):
    kind: Literal["requires"]
    field: str
    equals: Scalar | None = Field(default=None, description="The value the field must have; empty = any found answer will do.")

    @model_serializer(mode="wrap")
    def _omit_unset(self, handler):
        # an unset key stays out of the dump, as in the other rules
        out = handler(self)
        if self.equals is None:
            out.pop("equals", None)
        return out


class ThresholdRule(_RuleBase):
    kind: Literal["threshold"]
    conditions: list[Condition] = Field(min_length=1)


class SeriesRule(_RuleBase):
    kind: Literal["series"]
    field: str
    years: int
    trend: Literal["none", "down", "up"] = "none"

    @model_validator(mode="after")
    def _years_in_range(self) -> SeriesRule:
        if not 1 <= self.years <= 5:
            raise ValueError(f"rule {self.rule_id}: years must be between 1 and 5")
        return self


class LabelRule(_RuleBase):
    kind: Literal["label"]
    field: str
    not_in: list[str] = Field(min_length=1)


Formula = Literal[
    "ratio_pct", "sum", "difference", "quotient", "roll_forward", "annual_reduction_pct", "actual_reduction_pct", "path_gap_pct"
]
# Inputs a formula takes, in order: (fewest, most); None = any number.
FORMULA_ARITY: dict[str, tuple[int, int | None]] = {
    "ratio_pct": (2, 2), "sum": (2, None), "difference": (2, 2), "quotient": (2, 2), "roll_forward": (2, 2),
    "annual_reduction_pct": (3, 3), "actual_reduction_pct": (3, 3), "path_gap_pct": (5, 5),
}
# Positions of the inputs that describe a plan (base value, reduction, years); the others are read per period.
PLAN_INPUTS: dict[str, frozenset[int]] = {
    "annual_reduction_pct": frozenset({0, 1, 2}), "actual_reduction_pct": frozenset({0, 2}),
    "path_gap_pct": frozenset({0, 1, 2, 3}),
}


def _check_shape(who: str, formula: str, inputs: list[str], factor: float | None) -> None:
    low, high = FORMULA_ARITY.get(formula, (1, None))
    if len(inputs) < low or (high is not None and len(inputs) > high):
        need = f"exactly {low}" if low == high else f"at least {low}"
        raise ValueError(f"{who}: {formula} needs {need} inputs")
    if factor is not None and formula != "quotient":
        raise ValueError(f"{who}: factor is only for quotient")


class ComputedRule(_RuleBase):
    kind: Literal["computed"]
    formula: Formula
    inputs: list[str]
    tolerance: float = 0
    tolerance_pct: float | None = Field(default=None, description="Relative to the expected value; the larger of tolerance and this counts.")
    factor: float | None = Field(default=None, description="quotient only: multiplies the result.")
    skip_missing: bool = Field(default=False, description="A missing input makes the rule not applicable instead of failing it.")

    @model_validator(mode="after")
    def _shape(self) -> ComputedRule:
        if self.tolerance < 0 or (self.tolerance_pct is not None and self.tolerance_pct < 0):
            raise ValueError(f"rule {self.rule_id}: tolerance must not be negative")
        _check_shape(f"rule {self.rule_id}", self.formula, self.inputs, self.factor)
        return self

    @model_serializer(mode="wrap")
    def _omit_unset(self, handler):
        # unset keys stay out of the dump, so stored field definitions keep their content hash
        out = handler(self)
        for key, unset in (("tolerance_pct", None), ("factor", None), ("skip_missing", False)):
            if out.get(key) == unset:
                out.pop(key, None)
        return out


class ComputedFrom(BaseModel):
    """A field made from other fields of the same schema by a formula, never sent to the model."""

    formula: Literal[
        "ratio_pct", "sum", "difference", "quotient", "annual_reduction_pct", "actual_reduction_pct", "path_gap_pct", "all_found"
    ]
    inputs: list[str] = Field(min_length=1)
    factor: float | None = None

    @model_validator(mode="after")
    def _shape(self) -> ComputedFrom:
        if self.formula != "all_found":
            _check_shape("computed_from", self.formula, self.inputs, self.factor)
        elif self.factor is not None:
            raise ValueError("computed_from: factor is only for quotient")
        return self


SectorPrefix = Annotated[str, Field(pattern=r"\S")]  # a blank one would match every company
ExampleValue = bool | FiniteFloat | str | list[FiniteFloat]
OUTCOME_NAMES = {"kept": "Kept", "broken": "Broken", "not_checked": "Not checked", "does_not_apply": "Does not apply"}


class FormulaExample(BaseModel):
    model_config = ConfigDict(extra="forbid")

    values: dict[str, ExampleValue] = Field(description="By `Read.key`; in the units of the fields.")
    expect: Literal["kept", "broken", "not_checked"]


class FormulaRule(BaseModel):
    """A formula an analyst wrote as one line (`arp.core.rule_formula`), checked once per found row of the field that holds it."""

    model_config = ConfigDict(extra="forbid")

    rule_id: str
    kind: Literal["formula"]
    test: Tree
    only_if: Tree | None = Field(default=None, description="The rule applies only when this is true.")
    sectors: list[SectorPrefix] = Field(default_factory=list, description="ISIC Rev.4 code prefixes; empty = every sector.")
    if_missing: Literal["not_checked", "review"] = "not_checked"
    if_broken: Literal["review", "note"] = "review"
    examples: list[FormulaExample] = Field(default_factory=list)

    @model_validator(mode="after")
    def _shape(self) -> FormulaRule:
        for tree in self.trees():
            check_stored(tree)
        keys = {r.key for r in self.reads()}
        for n, example in enumerate(self.examples, 1):
            for key in example.values:
                if key not in keys:
                    raise ValueError(f"Example {n} has a value the rule does not read: {key}.")
        return self

    @model_serializer(mode="wrap")
    def _omit_default(self, handler):
        out = handler(self)
        for key, default in (("only_if", None), ("sectors", []), ("if_missing", "not_checked"), ("if_broken", "review"), ("examples", [])):
            if out.get(key) == default:
                out.pop(key, None)
        return out

    def trees(self) -> list[Tree]:
        return [self.test] if self.only_if is None else [self.test, self.only_if]

    def reads(self) -> list[Read]:
        """What the rule reads, the condition first."""
        return reads(self.only_if, self.test)

    def questions(self) -> list[str]:
        """What it asks the report, the condition's questions first."""
        return [r.question for r in self.reads() if r.question]

    def check(self, fields: list[FormulaField]) -> None:
        """Raises the `FormulaError` the formula or its condition would get as text."""
        check_tree(self.test, fields)
        if self.only_if is not None:
            check_tree(self.only_if, fields, beside=self.test)

    def sentence(self, fields: list[FormulaField]) -> str:
        return formula_sentence(self.test, self.only_if, self.sectors, fields)

    def verdict(self, fields: list[FormulaField], facts: Facts) -> Verdict:
        """What the rule says about these values, for a company of its sectors."""
        return run_rule(self.test, self.only_if, fields, facts)

    def try_example(self, values: dict[str, Any], fields: list[FormulaField]) -> Verdict:
        return self.verdict(fields, example_facts(values, fields))

    def renamed(self, new: Callable[[str], str]) -> FormulaRule:
        return self.model_copy(update={
            "test": rename_fields(self.test, new), "only_if": self.only_if and rename_fields(self.only_if, new),
            "examples": [e.model_copy(update={"values": {rename_key(k, new): v for k, v in e.values.items()}}) for e in self.examples]})

    def release_problem(self, fields: list[FormulaField]) -> str | None:
        """Why the rule's examples do not show yet that it does what was meant."""
        for n, example in enumerate(self.examples, 1):
            got = self.try_example(example.values, fields).outcome
            if got != example.expect:
                return f"Rule “{self.sentence(fields)}”: example {n} gives {OUTCOME_NAMES[got]}, not {OUTCOME_NAMES[example.expect]}."
        if not {"kept", "broken"} <= {e.expect for e in self.examples}:
            return f"Rule “{self.sentence(fields)}” needs one example that is kept and one that is broken."
        return None


def rule_from_text(rule: dict, own: list[FormulaField]) -> FormulaRule:
    """A rule as the data files of the shipped schemas write it: its formula is text over the names or ids of the fields `own`."""
    try:
        test = parse(rule["formula"], own)
        only_if = parse(rule["only_if"], own, beside=test) if "only_if" in rule else None
    except FormulaError as error:
        raise ValueError(f"rule {rule['rule_id']}: {error.message}") from error
    return FormulaRule(rule_id=rule["rule_id"], kind="formula", test=test, only_if=only_if, if_broken=rule.get("if_broken", "review"), examples=rule["examples"])


# The kinds a model may suggest; it is never offered a formula.
_FixedRule = RequiresRule | ThresholdRule | SeriesRule | LabelRule | ComputedRule
SuggestedRule = Annotated[_FixedRule, Field(discriminator="kind")]
FieldRule = Annotated[_FixedRule | FormulaRule, Field(discriminator="kind")]


def rule_inputs(rule: FieldRule) -> list[str]:
    """Field ids the rule reads, in the order it names them; a formula may name the field that holds it."""
    if isinstance(rule, ThresholdRule):
        ids = [c.field for c in rule.conditions]
    elif isinstance(rule, ComputedRule):
        ids = rule.inputs
    elif isinstance(rule, FormulaRule):
        ids = [r.field_id for r in rule.reads() if r.field_id]
    else:
        ids = [rule.field]
    return list(dict.fromkeys(ids))


def with_new_ids(rule: FieldRule, new: Callable[[str], str]) -> FieldRule:
    """The rule with every field id it names replaced."""
    if isinstance(rule, FormulaRule):
        return rule.renamed(new)
    if isinstance(rule, ThresholdRule):
        return rule.model_copy(update={"conditions": [c.model_copy(update={"field": new(c.field)}) for c in rule.conditions]})
    if isinstance(rule, ComputedRule):
        return rule.model_copy(update={"inputs": [new(i) for i in rule.inputs]})
    return rule.model_copy(update={"field": new(rule.field)})
