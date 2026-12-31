"""Every number a PDF prints, with the words that say what it is: the label left of it, the lines above and below, the heading and the
year of its column. Read from the places of the words on the page, without a model and without knowing any field."""

from __future__ import annotations

import functools
import re
import threading
from bisect import bisect_left
from dataclasses import dataclass, replace
from pathlib import Path

from arp.core.pdf_text import CODED_DIGIT, DIGIT_OF_CODE, digits_are_coded
from arp.extraction.page_layout import Word, rows_of_words

_CURRENCY_CODE = r"(?:(?:US|A|C|HK|NZ|S)(?=\$)|[A-Z]{3}|Rs\.?)?[$€£¥₹`]?"
_NUMBER = re.compile(
    rf"[(\[~<>≈+\-–−]*{_CURRENCY_CODE}[-–−]?"
    r"(\d{1,3}(?:[,\u202f\u00a0 ’']\d{3})+(?:\.\d+)?|\d{1,2}(?:,\d{2})+,\d{3}(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(%|bn|b|m|million|billion|k|Mt|kt|GWh|TJ|PJ|ML)?[)\],;:.*]*\d?")  # the last digit: a footnote mark
_MARKS = "*†‡◊^#@¹²³⁴⁵⁶⁷⁸⁹▲△✓√§"
_YEAR = re.compile(r"\(?(?:(?:(?:2[89]|3[01])[./-]\d\d?|12/31)[./-]|(?:FY|CY)?[’']?)(20[1-4]\d)(?:[/–-](\d\d)(?!\d))?(?:\D|\d?$)|\(?(?:FY|CY)[’']?(\d\d)(?:[/–-](\d\d))?(?:\D|$)", re.IGNORECASE)
_LOWERED = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")  # CO₂ is CO2 in a schema's keywords
# wide spaces and bullets that a font files under private codes; a narrow space only behind a number ("1,631 million"): it also stands inside one
_BETWEEN_WORDS = re.compile("[\u2000-\u200b\u205f\u3000\ue000-\uf8ff]+|(?<=[\\d%])[\u00a0\u202f](?=[^\\W\\d_])")
_WORDS = re.compile(r"[^\W\d_]{2,}")
_ANY_VALUE = re.compile(r"(?<![\w,.])[(<~]?[$€£]?(?:\d{3,}|\d+[.,%])[\d.,]*%?\)?(?= |$)")  # not the 1 of "Scope 1"

_SWAPPED = str.maketrans(",.", ".,")  # 1.234,5 is 1,234.5
_DATE = re.compile(r"\d\d?\.\d\d?\.(?:\d\d){1,2}(?!\d)")
_PLAIN_POINT = re.compile(r"[^\d.,]*(?:\d+\.\d{1,2}|0\.\d+)(?:[^\d.,].*|[.,])?")
_COMMA_THOUSANDS = re.compile(r"(?<![\d,.])[1-9]\d{0,2}(?:,\d{3})+(?!\d)")
_POINT_THOUSANDS = re.compile(r"(?<![\d,.])[1-9]\d{0,2}(?:\.\d{3})+(?!\d)")
_COMMA_DECIMAL = re.compile(r"[(\-–−+~<>≈$€£]*\d+(?:\.\d{3})*,\d{1,2}[)%*]*")
# "€3.1", "3.1%" and "45.2" have a decimal point; "3.1" to "31.12" alone may be a chapter or a date
_POINT_DECIMAL = re.compile(r"[$€£]\d+\.\d{1,2}(?!\d)|(?<![\d.,])\d+\.\d{1,2}(?:%|bn|m\b)|(?<![\d.,])(?:3[2-9]|[4-9]\d|\d{3})\.\d{1,2}(?![\d.])")
_FIRST_DIGITS, _NEXT_DIGITS = re.compile(r"[(\-–−+~<>≈$€£]*[1-9]\d{0,2}"), re.compile(r"\d{3}(?:[.,]\d+)?[)*]*")  # the parts of "71 944,5"; not "Goal 7 100%"
_NUMBERED = re.compile(  # "Scope 1 345": the 1 is a name
    r"(?:scopes?|categor(?:y|ies)|kategorien?|catégories?|notes?|tier|figures?|tables?|pages?|goals?|sdgs?|chapters?|sections?|abbildung|tabelle|seite|kapitel"
    r"|tableaux?|objectifs?|odd|chapitres?)$", re.IGNORECASE)
SAME_NUMBER = 0.42  # of the type's height: the widest space inside a number

ROWS_UP = 45  # how far above a number its column heading is looked for
PROSE = 16  # words: a longer line is no heading
_READING = threading.Lock()
MIN_ROWS = 14  # a page with fewer rows is not split into two columns of text


@dataclass(frozen=True)
class _Read(Word):
    value: float | None  # None: no number
    at: int | None = None  # where it starts in the text of a report without pages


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
    at: int | None = None  # where it starts in the text of a report without pages

    @property
    def percent(self) -> bool:
        return "%" in self.text or self.right.lower().startswith(("%", "percent", "per cent"))

    @property
    def around(self) -> str:
        return " ".join((self.near, self.left, self.above, self.below, self.right, self.column, *self.headings[:2]))


def read_number(text: str, decimal_comma: bool = False) -> float | None:
    if decimal_comma:
        if _DATE.search(text):
            return None
        if not _PLAIN_POINT.fullmatch(text):  # 17.9 is 17.9 there too
            text = text.translate(_SWAPPED)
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
        pages = [rows_of_words(_words(page)) for page in pdf]
        commas = _decimal_commas(pages)
        spaced = _spaced_thousands(pages, commas)
        for index, (words, comma) in enumerate(zip(pages, commas, strict=True), start=1):
            rows = [_read(_joined(row) if spaced else row, comma) for row in words]
            gutter = _gutter(rows)
            halves = [rows] if gutter is None else [
                [part for row in rows if (part := [w for w in row if (w.x0 < gutter) is left])] for left in (True, False)]
            for half in halves:
                found += _numbers_in(half, index)
    return tuple(found)


def numbers_of_text_rows(rows: list[list[tuple[Word, int]]]) -> list[PrintedNumber]:
    """The numbers of a report without pages. `rows`: its words, each with where it starts in the text."""
    comma = sum(_comma_vote(w.text) for row in rows for w, _ in row) > 0
    read = [zip(_read([replace(w, text=w.text.translate(_LOWERED)) for w, _ in row], comma), row, strict=True) for row in rows]
    return _numbers_in([[_Read(r.x0, r.y0, r.x1, r.y1, r.text, r.value, at) for r, (_, at) in row] for row in read], 1)


def _words(page) -> list[Word]:
    import pymupdf

    turned = page.rotation_matrix
    printed = page.get_text("words")
    coded = any(CODED_DIGIT.search(w[4]) for w in printed) and digits_are_coded(page)
    signs = _LOWERED | DIGIT_OF_CODE if coded else _LOWERED
    words = []
    for w in printed:
        box, parts = pymupdf.Rect(w[:4]) * turned, [p for p in _BETWEEN_WORDS.split(w[4].translate(signs)) if p]
        width = (box.x1 - box.x0) / max(1, sum(map(len, parts)) + len(parts) - 1)
        at = box.x0
        for part in parts:
            words.append(Word(at, box.y0, at + width * len(part), box.y1, part))
            at += width * (len(part) + 1)
    return words


def _decimal_commas(pages: list[list[list[Word]]]) -> list[bool]:
    """For each page whether its numbers have a decimal comma: as its own numbers show, else as those of the whole report."""
    votes = [sum(_comma_vote(w.text) for row in rows for w in row) for rows in pages]
    return [(vote or sum(votes)) > 0 for vote in votes]


def _comma_vote(text: str) -> int:
    """1 for a decimal comma ("12,5"), -1 against it: a comma between thousands ("1,234") or a decimal point ("€3.1"), 0 for all else."""
    if _COMMA_THOUSANDS.search(text) or _POINT_DECIMAL.search(text):
        return -1
    return int(_COMMA_DECIMAL.fullmatch(text) is not None)


def _spaced_thousands(pages: list[list[list[Word]]], commas: list[bool]) -> bool:
    """Whether the report puts a space between thousands, more often than a comma or a point."""
    marked = sum(bool((_POINT_THOUSANDS if comma else _COMMA_THOUSANDS).search(w.text)) for rows, comma in zip(pages, commas, strict=True)
                 for row in rows for w in row)
    return sum(len(row) - len(_joined(row)) for rows in pages for row in rows) > marked


def _joined(row: list[Word]) -> list[Word]:
    """The row with the parts of a number such as "71 944" as one word."""
    out: list[Word] = []
    for w in row:
        last = out[-1] if out else None
        if (last and _NEXT_DIGITS.fullmatch(w.text) and w.x0 - last.x1 < SAME_NUMBER * w.height and _starts_number(out)):
            out[-1] = Word(last.x0, min(last.y0, w.y0), w.x1, max(last.y1, w.y1), f"{last.text} {w.text}")
        else:
            out.append(w)
    return out


def _starts_number(row: list[Word]) -> bool:
    first, *more = row[-1].text.split(" ")
    return bool(_FIRST_DIGITS.fullmatch(first)) and all(p.isdigit() for p in more) and not (len(row) > 1 and _NUMBERED.search(row[-2].text))


def _read(row: list[Word], comma: bool) -> list[_Read]:
    """The words with their values; a year is none."""
    def value(text: str) -> float | None:
        return None if read_year(text) and not re.search("[ ,.]", text) else read_number(text, comma)

    return [_Read(w.x0, w.y0, w.x1, w.y1, w.text, value(w.text)) for w in row]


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


def _numbers_in(rows: list[list[_Read]], page: int) -> list[PrintedNumber]:
    texts = [_text(row) for row in rows]
    lettered = [len(_WORDS.findall(t)) for t in texts]
    values = [[w.value for w in row] for row in rows]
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

            left = _ANY_VALUE.sub("#", " ".join("#" if " " in w.text else w.text for w in row[max(0, j - 29):j]))[-200:]
            found.append(PrintedNumber(
                value=value, text=w.text, page=page, near=_near(row, values[i], j), left=left,
                above=f"{line(i - 2)} {line(i - 1)}"[-170:], below=line(i + 1)[:110], right=_text(row[j + 1:j + 9])[:90],
                column=column, headings=tuple(texts[k][:90] for k in without[max(0, at - 4):at][::-1]), year=year, place=place, at=w.at))
            place += value >= 100 or bool(re.search("[.,%]", w.text))  # "Revenue 4 10,589": the 4 is a note
    return found


def _near(row: list[Word], values: list[float | None], j: int) -> str:
    words: list[Word] = []
    for a in range(j - 1, -1, -1):
        if words and words[-1].x0 - row[a].x1 > 14:
            break
        if values[a] is None or words or row[a].text in "123":  # "Scope 1": the 1 belongs to the label
            words.append(row[a])
    return _text(words[::-1])[-160:]


def _column(rows: list[list[_Read]], lettered: list[int], i: int, place: Word) -> tuple[str, int | None]:
    """The text above a number, and the year that stands above it or nearest to it in a row of years."""
    texts: list[str] = []
    year = None
    for b in range(i - 1, max(-1, i - ROWS_UP), -1):
        over = [w for w in rows[b] if w.x1 > place.x0 - 6 and w.x0 < place.x1 + 6 and (w.value is None or read_year(w.text))]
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
