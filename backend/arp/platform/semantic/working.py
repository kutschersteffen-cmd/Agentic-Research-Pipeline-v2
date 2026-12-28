"""How a read came to its figures, for the audit trail of an answer (spec agent-audit-trail).

A primitive calls `note()` with the stored values it calculated from and the figures it returned. Nothing is kept unless
the caller opened `recorded()`, so the API routes and the screens pay nothing for it. Every figure says from which columns
it comes, so that the trail can calculate it again (`arp.agent.audit_trail.work_out`), and the Excel file as a formula."""
from __future__ import annotations

import math
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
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
    expression: str | None = None  # instead of a sum: "{0} / {1} * 100" over the `numerator` in the rows with these places, from 0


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


def tolerance(shown: float) -> float:
    """How far the exact value may be from the shown one: its rounding, to at least two decimals."""
    decimals = min(max(len(f"{shown:.10f}".rstrip("0").split(".")[1]), 2), 6)
    return 0.5 * 10**-decimals + 1e-9


def agrees(shown: float | None, again: float | None) -> bool:
    if shown is None or again is None:
        return shown is again
    return math.isclose(shown, again, rel_tol=1e-9, abs_tol=tolerance(shown))
