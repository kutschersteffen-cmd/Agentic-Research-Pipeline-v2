"""Where a number starts and ends in a report's text, so that 59 is not read out of 592."""

from __future__ import annotations

import re
from functools import lru_cache

SPACES = " \u00a0\u202f\u2009"


def _whole_number(spaces: str) -> re.Pattern:
    grouped = rf"(?<![^\W\d_])[1-9]\d{{0,2}}(?:[{spaces}]\d{{3}})+(?!\d)(?:[.,]\d+)?"  # not the 2 of "CO2 500"
    return re.compile(rf"(?:{grouped}|\d+(?:[.,']\d+)*)")


_WHOLE, _WHOLE_ANY_SPACE = _whole_number(SPACES.replace(" ", "")), _whole_number(SPACES)
_PLAIN_GROUPED = re.compile(r"(?<![\d.,'])[1-9]\d{0,2}(?: \d{3})+(?!\d)")
_MARKED_GROUPED = re.compile(r"(?<![\d.,'])[1-9]\d{0,2}([.,'])\d{3}(?:\1\d{3})*(?!\d)")
_DECIMAL = re.compile(r"(?<![\d.,'])\d+([.,])(?:\d\d?|\d{4,})(?![.,']?\d)")
_NUMBER_CHARS = frozenset("0123456789.,'" + SPACES)


@lru_cache(maxsize=16)  # asked once per field, and a report is a few MB
def spaced_thousands(document: str) -> bool:
    """Whether this document sets thousands apart by a plain space ("3 700 000") more often than by comma, point or
    apostrophe. In one that does not, digits beside each other are a number and a footnote mark, or two numbers."""
    marked = [m.group(1) for m in _MARKED_GROUPED.finditer(document)]
    # A mark that mostly sets decimals ("13,5", "0,0405") does not set thousands: "3,114" is a decimal there.
    decimal = [m.group(1) for m in _DECIMAL.finditer(document)]
    return len(_PLAIN_GROUPED.findall(document)) > sum(marked.count(c) for c in ".,'" if marked.count(c) >= decimal.count(c))


def whole_numbers(plain_space: bool) -> re.Pattern:
    """Matches each number whole. Thousands count as one number over a no-break or thin space, and over a plain space
    with `plain_space` (see `spaced_thousands`)."""
    return _WHOLE_ANY_SPACE if plain_space else _WHOLE


def widen_to_whole_numbers(document: str, start: int, end: int) -> tuple[int, int]:
    """The span, longer where it cuts a number: "will reach 59" becomes "will reach 592" if the document says so."""
    lo, hi = start, end
    while lo > 0 and start - lo < 40 and document[lo - 1] in _NUMBER_CHARS:
        lo -= 1
    while hi < len(document) and hi - end < 40 and document[hi] in _NUMBER_CHARS:
        hi += 1
    if (lo, hi) == (start, end):
        return start, end
    for m in whole_numbers(spaced_thousands(document)).finditer(document, lo, hi):
        if m.start() < end and start < m.end():
            start, end = min(start, m.start()), max(end, m.end())
    return start, end
