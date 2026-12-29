"""The name a register file is stored under."""

from __future__ import annotations

import re

_YEAR = re.compile(r"(?<!\d)20\d\d(?!\d)")
_UNSAFE = re.compile(r"[^a-zA-Z0-9._-]+")  # what the downloader turns into "-" in a file name


def file_title(title: str, number: str, year: int | None = None) -> str:
    """The title and the register's file number, which keeps files of one title apart (a broken one is deleted, a good one must
    stay). The number has no year, so the title's year stays the file's year. With the `year` of the period end, the title's own
    years go ("2025-2026" would read as no year) and that year stands in their place. Both fit the 80 characters the downloader keeps."""
    number = _UNSAFE.sub("-", number)[-30:]
    if year:
        title = f"{_YEAR.sub('', title)} {year}"
    return f"{_UNSAFE.sub('-', title).strip('-')[:79 - len(number)]}-{number}"
