"""What an indicator rule gives a company (spec Screen 5, D6): its points, and the most it can give. Pure: no I/O."""

from __future__ import annotations

from typing import Any

from arp.domains.transition.scorecard import ast
from arp.domains.transition.scorecard.definition import IndicatorSpec

_YES = {"YES", "Y", "TRUE", "1"}
_NO = {"NO", "N", "FALSE", "0"}
_BAND_OPS = {">=": lambda x, v: x >= v, ">": lambda x, v: x > v, "=": lambda x, v: x == v,
             "<=": lambda x, v: x <= v, "<": lambda x, v: x < v}


def _yes_no(value: Any) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    text = str(value).strip().upper()
    return 1.0 if text in _YES else 0.0 if text in _NO else None


def top_points(spec: IndicatorSpec) -> float:
    """The most the rule can give: the weighted maximum of `pct_of_max` counts it."""
    rule = spec.rule
    if rule.type == "conditional":
        return ast.max_output(rule.ast)
    if rule.type == "enum":
        return max(rule.map.values())
    if rule.type == "scale":
        return max(b.score for b in rule.bands)
    return 1.0


def rule_output(spec: IndicatorSpec, values: dict[str, Any]) -> float | None:
    """The rule's output, or None when the indicator is missing (D6)."""
    rule = spec.rule
    if rule.type == "conditional":  # reads its own refs; never "missing" as a whole
        out = ast.evaluate(rule.ast, values)
        number = 1.0 if out is True else 0.0 if out in (False, None) else ast.number(out)
        return number if number is not None else 0.0
    value = values.get(spec.id)
    if ast.missing(value):
        return None
    if rule.type == "yes_no":
        return _yes_no(value)
    if rule.type == "enum":
        return rule.map.get(str(value), 0.0)
    x = ast.number(value)
    if x is None:
        return None
    return next((b.score for b in rule.bands if _BAND_OPS[b.op](x, b.value)), 0.0)
