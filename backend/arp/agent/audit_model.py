"""What an audit trail holds (spec agent-audit-trail): it is stored, sent to the app and written to files in this form."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel


class Entry(BaseModel):
    label: str
    value: str


class AuditFigure(BaseModel):
    """A figure of a step with how it is calculated again: over the rows where column `where_column` holds `where_value`, the
    sum (or `median`, or without a `numerator` the count) of a column, divided by `denominator`, times `factor`."""

    label: str
    shown: float | None
    again: float | None = None
    agrees: bool | None = None  # None: rows were cut, so it was not calculated again
    numerator: int | None = None
    denominator: int | None = None
    divisor: float | None = None  # a fixed one, such as the market value of the whole portfolio
    factor: float = 1
    where_column: int | None = None
    where_value: str | None = None
    median: bool = False
    expression: str | None = None  # "{0} / {1} * 100": the numerator of the rows with these places, from 0
    how: str = ""  # the same in words, for doing it by hand


class AuditFormula(BaseModel):
    """A column calculated row by row: `share` a/b*100, `ratio` a/b, `product` a*b, `growth` (a/b-1)*100."""

    result: int
    kind: Literal["share", "ratio", "product", "growth"]
    a: int
    b: int
    agrees: bool = True


class AuditTable(BaseModel):
    title: str
    columns: list[str]
    rows: list[list[Any]]
    total_rows: int
    figures: list[AuditFigure] = []
    formulas: list[AuditFormula] = []


class ReadAgain(BaseModel):
    """The call of a read as it ran, for running it again on today's data (`audit_repeat`)."""

    capability: str
    args: dict[str, Any]


class AuditStep(BaseModel):
    title: str
    text: str
    by: Literal["person", "rule", "model", "database", "sandbox"] = "rule"  # who decided or worked here
    at: str | None = None  # when it started, UTC
    call: ReadAgain | None = None
    status: Literal["done", "failed"] = "done"
    inputs: list[Entry] = []
    code: str | None = None
    tables: list[AuditTable] = []
    notes: list[str] = []
    seconds: float | None = None


class AuditNumber(BaseModel):
    """A number of the answer's text and where it stands in the data."""

    number: str
    sentence: str
    found: str | None


class AuditTrail(BaseModel):
    turn_id: str
    question: str
    language: Literal["en", "de"]
    asked_by: str
    asked_at: str
    complete: bool = True  # False: a turn from before the trail was stored, built from what the turn itself holds
    steps: list[AuditStep]
    answer: str | None = None
    numbers: list[AuditNumber] = []
    versions: list[Entry] = []  # of ARP, the model and its instructions
    number: int | None = None  # of all stored trails, without a gap; None: not stored
    previous: str | None = None  # the checksum of the trail with the number before
    checksum: str = ""  # SHA-256 of everything else
