from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_serializer, model_validator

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


FieldRule = Annotated[RequiresRule | ThresholdRule | SeriesRule | LabelRule | ComputedRule, Field(discriminator="kind")]


def rule_inputs(rule: FieldRule) -> list[str]:
    """Field ids the rule reads, in the order it names them."""
    if isinstance(rule, ThresholdRule):
        ids = [c.field for c in rule.conditions]
    elif isinstance(rule, ComputedRule):
        ids = rule.inputs
    else:
        ids = [rule.field]
    return list(dict.fromkeys(ids))
