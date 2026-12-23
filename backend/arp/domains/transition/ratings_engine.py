"""Rating format 2 (spec rating-builder-2): pillars > themes > metrics, then cap and notch rules on the letter.

Pure: no I/O. `ratings.py` validates a definition against the field list, feeds the Argus values in and adds the
sources and citations to what comes out.
"""

from __future__ import annotations

import math
import operator
from bisect import bisect_left, bisect_right
from typing import Annotated, Any, Literal

from pydantic import AliasChoices, BaseModel, Field

Grade = Literal["A", "B", "C", "D", "E", "F"]  # arp/stewardship/worklist.py::GRADES
_YES = {"YES", "Y", "TRUE", "1"}
_NO = {"NO", "N", "FALSE", "0"}
_BAND_OPS = {">=": lambda x, v: x >= v, ">": lambda x, v: x > v, "=": lambda x, v: x == v,
             "<=": lambda x, v: x <= v, "<": lambda x, v: x < v}


def _missing(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip().upper() == "N/A")


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or _missing(value):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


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


class IndicatorSpec(BaseModel):
    id: str
    weight: float = Field(default=1.0, ge=0)
    missing_policy: Literal["score_0", "reweight", "exclude"] = "score_0"
    rule: Annotated[YesNoRule | ScaleRule | EnumRule, Field(discriminator="type")]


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


def _yes_no(value: Any) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    text = str(value).strip().upper()
    return 1.0 if text in _YES else 0.0 if text in _NO else None


def top_points(spec: IndicatorSpec) -> float:
    """The most the rule can give: the weighted maximum of `pct_of_max` counts it."""
    rule = spec.rule
    if rule.type == "enum":
        return max(rule.map.values())
    if rule.type == "scale":
        return max(b.score for b in rule.bands)
    return 1.0


def rule_output(spec: IndicatorSpec, values: dict[str, Any]) -> float | None:
    """The rule's output, or None when the indicator is missing."""
    rule = spec.rule
    value = values.get(spec.id)
    if _missing(value):
        return None
    if rule.type == "yes_no":
        return _yes_no(value)
    if rule.type == "enum":
        return rule.map.get(str(value), 0.0)
    x = _number(value)
    if x is None:
        return None
    return next((b.score for b in rule.bands if _BAND_OPS[b.op](x, b.value)), 0.0)


RANK_MAX = 3.0  # a rank metric scores 0 to 3 points
_COMPARE = {"=": operator.eq, "<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}


class RankRule(BaseModel):
    type: Literal["rank"]
    better: Literal["higher", "lower"]


class Metric(BaseModel):
    field_id: str
    weight: float = Field(default=1, ge=0)
    missing_policy: Literal["score_0", "reweight", "exclude"] = "reweight"
    rule: Annotated[YesNoRule | ScaleRule | EnumRule | RankRule, Field(discriminator="type")]


class Theme(BaseModel):
    id: str
    name: str = ""
    weight: float = Field(default=100, ge=0)
    combine: Literal["weighted", "weakest", "staircase"] = "weighted"
    metrics: list[Metric] = Field(min_length=1)


class Pillar(BaseModel):
    id: str
    name: str = ""
    weight: float = Field(default=100, ge=0)
    combine: Literal["weighted", "weakest"] = "weighted"
    themes: list[Theme] = Field(min_length=1)


class Cap(BaseModel):
    type: Literal["cap"]
    field_id: str
    op: Literal["=", "<", "<=", ">", ">="]
    value: bool | float | str
    at_most: str


class Notch(BaseModel):
    type: Literal["notch"]
    field_id: str
    op: Literal["=", "<", "<=", ">", ">="]
    value: bool | float | str
    bands: Literal[1, 2, 3] = 1


class Definition2(BaseModel):
    pillars: list[Pillar] = Field(min_length=1)
    rules: list[Annotated[Cap | Notch, Field(discriminator="type")]] = []
    rating_scale: Literal["7_band", "5_band"] | CustomScale = "7_band"
    provisional_below: int = Field(default=50, ge=0, le=100)


def sorted_bands(scale: str | CustomScale) -> list[Band]:
    """The scale's bands, best first."""
    bands = (SCALES[scale] if isinstance(scale, str) else scale).bands
    return sorted(bands, key=lambda b: float("-inf") if b.min is None else b.min, reverse=True)


def metrics_of(definition: Definition2) -> list[Metric]:
    return [m for p in definition.pillars for t in p.themes for m in t.metrics]


def _floor(x: float | None) -> int | None:
    """Whole-number score; the rounding drops float noise (79.999999999) before the floor."""
    return None if x is None else math.floor(round(x, 9))


def _rank_points(metric: Metric, companies: dict[str, dict[str, Any]]) -> dict[str, float]:
    """Per company with a numeric value: 3 x (companies it beats) / (n - 1); 1.5 when fewer than two have one."""
    numbers = {ref: x for ref, v in companies.items() if (x := _number(v.get(metric.field_id))) is not None}
    ordered = sorted(numbers.values())
    n = len(ordered)
    if n < 2:
        return dict.fromkeys(numbers, RANK_MAX / 2)
    points = {}
    for ref, x in numbers.items():
        beaten = bisect_left(ordered, x) if metric.rule.better == "higher" else n - bisect_right(ordered, x)
        points[ref] = round(RANK_MAX * beaten / (n - 1), 1)
    return points


def _theme_score(theme: Theme, points: dict[str, float | None], tops: dict[str, float]) -> float | None:
    """0 to 100, or None when no metric counts or a missing `exclude` metric leaves the theme without a score."""
    counted = []
    for m in theme.metrics:
        p = points[m.field_id]
        if p is None and m.missing_policy == "exclude":
            return None
        if p is not None or m.missing_policy == "score_0":
            counted.append((m.weight, p or 0.0, tops[m.field_id]))
    if not counted:
        return None
    if theme.combine == "staircase":  # a missing metric stops the climb, whatever its policy
        level = 0
        for m in theme.metrics:
            p = points[m.field_id]
            if p is None or p < tops[m.field_id]:
                break
            level += 1
        return 100 * level / len(theme.metrics)
    if theme.combine == "weakest":
        ratios = [p / top for _, p, top in counted if top > 0]
        return 100 * min(ratios) if ratios else None
    den = sum(w * top for w, _, top in counted)
    return 100 * sum(w * p for w, p, _ in counted) / den if den > 0 else None


def _combined(scores: list[tuple[float, float | None]], how: str = "weighted") -> float | None:
    """Weighted mean of the (weight, score) pairs that have a score, or their minimum for `weakest`."""
    present = [(w, s) for w, s in scores if s is not None]
    if not present:
        return None
    if how == "weakest":
        return min(s for _, s in present)
    weight = sum(w for w, _ in present)
    return sum(w * s for w, s in present) / weight if weight > 0 else None


def _hit(rule: Cap | Notch, values: dict[str, Any]) -> bool:
    value = values.get(rule.field_id)
    if _missing(value):
        return False
    if isinstance(rule.value, bool | str):
        return _COMPARE[rule.op](value, rule.value) if isinstance(value, type(rule.value)) else False
    x = _number(value)
    return x is not None and _COMPARE[rule.op](x, rule.value)


def _apply_rules(rules: list[Cap | Notch], letters: list[str], letter: str, values: dict[str, Any]) -> tuple[str, list]:
    """Notches first, then caps, each in definition order; a rule is listed only when it changed the letter."""
    applied = []
    for number, rule in sorted(enumerate(rules, 1), key=lambda item: item[1].type != "notch"):
        if not _hit(rule, values):
            continue
        at = letters.index(letter)
        target = min(at + rule.bands, len(letters) - 1) if rule.type == "notch" else max(at, letters.index(rule.at_most))
        if target != at:
            applied.append({"rule": number, "type": rule.type, "from": letter, "to": letters[target]})
            letter = letters[target]
    return letter, applied


def _setup(metrics: list[Metric], companies: dict[str, dict[str, Any]]) -> tuple[dict[str, IndicatorSpec], dict[str, float], dict[str, dict[str, float]]]:
    """(rule per non-rank metric, top points per metric, rank points per rank metric and company)."""
    specs = {m.field_id: IndicatorSpec(id=m.field_id, weight=m.weight, missing_policy=m.missing_policy, rule=m.rule)
             for m in metrics if m.rule.type != "rank"}
    tops = {m.field_id: RANK_MAX if m.rule.type == "rank" else top_points(specs[m.field_id]) for m in metrics}
    ranks = {m.field_id: _rank_points(m, companies) for m in metrics if m.rule.type == "rank"}
    return specs, tops, ranks


def _points(metrics: list[Metric], setup: tuple, ref: str, values: dict[str, Any]) -> dict[str, float | None]:
    specs, _, ranks = setup
    return {m.field_id: ranks[m.field_id].get(ref) if m.field_id in ranks else rule_output(specs[m.field_id], values)
            for m in metrics}


def metric_scores(metrics: list[Metric], companies: dict[str, dict[str, Any]]) -> dict[str, tuple[float | None, dict[str, float | None]]]:
    """ref -> (the weighted score of `metrics` as one theme, 0 to 100 and not floored, None when no metric counts; the
    points of each metric, None when it has no value). A framework component's points (spec one-verdict-engine); every
    company in `companies` is ranked against the others."""
    setup = _setup(metrics, companies)
    theme = Theme(id="component", metrics=metrics)
    out = {}
    for ref, values in companies.items():
        points = _points(metrics, setup, ref, values)
        out[ref] = (_theme_score(theme, points, setup[1]), points)
    return out


def evaluate(definition: Definition2, companies: dict[str, dict[str, Any]]) -> dict[str, dict]:
    """ref -> {score, calc_letter, pillars, rules_applied, metrics, sourced}. `companies[ref]` maps field ids (metric
    and rule fields) to values; every company in it is ranked against the others."""
    bands = sorted_bands(definition.rating_scale)
    letters = [b.letter for b in bands]
    metrics = metrics_of(definition)
    setup = _setup(metrics, companies)
    tops = setup[1]
    out: dict[str, dict] = {}
    for ref, values in companies.items():
        points = _points(metrics, setup, ref, values)
        pillars = {}
        for p in definition.pillars:
            themes = {t.id: _theme_score(t, points, tops) for t in p.themes}
            pillars[p.id] = (_combined([(t.weight, themes[t.id]) for t in p.themes], p.combine), themes)
        composite = _combined([(p.weight, pillars[p.id][0]) for p in definition.pillars])
        score = _floor(composite)
        letter = None if score is None else next((b.letter for b in bands if b.min is None or score >= b.min), letters[-1])
        applied: list = []
        if letter is not None:
            letter, applied = _apply_rules(definition.rules, letters, letter, values)
        out[ref] = {
            "score": score, "calc_letter": letter, "rules_applied": applied,
            "pillars": {pid: {"score": _floor(s), "themes": {tid: _floor(v) for tid, v in themes.items()}}
                        for pid, (s, themes) in pillars.items()},
            "metrics": {fid: {"points": p, "max_points": tops[fid]} for fid, p in points.items()},
            "sourced": sum(p is not None for p in points.values())}
    return out
