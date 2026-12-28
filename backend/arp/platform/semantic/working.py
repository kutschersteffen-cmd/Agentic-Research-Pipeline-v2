"""How a read came to its figures, for the audit trail of an answer (spec agent-audit-trail).

A primitive calls `note()` with the stored values it calculated from and the figures it returned. Nothing is kept unless
the caller opened `recorded()`, so the API routes and the screens pay nothing for it. Every figure says from which columns
it comes, so that it can be calculated again: here in Python (`recalculate`), and in the Excel file as a formula."""
from __future__ import annotations

import math
import statistics
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from typing import Any

MAX_ROWS = 5000  # of one table; a table that is cut says so, and its figures are not calculated again
_open: ContextVar[list[Working] | None] = ContextVar("arp_working", default=None)


@dataclass(frozen=True)
class Figure:
    """One figure: the sum of `numerator` over the rows whose `where` column holds a value, divided by `denominator` (a
    column, or a number) and multiplied by `factor`. Without a numerator it counts the rows; `median` takes their median."""

    label: str
    shown: float | None
    numerator: str | None = None
    denominator: str | float | None = None
    factor: float = 1
    where: tuple[str, Any] | None = None
    median: bool = False


@dataclass(frozen=True)
class RowFormula:
    """`result` = `a` / `b` * 100 (`share`), `a` / `b` (`ratio`), `a` * `b` (`product`) or (`a` / `b` - 1) * 100 (`growth`), row by row."""

    result: str
    kind: str
    a: str
    b: str


@dataclass
class Working:
    method: str  # a key of `arp.agent.audit_words.METHODS`
    columns: list[str]
    rows: list[list[Any]]
    figures: list[Figure] = field(default_factory=list)
    formulas: list[RowFormula] = field(default_factory=list)
    facts: dict[str, Any] = field(default_factory=dict)  # what the method's sentence names: a metric, a unit, a total
    total_rows: int = 0

    def __post_init__(self) -> None:
        self.total_rows = len(self.rows)
        self.rows = self.rows[:MAX_ROWS]


def recording() -> bool:
    return _open.get() is not None


def note(working: Working) -> None:
    kept = _open.get()
    if kept is not None:
        kept.append(working)


@contextmanager
def recorded() -> Iterator[list[Working]]:
    """Everything noted inside, also from the threads a request starts with this context."""
    kept: list[Working] = []
    token = _open.set(kept)
    try:
        yield kept
    finally:
        _open.reset(token)


def _apply(kind: str, a: Any, b: Any) -> float | None:
    if a is None or b is None or (kind != "product" and not b):
        return None
    return {"share": lambda: a / b * 100, "ratio": lambda: a / b, "product": lambda: a * b, "growth": lambda: (a / b - 1) * 100}[kind]()


def recalculate(working: Working, figure: Figure) -> float | None:
    """The figure from the kept rows alone; None when rows were cut or it has no value."""
    if working.total_rows > len(working.rows):
        return None
    at = working.columns.index
    rows = [r for r in working.rows if figure.where is None or r[at(figure.where[0])] == figure.where[1]]
    if figure.numerator is None:
        return float(len(rows))
    values = [r[at(figure.numerator)] for r in rows if r[at(figure.numerator)] is not None]
    if not values:
        return None
    if figure.median:
        return statistics.median(values)
    below = figure.denominator
    if isinstance(below, str):
        below = sum(r[at(below)] or 0 for r in rows)
    if below == 0:
        return None
    return sum(values) / (1 if below is None else below) * figure.factor


def tolerance(shown: float) -> float:
    """How far the exact value may be from the shown one: its rounding, to at least two decimals."""
    decimals = min(max(len(f"{shown:.10f}".rstrip("0").split(".")[1]), 2), 6)
    return 0.5 * 10**-decimals + 1e-9


def agrees(shown: float | None, again: float | None) -> bool:
    if shown is None or again is None:
        return shown is again
    return math.isclose(shown, again, rel_tol=1e-9, abs_tol=tolerance(shown))


def as_document(working: Working) -> dict[str, Any]:
    """The working as JSON, every figure with its value calculated again."""
    body = asdict(working)
    for told, figure in zip(body["figures"], working.figures, strict=True):
        again = recalculate(working, figure)
        told |= {"again": again, "agrees": agrees(figure.shown, again) if working.total_rows == len(working.rows) else None}
    for told, formula in zip(body["formulas"], working.formulas, strict=True):
        at = [working.columns.index(c) for c in (formula.result, formula.a, formula.b)]
        told["agrees"] = all(agrees(r[at[0]], _apply(formula.kind, r[at[1]], r[at[2]])) for r in working.rows)
    return body
