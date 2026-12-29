"""The name a register file is stored under."""

from __future__ import annotations

import re

_UNSAFE = re.compile(r"[^a-zA-Z0-9._-]+")  # what the downloader turns into "-" in a file name


def file_title(title: str, number: str) -> str:
    """The title and the register's file number, which keeps files of one title apart (a broken one is deleted, a good one must
    stay). The number has no year, so the title's year stays the file's year; both fit the 80 characters the downloader keeps."""
    number = _UNSAFE.sub("-", number)[-30:]
    return f"{_UNSAFE.sub('-', title).strip('-')[:79 - len(number)]}-{number}"
