"""CSV cells that stay text in a spreadsheet (OWASP CSV injection): the one helper every CSV writer of free text uses."""

from __future__ import annotations

from collections.abc import Iterable

_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def csv_text(value: object) -> str:
    """A free-text CSV cell: a leading `=`, `+`, `-`, `@`, tab or CR gets a `'` so Excel and Sheets do not run it as a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in _FORMULA_STARTS else text


def csv_row(values: Iterable[object]) -> list[object]:
    """A row for `csv.writer`: every string cell through `csv_text`; numbers, booleans and None stay as they are."""
    return [csv_text(v) if isinstance(v, str) else v for v in values]
