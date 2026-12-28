"""The numbers of a sentence that ARP writes itself, each with the figure it was written from (spec agent-audit-trail).
The writer knows which figure a number is; its audit trail must not guess it again from the value."""
from __future__ import annotations

import re

_OPEN, _CLOSE = "\ue000", "\ue001"  # private characters, which no stored text uses
_MARK = re.compile(f"{_OPEN}([^{_CLOSE}]*){_CLOSE}")


def counted(number: object, figure: str) -> str:
    """The number, followed by the label its `working.Figure` has."""
    return f"{number}{_OPEN}{figure}{_CLOSE}"


def split(text: str) -> tuple[str, dict[int, str]]:
    """The text as the person reads it, and the figure of each number by the place in the text where the number ends."""
    figures: dict[int, str] = {}
    cut = 0
    for mark in _MARK.finditer(text):
        figures[mark.start() - cut] = mark[1]
        cut += len(mark[0])
    return _MARK.sub("", text), figures


def plain(text: str) -> str:
    return split(text)[0]
