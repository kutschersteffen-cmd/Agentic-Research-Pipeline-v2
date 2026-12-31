"""Every number a PDF prints, with the words that say what it is: the label left of it, the lines above and below, the heading and the
year of its column. Read from the places of the words on the page, without a model and without knowing any field."""

from __future__ import annotations

import functools
import re
import threading
from bisect import bisect_left
from dataclasses import dataclass
from pathlib import Path

from arp.extraction.page_layout import Word, rows_of_words

_CURRENCY_CODE = r"(?:(?:US|A|C|HK|NZ|S)(?=\$)|[A-Z]{3}|Rs\.?)?[$€£¥₹`]?"
_NUMBER = re.compile(
    rf"[(\[~<>≈+\-–−]*{_CURRENCY_CODE}[-–−]?"
    r"(\d{1,3}(?:[,\u202f\u00a0 ’']\d{3})+(?:\.\d+)?|\d{1,2}(?:,\d{2})+,\d{3}(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(%|bn|b|m|million|billion|k|Mt|kt|GWh|TJ|PJ|ML)?[)\],;:.*]*\d?")  # the last digit: a footnote mark
_MARKS = "*†‡◊^#@¹²³⁴⁵⁶⁷⁸⁹▲△✓√§"
_YEAR = re.compile(r"\(?(?:FY|CY)?[’']?(20[1-4]\d)(?:[/–-](\d\d)(?!\d))?(?:\D|\d?$)|\(?(?:FY|CY)[’']?(\d\d)(?:[/–-](\d\d))?(?:\D|$)", re.IGNORECASE)
_LOWERED = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")  # CO₂ is CO2 in a schema's keywords
_WIDE_SPACE = re.compile(r"[\u2000-\u200b\u205f\u3000]+")
_WORDS = re.compile(r"[^\W\d_]{2,}")
_ANY_VALUE = re.compile(r"(?<![\w,.])[(<~]?[$€£]?(?:\d{3,}|\d+[.,%])[\d.,]*%?\)?(?= |$)")  # not the 1 of "Scope 1"

ROWS_UP = 45  # how far above a number its column heading is looked for
PROSE = 16  # words: a longer line is no heading
_READING = threading.Lock()
MIN_ROWS = 14  # a page with fewer rows is not split into two columns of text


@dataclass(frozen=True)
class PrintedNumber:
    value: float
    text: str
    page: int  # from 1
    near: str  # the text that ends at the number, without a gap
    left: str  # the whole row up to the number, other values as "#"
    above: str
    below: str
    right: str
    column: str
    headings: tuple[str, ...]  # nearest first
    year: int | None  # of its column; of a year such as 2025/26 the later one
    place: int  # how many numbers of the row stand before it

    @property
    def percent(self) -> bool:
        return "%" in self.text or self.right.lower().startswith(("%", "percent", "per cent"))

    @property
    def around(self) -> str:
        return " ".join((self.near, self.left, self.above, self.below, self.right, self.column, *self.headings[:2]))


def read_number(text: str) -> float | None:
    m = _NUMBER.fullmatch(text.strip(_MARKS))
    return float(re.sub(r"[^\d.]", "", m[1])) if m else None


def read_year(text: str) -> int | None:
    m = _YEAR.match(text)
    if not m:
        return None
    first, last = m[1] or f"20{m[3]}", m[2] or m[4]
    return int(f"20{last}") if last and int(last) == (int(first) + 1) % 100 else int(first)


def read_printed_numbers(path: str) -> tuple[PrintedNumber, ...]:
    """All numbers of the PDF, page by page. Blocking; kept for the last documents, since every field of a schema asks for them.
    One at a time: the fields of a call ask at once, and each would read the same report; and PyMuPDF is not made for several threads."""
    with _READING:
        return _printed_numbers(path, Path(path).stat().st_mtime_ns)


@functools.lru_cache(maxsize=12)  # the reports of a few companies side by side; a long one takes some 30 MB
def _printed_numbers(path: str, _changed: int) -> tuple[PrintedNumber, ...]:
    import pymupdf

    found: list[PrintedNumber] = []
    with pymupdf.open(path) as pdf:
        for index, page in enumerate(pdf, start=1):
            rows = rows_of_words(_words(page))
            gutter = _gutter(rows)
            halves = [rows] if gutter is None else [
                [part for row in rows if (part := [w for w in row if (w.x0 < gutter) is left])] for left in (True, False)]
            for half in halves:
                found += _numbers_in(half, index)
    return tuple(found)


def _words(page) -> list[Word]:
    import pymupdf

    turned = page.rotation_matrix
    words = []
    for w in page.get_text("words"):
        box, parts = pymupdf.Rect(w[:4]) * turned, [p for p in _WIDE_SPACE.split(w[4].translate(_LOWERED)) if p]
        width = (box.x1 - box.x0) / max(1, sum(map(len, parts)) + len(parts) - 1)
        at = box.x0
        for part in parts:
            words.append(Word(at, box.y0, at + width * len(part), box.y1, part))
            at += width * (len(part) + 1)
    return words


def _gutter(rows: list[list[Word]]) -> float | None:
    """Where a page of running text is split into two columns: many lines start there and next to none runs across."""
    if len(rows) < MIN_ROWS:
        return None
    left, right = min(r[0].x0 for r in rows), max(r[-1].x1 for r in rows)
    starts: dict[int, int] = {}
    for row in rows:
        for a, b in zip([None, *row], row, strict=False):
            if left + 0.28 * (right - left) < b.x0 < left + 0.75 * (right - left) and (a is None or b.x0 - a.x1 > 9) and _WORDS.match(b.text):
                starts[round(b.x0 / 3)] = starts.get(round(b.x0 / 3), 0) + 1
    for key in sorted(starts, key=lambda k: -starts[k] - starts.get(k + 1, 0))[:3]:
        x = key * 3 - 4
        count = sum(starts.get(key + d, 0) for d in (-1, 0, 1))
        beyond = sum(r[-1].x1 > x for r in rows)
        across = sum(any(w.x0 < x - 1 and w.x1 > x + 1 for w in r) or any(a.x1 <= x + 1 and b.x0 >= x and b.x0 - a.x1 < 6 for a, b in zip(r, r[1:], strict=False)) for r in rows)
        beside = sum(r[0].x0 < x and _WORDS.match(r[0].text) is not None for r in rows)
        if count >= max(8, 0.35 * beyond) and across <= 0.12 * len(rows) and beside >= 8:
            return x
    return None


def _text(words: list[Word]) -> str:
    return " ".join(w.text for w in words)


def _numbers_in(rows: list[list[Word]], page: int) -> list[PrintedNumber]:
    texts = [_text(row) for row in rows]
    lettered = [len(_WORDS.findall(t)) for t in texts]
    values = [[None if read_year(w.text) and "," not in w.text and "." not in w.text else read_number(w.text) for w in row] for row in rows]
    without = [i for i, row in enumerate(values) if lettered[i] and not any(v is not None for v in row) and len(texts[i]) < 110]
    found = []
    for i, row in enumerate(rows):
        place = 0
        for j, w in enumerate(row):
            if (value := values[i][j]) is None:
                continue
            column, year = _column(rows, lettered, i, w)
            at = bisect_left(without, i)

            def line(k: int, i=i, row=row) -> str:
                return texts[k] if 0 <= k < len(rows) and abs(rows[k][0].y0 - row[0].y0) < 46 else ""

            left = _ANY_VALUE.sub("#", _text(row[max(0, j - 29):j]))[-200:]
            found.append(PrintedNumber(
                value=value, text=w.text, page=page, near=_near(row, values[i], j), left=left,
                above=f"{line(i - 2)} {line(i - 1)}"[-170:], below=line(i + 1)[:110], right=_text(row[j + 1:j + 9])[:90],
                column=column, headings=tuple(texts[k][:90] for k in without[max(0, at - 4):at][::-1]), year=year, place=place))
            place += value >= 100 or "." in w.text or "%" in w.text  # "Revenue 4 10,589": the 4 is a note
    return found


def _near(row: list[Word], values: list[float | None], j: int) -> str:
    words: list[Word] = []
    for a in range(j - 1, -1, -1):
        if words and words[-1].x0 - row[a].x1 > 14:
            break
        if values[a] is None or words or row[a].text in "123":  # "Scope 1": the 1 belongs to the label
            words.append(row[a])
    return _text(words[::-1])[-160:]


def _column(rows: list[list[Word]], lettered: list[int], i: int, place: Word) -> tuple[str, int | None]:
    """The text above a number, and the year that stands above it or nearest to it in a row of years."""
    texts: list[str] = []
    year = None
    for b in range(i - 1, max(-1, i - ROWS_UP), -1):
        over = [w for w in rows[b] if w.x1 > place.x0 - 6 and w.x0 < place.x1 + 6 and (read_number(w.text) is None or read_year(w.text))]
        if year is None and lettered[b] <= 9:
            year = next((y for w in over if (y := read_year(w.text))), None)
        if over and len(texts) < 4 and lettered[b] < PROSE:
            texts.append(_text(over))
        if year and len(texts) >= 3:
            break
    return " ".join(texts)[:140], year or _nearest_year(rows, i, place)


def _nearest_year(rows: list[list[Word]], i: int, place: Word) -> int | None:
    for b in range(i - 1, max(-1, i - ROWS_UP), -1):
        years = [(min(abs(w.x0 + w.x1 - place.x0 - place.x1) / 2, abs(w.x1 - place.x1)), y) for w in rows[b] if (y := read_year(w.text))]
        if len({y for _, y in years}) >= 2:
            gap, year = min(years)
            return year if gap < 30 else None
    return None
