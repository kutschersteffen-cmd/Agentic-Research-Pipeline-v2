"""The numbers of a report without pages (an SEC or ESEF filing kept as text), read as `printed_numbers` reads a PDF: a line of the
text is a row, " | " parts its cells. The text has no places, so each word gets one: columns are counted from the right, because a
table's header leaves out the cells for "$" and ")" that its rows have."""

from __future__ import annotations

import functools
import re

from arp.extraction.page_layout import Word
from arp.extraction.printed_numbers import _LOWERED, _WORDS, PrintedNumber, _comma_vote, _numbers_in, _Read, _read

_ONLY_SIGNS = re.compile(r"[\s$€£%()\-–—]*")
_ROW, _CELL, _LETTER = 12.0, 100_000.0, 4.0  # height of a row, width of a column and of a letter
_LABEL = 16  # words: a longer line above a row of bare numbers is running text, not their label


@functools.lru_cache(maxsize=12)  # as for the PDFs: every field of a schema asks for the same reports
def read_text_numbers(text: str) -> tuple[PrintedNumber, ...]:
    """All numbers of the text, in its order, each with its place in it (`at`). Blocking: about 4 s for the longest 10-K."""
    lines: list[list[tuple[Word, int]]] = []
    start = 0
    for index, line in enumerate(text.split("\n")):
        if row := _row(line, start, index * _ROW):
            lines.append([*_label_above(lines, line), *row])
        start += len(line) + 1
    comma = sum(_comma_vote(w.text) for row in lines for w, _ in row) > 0
    return tuple(_numbers_in([_with_places(row, comma) for row in lines], 1))


def _row(line: str, start: int, top: float) -> list[tuple[Word, int]]:
    """The words of a line with where each starts in the text."""
    cells = [c for c in re.finditer(r"[^|]+", line) if not _ONLY_SIGNS.fullmatch(c[0])] if " |" in line else [re.match(r".*", line)]
    row = []
    for k, cell in enumerate(cells):
        label = k == 0 and (len(cells) == 1 or _WORDS.search(cell[0]) is not None)  # its words stand side by side; those of a value cell all cover the column
        for m in re.finditer(r"\S+", cell[0]):
            x0 = (k - len(cells)) * _CELL - (_CELL if label else 0) + _LETTER * m.start()
            x1 = x0 + _LETTER * len(m[0]) if label else (k - len(cells) + 0.5) * _CELL
            row.append((Word(x0, top, x1, top + _ROW - 2, m[0].translate(_LOWERED)), start + cell.start() + m.start()))
    return row


def _label_above(lines: list[list[tuple[Word, int]]], line: str) -> list[tuple[Word, int]]:
    """The words of the line above for a row of bare numbers: some filings print the label on its own line."""
    if not lines or _WORDS.search(line) or len(lines[-1]) > _LABEL:
        return []
    above = lines[-1]
    if not any(_WORDS.search(w.text) for w, _ in above) or any(re.search(r"\d{2}", w.text) for w, _ in above):
        return []
    return [(Word(w.x0 - 100 * _CELL, w.y0 + _ROW, w.x1 - 100 * _CELL, w.y1 + _ROW, w.text), at) for w, at in above]


def _with_places(row: list[tuple[Word, int]], comma: bool) -> list[_Read]:
    read = _read([w for w, _ in row], comma)
    return [_Read(r.x0, r.y0, r.x1, r.y1, r.text, r.value, at) for r, (_, at) in zip(read, row, strict=True)]
