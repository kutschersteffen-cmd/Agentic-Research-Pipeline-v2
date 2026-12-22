"""The rule wire format of a rating metric (D22) and the default rating scales (D8)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import AliasChoices, BaseModel, Field, field_validator

from arp.domains.transition.scorecard import ast

Grade = Literal["A", "B", "C", "D", "E", "F"]  # arp/stewardship/worklist.py::GRADES


def _checked_ast(node: dict) -> dict:
    ast.check(node)
    return node


class YesNoRule(BaseModel):
    type: Literal["yes_no"]


class ScaleBand(BaseModel):
    op: Literal[">=", ">", "=", "<=", "<"]
    value: float
    score: float


class ScaleRule(BaseModel):
    type: Literal["scale"]
    bands: list[ScaleBand] = Field(min_length=1)


class EnumRule(BaseModel):
    type: Literal["enum"]
    map: dict[str, float] = Field(min_length=1)


class ConditionalRule(BaseModel):
    type: Literal["conditional"]
    ast: dict

    _check = field_validator("ast")(_checked_ast)


Rule = Annotated[YesNoRule | ScaleRule | EnumRule | ConditionalRule, Field(discriminator="type")]


class IndicatorSpec(BaseModel):
    id: str
    weight: float = Field(default=1.0, ge=0)
    missing_policy: Literal["score_0", "reweight", "exclude"] = "score_0"
    rule: Rule


class Band(BaseModel):
    letter: str = Field(validation_alias=AliasChoices("letter", "label", "rating", "name", "grade"))
    min: float | None = Field(default=None, validation_alias=AliasChoices("min", "min_score", "gte", "threshold", "lower"))
    stewardiq_grade: Grade


class CustomScale(BaseModel):
    bands: list[Band] = Field(min_length=1)
    redline_cap_band: str | None = None


def _bands(rows: list[tuple[str, float | None, str]]) -> list[Band]:
    return [Band(letter=letter, min=low, stewardiq_grade=grade) for letter, low, grade in rows]


SCALES: dict[str, CustomScale] = {
    "7_band": CustomScale(redline_cap_band="BB", bands=_bands([
        ("AAA", 85, "A"), ("AA", 70, "B"), ("A", 55, "B"), ("BBB", 40, "C"), ("BB", 25, "D"), ("B", 10, "E"),
        ("CCC", None, "F")])),
    "5_band": CustomScale(redline_cap_band="C", bands=_bands([
        ("A+", 80, "A"), ("A", 60, "B"), ("B", 40, "C"), ("C", 20, "D"), ("D", None, "E")])),
}
