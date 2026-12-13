"""CSV cells that stay text in a spreadsheet (OWASP CSV injection): the one helper every CSV writer of free text uses."""

from __future__ import annotations

from collections.abc import Iterable

_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def _is_plain_number(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return text[0] not in "\t\r"  # float() strips white space: "\t1" is no plain number


def csv_text(value: object) -> str:
    """A free-text CSV cell: a leading `=`, `+`, `-`, `@`, tab or CR gets a `'` so Excel and Sheets do not run it as a formula.
    A text that is only a number (`-12.5`, a corrected value the review form sent as text) stays: it cannot hold a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in _FORMULA_STARTS and not _is_plain_number(text) else text


def csv_row(values: Iterable[object]) -> list[object]:
    """A row for `csv.writer`: every string cell through `csv_text`; numbers, booleans and None stay as they are."""
    return [csv_text(v) if isinstance(v, str) else v for v in values]
