"""The formulas of typed rules and computed fields (spec sector-schemas, slice 1): one pure function each.

A function returns None where there is no result: a division by zero, a year difference below 1, a reduction outside 0 to
100, a base or path of 0 or less, a row year after the target year."""

from __future__ import annotations

from collections.abc import Callable, Sequence


def _years(base_year: float, target_year: float) -> float | None:
    gap = target_year - base_year
    return gap if gap >= 1 else None


def total(values: Sequence[float]) -> float:
    return sum(values)


def ratio_pct(a: float, b: float) -> float | None:
    return a / b * 100 if b else None


def difference(a: float, b: float) -> float:
    return a - b


def quotient(a: float, b: float, factor: float = 1.0) -> float | None:
    return a / b * factor if b else None


def roll_forward(previous: float, added: float, removed: float) -> float:
    """This field's own value one year earlier, plus what was added, minus what was removed."""
    return previous + added - removed


def annual_reduction_pct(reduction_pct: float, base_year: float, target_year: float) -> float | None:
    gap = _years(base_year, target_year)
    if gap is None or not 0 <= reduction_pct <= 100:
        return None
    return (1 - (1 - reduction_pct / 100) ** (1 / gap)) * 100


def actual_reduction_pct(base: float, current: float, base_year: float, row_year: float) -> float | None:
    gap = _years(base_year, row_year)
    if gap is None or base <= 0 or current < 0:
        return None
    return (1 - (current / base) ** (1 / gap)) * 100


def path_gap_pct(
    base: float, reduction_pct: float, base_year: float, target_year: float, current: float, row_year: float
) -> float | None:
    span = _years(base_year, target_year)
    if span is None or not 0 <= reduction_pct <= 100 or base <= 0 or row_year > target_year:
        return None
    path = base * (1 - reduction_pct / 100 * (row_year - base_year) / span)
    return (current / path - 1) * 100 if path > 0 else None


def apply(formula: str, values: Sequence[float], *, factor: float | None = None, row_year: int | None = None) -> float | None:
    """`formula` on `values` in the order the spec names them; `row_year` for the two formulas that read a year of the row.
    `roll_forward` is not here: it needs the field's own earlier row, so the rule evaluator calls it."""
    if formula == "sum":
        return total(values)
    if formula == "quotient":
        return quotient(values[0], values[1], 1.0 if factor is None else factor)
    if formula == "actual_reduction_pct":
        return None if row_year is None else actual_reduction_pct(values[0], values[1], values[2], row_year)
    if formula == "path_gap_pct":
        if row_year is None:
            return None
        base, reduction, base_year, target_year, current = values
        return path_gap_pct(base, reduction, base_year, target_year, current, row_year)
    fn: Callable[..., float | None] = {
        "ratio_pct": ratio_pct, "difference": difference, "annual_reduction_pct": annual_reduction_pct,
    }[formula]
    return fn(*values)


def unit_group(formula: str, ins: list, row=None, previous=None) -> list:
    """The rows that must share one canonical unit for the formula; empty when it checks none. A computed row passes none of
    `row` and `previous`; a typed rule passes the checked row, and for `roll_forward` the previous year's too."""
    if formula == "ratio_pct":
        return ins
    if formula in ("sum", "difference"):
        return [*ins, *([row] if row is not None else [])]
    if formula == "roll_forward":
        return [*ins, *(x for x in (row, previous) if x is not None)]
    if formula == "actual_reduction_pct":
        return ins[:2]
    if formula == "path_gap_pct":
        return [ins[0], ins[4]]
    return []
