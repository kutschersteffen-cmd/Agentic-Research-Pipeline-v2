"""The passages of an annual report that speak about a question: every line with one of the words, the ones with numbers first."""

from __future__ import annotations

import re

MOST_CHARS = 14_000
_SHORT = 200  # a line this short is a table title or a bullet: it says little without the lines around it


def passages(text: str, words: list[str], most_chars: int = MOST_CHARS) -> str:
    """The best passages in the order of the report, word for word; empty when no word stands in it."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    looked_for = [re.compile(rf"\b{re.escape(word)}", re.IGNORECASE) for word in words if word.strip()]
    ranked = []
    for place, line in enumerate(lines):
        if hits := sum(1 for word in looked_for if word.search(line)):
            ranked.append((-bool(re.search(r"\d", line)), -hits, place))
    kept: set[int] = set()
    room = most_chars
    for *_, place in sorted(ranked):
        around = range(max(0, place - 1), min(len(lines), place + 6)) if len(lines[place]) < _SHORT else [place]
        new = [p for p in around if p not in kept]
        if (needed := sum(len(lines[p]) + 1 for p in new)) <= room:
            kept.update(new)
            room -= needed
    return "\n".join(lines[p] for p in sorted(kept))
