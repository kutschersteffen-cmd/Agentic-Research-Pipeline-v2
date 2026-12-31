"""The numbers of a report without pages (an SEC or ESEF filing kept as text), read as `printed_numbers` reads a PDF: a line of the
text is a row, " | " parts its cells. The text has no places, so each word gets one: columns are counted from the right, because a
table's header leaves out the cells for "$" and ")" that its rows have."""

from __future__ import annotations

import functools
import re

from arp.extraction.page_layout import Word
from arp.extraction.printed_numbers import PrintedNumber, numbers_of_text_rows, read_year

_SPACER = re.compile(r"[\s$€£%()]*")  # no dash: that is a value nobody reported
_LETTERS = re.compile(r"[^\W\d_]{2,}")
_ROW, _CELL, _LETTER = 12.0, 100_000.0, 4.0  # height of a row, width of a column and of a letter
_LABEL = 16  # words: a longer line above a row of bare numbers is running text, not their label

Row = list[tuple[Word, int]]  # words, each with where it starts in the text
Cell = tuple[int, str]  # where it starts, its text


@functools.lru_cache(maxsize=12)  # as for the PDFs: every field of a schema asks for the same reports
def read_text_numbers(text: str) -> tuple[PrintedNumber, ...]:
    """All numbers of the text, in its order, each with its place in it (`at`). Blocking: about 4 s for the longest 10-K."""
    rows: list[Row] = []
    header: list[Cell] = []  # of the table: the last line with two years
    start = 0
    for index, line in enumerate(text.split("\n")):
        cells = _cells(line, start)
        if sum(read_year(cell.strip()) is not None for _, cell in cells) >= 2:
            header = cells
        if row := _row(_columns(cells, header), index * _ROW):
            rows.append([*_label_above(rows, line), *row])
        start += len(line) + 1
    return tuple(numbers_of_text_rows(rows))


def _cells(line: str, start: int) -> list[Cell]:
    if " |" not in line:
        return [(start, line)]
    cells = []
    for cell in line.split("|"):
        cells.append((start, cell))
        start += len(cell) + 1
    return cells


def _columns(cells: list[Cell], header: list[Cell]) -> list[Cell]:
    """The cells that are columns. An empty one is a column where a row with as many cells as the header has one below a heading."""
    alike = len(cells) == len(header)
    return [c for i, c in enumerate(cells) if not _SPACER.fullmatch(c[1]) or (alike and not _SPACER.fullmatch(header[i][1]))]


def _row(cells: list[Cell], top: float) -> Row:
    row = []
    for k, (start, cell) in enumerate(cells):
        label = k == 0 and (len(cells) == 1 or _LETTERS.search(cell) is not None)  # its words stand side by side; those of a value cover the column
        for m in re.finditer(r"\S+", cell):
            x0 = (k - len(cells)) * _CELL - (_CELL if label else 0) + _LETTER * m.start()
            x1 = x0 + _LETTER * len(m[0]) if label else (k - len(cells) + 0.5) * _CELL
            row.append((Word(x0, top, x1, top + _ROW - 2, m[0]), start + m.start()))
    return row


def _label_above(rows: list[Row], line: str) -> Row:
    """The words of the line above for a row of bare numbers: some filings print the label on its own line."""
    if not rows or _LETTERS.search(line) or len(rows[-1]) > _LABEL:
        return []
    above = rows[-1]
    if not any(_LETTERS.search(w.text) for w, _ in above) or any(re.search(r"\d{2}", w.text) for w, _ in above):
        return []
    return [(Word(w.x0 - 100 * _CELL, w.y0 + _ROW, w.x1 - 100 * _CELL, w.y1 + _ROW, w.text), at) for w, at in above]
