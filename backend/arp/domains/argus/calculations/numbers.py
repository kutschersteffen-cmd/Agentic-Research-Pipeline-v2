"""Numbers in a person's words: read in English or German notation, as an own value of a case and a number of a formula must be."""

from __future__ import annotations

import re

_NUMBER = re.compile(r"(?:(?<!\w)([-\u2212]))?(\d[\d.,]*\d|\d)")  # a sign only where no word or digit stands before it: `2024-2025` is no -2025


def in_text(number: float, text: str) -> bool:
    """Whether the text holds the number, in English or German notation: `12,000` and `12.000` are twelve thousand, `0,4` and `0.4` are 0.4;
    a minus sign (`-` or `\u2212`) before the digits makes it negative."""
    return any(abs(number - n) <= 1e-9 * max(1.0, abs(number)) for n in numbers_in(text))


def numbers_in(text: str) -> list[float]:
    """Every reading of every number in the text."""
    return [(-1.0 if sign else 1.0) * n for sign, token in _NUMBER.findall(text) for n in _digits(token)]


def _digits(token: str) -> list[float]:
    separators = [c for c in token if c in ".,"]
    if not separators:
        return [float(token)]
    groups, kinds = re.split(r"[.,]", token), set(separators)
    out = []
    if len(kinds) == 2 or len(separators) == 1:  # the last separator is the decimal sign
        out.append(float("".join(groups[:-1]) + "." + groups[-1]))
    if len(kinds) == 1 and all(len(g) == 3 for g in groups[1:]):  # `12,000` and `1.234.567` are thousands
        out.append(float("".join(groups)))
    return out
