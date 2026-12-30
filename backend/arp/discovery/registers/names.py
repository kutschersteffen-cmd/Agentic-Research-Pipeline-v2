"""The name a register file is stored under."""

from __future__ import annotations

import re
from pathlib import Path

from arp.db.doc_identity import reporting_year

_YEAR = re.compile(r"(?<!\d)20\d\d(?!\d)")
_UNSAFE = re.compile(r"[^a-zA-Z0-9._-]+")  # what the downloader turns into "-" in a file name
_MAX = 79  # the downloader keeps 80 characters of a name before the extension


def file_title(title: str, number: str, year: int | None = None) -> str:
    """The title and the register's file number, which keeps files of one title apart (a broken one is deleted, a good one must
    stay). The number has no year, so the title's year stays the file's year. With a `year`, the title's own years go ("2025-2026"
    would read as no year) and that year follows the title; the title is cut first, so the year and the number always fit."""
    number = _UNSAFE.sub("-", number)[-30:]
    if year is None:
        return f"{_UNSAFE.sub('-', title).strip('-')[:_MAX - len(number)]}-{number}"
    stem = _UNSAFE.sub("-", _YEAR.sub("", title)).strip("-")
    return f"{stem[:_MAX - len(number) - 5]}-{year}-{number}"


def with_year(path: Path, title: str, number: str, year: int) -> Path:
    """The file renamed so that its name reads `year`, which is how the later steps read a file's year; it stays as it is when
    its name reads that year already."""
    if reporting_year(path.stem, "") == year:
        return path
    renamed = path.with_name(file_title(title, number, year) + path.suffix)
    path.replace(renamed)
    return renamed
