"""What the places of the words on a PDF page say, without a model: the page as a table (rows by height, columns where numbers
stand above each other, so it needs no drawn lines), and its footnotes with the numbers they belong to."""

from __future__ import annotations

import functools
import itertools
import logging
import math
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from arp.checks.numeric import candidates
from arp.extraction.page_ocr import words_in_picture

logger = logging.getLogger(__name__)

SAME_ROW = 0.4  # of a word's height: how far apart the middles of two words of one row may be
SAME_CELL = 0.75  # of a word's height: the widest gap inside a cell
RAISED = 0.8  # of the line's largest type: a footnote mark is smaller than the text it stands at
WIDEST_HEADING = 15  # times a word's height: a wider line above a column runs across the table
NAME_LINES = 3  # lines above and below a row's numbers that can belong to its name
PAGE_FOOT, PAGE_HEAD = 0.6, 0.1  # of the page: a table that goes on reaches below the one, the running title ends at the other
MIN_NOTE = 12  # characters
PICTURE = 0.1  # of the page: a smaller picture is a logo or an icon
FEW_NUMBERS = 10  # of three digits or more: a page with this many has its tables as text
_SUPERSCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
_SIGN = r"(?:\d{1,2}|\*{1,3}|[†‡§]|[a-h])"
_SIGNS = re.compile(rf"{_SIGN}(?:\s*[,;]\s*{_SIGN})*")
_GLUED = re.compile(r"(?<!CO)(?<![mM])([⁰¹²³⁴⁵⁶⁷⁸⁹]+)|(?<=[\w)%])(\*{1,3})(?!\w)|(?<=[A-Za-z\d%])\s?[(\[](\d{1,2})[)\]](?=\s|$)")
_FORMULA = re.compile(r"(?:CO|m|km|N|NO|CH|SO)$")  # the raised or lowered digit after it belongs to a unit or a gas
_NOTE = re.compile(rf"[(\[]?({_SIGN})[)\].:]?\s*(.*)")
_NOTE_START = re.compile(r"[(\[]?\d{1,2}[)\].:]?\s+[A-Z*“\"]|[(\[]?\d{1,2}[)\]]|\*|[†‡§]|[a-h][)\]]")
_NUMBER_CELL = re.compile(r"[~≈<>≥≤(–-]?\s*(?:[A-Z]{3}|[€$£])?\s*\d[\d.,’'\s]*\s*(?:%|[A-Za-z²³/0-9]{0,6}|\)|\*)?")
_ONLY_NUMBER = re.compile(r"(?!(?:19|20)\d\d[-–/](?:20)?\d\d$)[\d.,%–()+~<>-]+")  # "2023-2025" is the name of a column


@dataclass(frozen=True)
class Word:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str

    @property
    def middle(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def height(self) -> float:
        return self.y1 - self.y0


@dataclass(frozen=True)
class Note:
    sign: str
    text: str


@dataclass(frozen=True)
class Cell:
    text: str
    heading: str


@dataclass
class PageLayout:
    words: list[Word] = field(default_factory=list)
    signs: list[Word] = field(default_factory=list)  # the footnote marks, each where it stands
    notes: dict[str, Note] = field(default_factory=dict)  # mark -> the note at the foot of the page
    height: float = 0.0
    parsed: str = ""  # the page's text from the PDF parser, whose Markdown tables are a second reading of its rows
    before: Callable[[], PageLayout | None] = field(default=lambda: None, repr=False)  # the page before, for a table that goes on

    def table(self) -> list[list[str]]:
        """Every row of the page: its text left of the numbers, then one cell for each column of numbers."""
        rows = [cells_of(row) for row in rows_of_words(self.words)]
        columns = _number_columns([c for row in rows for c in row if _NUMBER_CELL.fullmatch(c.text)])
        return [_in_columns(row, columns) for row in rows] if columns else []

    def named_rows(self) -> list[tuple[list[str], list[str]]]:
        """Each row with numbers: every way to read its name, and its cells. A long name is broken into lines, and the numbers
        stand beside one of them, so the name can go on in the lines above and below that hold no number. The parser's tables
        add their rows: it knows merged cells and drawn lines, and fails on other tables than the places of the words do."""
        rows = [(row[0], [c for c in row[1:] if c]) for row in self.table()]
        named = _rows_in_markdown(self.parsed)
        for i, (name, cells) in enumerate(rows):
            if cells:
                above = _names_only(rows[max(0, i - NAME_LINES):i][::-1])[::-1]
                below = _names_only(rows[i + 1:i + 1 + NAME_LINES])
                own = [name] if name else []
                named.append(([" ".join([*above[a:], *own, *below[:b]]) for a in range(len(above), -1, -1) for b in range(len(below) + 1)], cells))
        return named

    def places_of(self, value: float) -> list[Word]:
        return [w for w in self.words if any(math.isclose(abs(value), abs(n), rel_tol=1e-9) for n in candidates(w.text))]

    def notes_of(self, value: float) -> list[Note]:
        """The footnotes marked in the row of a printed number or in the heading of its column."""
        found = {s.text for place in self.places_of(value) for s in self.signs if self._belongs(s, place)}
        return [self.notes[sign] for sign in sorted(found) if sign in self.notes]

    def headings_of(self, value: float) -> list[str]:
        """The text above each column that prints the number."""
        return [text for place in self.places_of(value) if (text := self.heading_above(place))]

    def table_headings_of(self, value: float) -> list[str]:
        """The text above each place that prints the number, when it stands in a cell of its own everywhere; none for a number that
        is also printed in a sentence."""
        cells = self.cells_with(value)
        return [c.heading for c in cells] if all(c.heading and _NUMBER_CELL.fullmatch(c.text) for c in cells) else []

    def cells_with(self, value: float) -> list[Cell]:
        """The whole text of each cell that prints the number, with the heading of its column."""
        cells = [c for row in rows_of_words(self.words) for c in cells_of(row)]
        return [Cell(c.text, self.heading_above(p)) for p in self.places_of(value) for c in cells
                if c.x0 <= p.x0 and p.x1 <= c.x1 and c.y0 <= p.middle <= c.y1]

    def labels_of(self, value: float) -> list[str]:
        """The text left of each place that prints the number, also where its lines and the number's stand at other heights; empty
        where another number stands between, since the text can be that one's."""
        return [self._label_beside(place) for place in self.places_of(value)]

    def _label_beside(self, place: Word) -> str:
        beside = [c for row in rows_of_words([w for w in self.words if w.x1 < place.x0 and min(w.y1, place.y1) - max(w.y0, place.y0) > 0.3 * place.height])
                  for c in cells_of(row)]
        label = " ".join(c.text for c in sorted(beside, key=lambda c: c.x0))
        return "" if re.search(r"\d", label) else label

    def heading_above(self, place: Word) -> str:
        """The text above a number's column; where a table goes on from the page before without its heading, the one there."""
        top, text = self._heading_top(place), ""
        if top is not None:
            h = place.height
            above = [w for w in self.words if top - 1 <= w.y0 and w.y1 <= place.y0 + 1 and not is_number(w.text)]
            texts = [t for row in rows_of_words(above) for cell in cells_of(row)
                     for t in ([cell] if cell.x1 - cell.x0 < WIDEST_HEADING * h else [w for w in row if cell.x0 <= w.x0 < cell.x1])]
            text = " ".join(t.text for t in texts if min(t.x1, place.x1 + h) > max(t.x0, place.x0 - h))
        if text or not self._starts_with_numbers(place) or (before := self.before()) is None:
            return text
        return before.heading_above(last) if (last := before._last_in_column(place)) else ""

    def _starts_with_numbers(self, place: Word) -> bool:
        """Nothing but numbers stands above it up to the running title of the page."""
        return all(is_number(w.text) for w in self.words
                   if PAGE_HEAD * self.height < w.y0 and w.y1 <= place.y0 + 1 and min(w.x1, place.x1) > max(w.x0, place.x0))

    def _last_in_column(self, place: Word) -> Word | None:
        """The lowest number of this page in the column that `place` continues on the next page."""
        column = [w for w in self.words if is_number(w.text) and w.y0 > PAGE_FOOT * self.height
                  and min(abs(w.x0 - place.x0), abs(w.x1 - place.x1), abs(w.x0 + w.x1 - place.x0 - place.x1) / 2) < place.height / 2]
        return max(column, key=lambda w: w.y1, default=None)

    def _belongs(self, sign: Word, place: Word) -> bool:
        h = place.height
        if place.y0 - 0.8 * h < sign.middle < place.y1 + 0.4 * h:
            return True
        top = self._heading_top(place)
        above = top is not None and top - 0.6 * h <= sign.middle < place.y0
        return above and min(sign.x1, place.x1 + 3 * h) > max(sign.x0, place.x0 - 3 * h)

    def _heading_top(self, place: Word) -> float | None:
        """How far up the heading of a number's column reaches: up through the numbers, then through the text above them."""
        h, y, top = place.height, place.y0, None
        above = [w for w in self.words if w.y1 <= place.y0 + 1 and min(w.x1, place.x1 + h) > max(w.x0, place.x0 - h)]
        for w in sorted(above, key=lambda w: -w.y1):
            number = is_number(w.text)
            if y - w.y1 > (4 if top is None else 1.6) * h or (number and top is not None):
                break
            y = min(y, w.y0)
            top = top if number else y
        return top


def read_layout(path: str | None, page: int, parsed: str = "") -> PageLayout | None:
    """The layout of the 1-indexed page, with its text from the parser when the caller has it; None when there is no such page
    or no way to read it. Blocking."""
    if not path or not path.lower().endswith(".pdf") or not Path(path).is_file():
        return None
    try:
        import pymupdf

        with pymupdf.open(path) as pdf:
            layout = _layout(pdf[page - 1]) if 1 <= page <= len(pdf) else None
        if layout:
            layout.before = functools.partial(read_layout, path, page - 1)
            layout.parsed = parsed
        return layout
    except Exception:  # noqa: BLE001 -- a second look at the page: without it the value keeps the checks it has
        logger.warning("the layout of page %d of %s is not known", page, path, exc_info=True)
        return None


def text_in_box(path: str, page: int, left: float, top: float, right: float, bottom: float) -> str:
    """The words whose middle lies in a rectangle of the page, given as fractions of its size. Blocking."""
    import pymupdf

    with pymupdf.open(path) as pdf:
        if not 1 <= page <= len(pdf):
            return ""
        sheet = pdf[page - 1]
        box = pymupdf.Rect(left * sheet.rect.width, top * sheet.rect.height, right * sheet.rect.width, bottom * sheet.rect.height)
        words = _layout(sheet).words
    inside = [w for w in words if box.x0 <= (w.x0 + w.x1) / 2 <= box.x1 and box.y0 <= w.middle <= box.y1]
    return "\n".join(" ".join(w.text for w in row) for row in rows_of_words(inside))


def _layout(page) -> PageLayout:
    turned = page.rotation_matrix
    words = [_word(w[:4], w[4], turned) for w in page.get_text("words")]
    lines = [[(s, _word(s["bbox"], s["text"], turned)) for s in line["spans"] if s["text"].strip()]
             for block in page.get_text("dict")["blocks"] for line in block.get("lines", [])]
    signs, notes = _footnotes([line for line in lines if line])
    words = [_without_mark(w, signs) for w in words]
    return PageLayout([*words, *_words_in_pictures(page, words)], signs, notes, page.rect.height)


def _words_in_pictures(page, words: list[Word]) -> list[Word]:
    """A table pasted as a picture: what stands in the large pictures of a page whose own text has few numbers."""
    import pymupdf

    sheet = abs(page.rect.width * page.rect.height)
    pictures = [box for i in page.get_image_info() if abs((box := pymupdf.Rect(i["bbox"]) * page.rotation_matrix & page.rect).get_area()) > PICTURE * sheet]
    if not pictures or sum(len(re.sub(r"\D", "", w.text)) >= 3 for w in words) >= FEW_NUMBERS:
        return []
    return [w for w in _pictured(page.parent.name, page.number) if any(box.contains(((w.x0 + w.x1) / 2, w.middle)) for box in pictures)]


@functools.lru_cache(maxsize=256)
def _pictured(path: str, index: int) -> list[Word]:
    """The words of a page as its picture shows them; none where the package that reads them is missing."""
    import pymupdf

    try:
        with pymupdf.open(path) as pdf:
            return [Word(*w) for w in words_in_picture(pdf[index])]
    except RuntimeError:
        logger.warning("the picture on page %d of %s is not read", index + 1, path, exc_info=True)
        return []


def _word(box, text: str, turned) -> Word:
    import pymupdf

    r = pymupdf.Rect(box) * turned
    return Word(r.x0, r.y0, r.x1, r.y1, text)


def _without_mark(word: Word, signs: list[Word]) -> Word:
    """4,200,000 with a raised 1 is one word of the PDF, "4,200,0001": the mark is cut off, before anyone reads the number."""
    if not re.search(r"\d", word.text):
        return word
    near = 0.4 * word.height
    on_word = [s for s in signs if word.x0 - near < s.x0 and s.x1 < word.x1 + near and s.x1 - s.x0 < word.x1 - word.x0 and word.y0 - s.height < s.middle < word.y1]
    behind = [s for s in on_word if s.x1 > word.x1 - near and s.x0 > word.x0 + 1]
    before = [s for s in on_word if s.x0 < word.x0 + near and s not in behind]
    x0, x1, text = word.x0, word.x1, word.text
    if behind and (cut := re.fullmatch(rf"(.*\d[^\d(\[]?)[(\[]?{_marks(behind)}[)\]]?([.,;:)]?)", text)):
        text, x1 = cut[1] + cut[2], behind[0].x0
    if before and (cut := re.fullmatch(rf"[(\[]?{_marks(before)}[)\]]?(\D?\d.*)", text)):
        text, x0 = cut[1], before[0].x1
    return Word(x0, word.y0, x1, word.y1, text)


def _marks(signs: list[Word]) -> str:
    return r"\s*[,;]\s*".join(re.escape(s.text) for s in signs)


# The table


def rows_of_words(words: list[Word]) -> list[list[Word]]:
    rows: list[list[Word]] = []
    for w in sorted(words, key=lambda w: (w.middle, w.x0)):
        if rows and w.middle - sum(o.middle for o in rows[-1]) / len(rows[-1]) < SAME_ROW * max(w.height, rows[-1][0].height):
            rows[-1].append(w)
        else:
            rows.append([w])
    return [sorted(row, key=lambda w: w.x0) for row in rows]


def cells_of(row: list[Word]) -> list[Word]:
    cells: list[Word] = []
    for w in row:
        last = cells[-1] if cells else None
        if last and w.x0 - last.x1 < SAME_CELL * row[0].height:
            cells[-1] = Word(last.x0, min(last.y0, w.y0), max(last.x1, w.x1), max(last.y1, w.y1), f"{last.text} {w.text}")
        else:
            cells.append(w)
    return cells


def is_number(text: str) -> bool:
    return _ONLY_NUMBER.fullmatch(text) is not None


def _number_columns(numbers: list[Word]) -> list[tuple[float, float]]:
    """Where two or more numbers stand above each other, from left to right."""
    columns: list[list[float]] = []
    for n in sorted(numbers, key=lambda n: n.x0):
        column = next((c for c in columns if min(c[1], n.x1) > max(c[0], n.x0) and n.x1 - n.x0 < 3 * max(20, c[1] - c[0])), None)
        if column:
            column[:] = [min(column[0], n.x0), max(column[1], n.x1), column[2] + 1]
        else:
            columns.append([n.x0, n.x1, 1])
    return sorted((left, right) for left, right, count in columns if count > 1)


def _in_columns(row: list[Word], columns: list[tuple[float, float]]) -> list[str]:
    cells = [""] * (len(columns) + 1)
    for c in row:
        shared, best = max((min(right, c.x1) - max(left, c.x0), i) for i, (left, right) in enumerate(columns))
        at = best + 1 if shared > 0 else sum(right < c.x0 for _, right in columns)
        cells[at] = f"{cells[at]} {c.text}".strip()
    return cells


def _rows_in_markdown(text: str) -> list[tuple[list[str], list[str]]]:
    """The rows of a text's pipe tables: the first cell with words names a row, the cells after it are its numbers."""
    named = []
    for line in text.splitlines():
        if line.lstrip().startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            at = next((i for i, c in enumerate(cells) if re.search(r"[^\W\d_]{2}", c)), None)
            if at is not None and (after := [c for c in cells[at + 1:] if c]):
                named.append(([cells[at]], after))
    return named


def _names_only(rows: list[tuple[str, list[str]]]) -> list[str]:
    return [name for name, _ in itertools.takewhile(lambda row: row[0] and not row[1], rows)]


# The footnotes


def _footnotes(lines: list[list[tuple[dict, Word]]]) -> tuple[list[Word], dict[str, Note]]:
    sizes = Counter()
    for span, word in (s for line in lines for s in line):
        sizes[round(span["size"], 1)] += len(word.text)
    body = sizes.most_common(1)[0][0] if sizes else 0
    signs: list[Word] = []
    notes: list[tuple[str, list[str], Word]] = []  # sign, the lines of the text, the place of its last line
    for line in _with_loose_signs(lines):
        own = _signs_of(line)
        text, size = " ".join("".join(w.text for _, w in line).split()), max(s["size"] for s, _ in line)
        first, small = line[0][1], size <= max(0.97 * body, 8)
        leads = bool(own) and own[0].x0 == first.x0 and own[0].y0 == first.y0
        begun = _NOTE.fullmatch(text.translate(_SUPERSCRIPT)) if leads or (small and _NOTE_START.match(text)) else None
        if begun and (not begun[2] or re.search(r"[A-Za-z]{3}", begun[2])):
            notes.append((begun[1], [begun[2]], first))
        elif notes and small and _goes_on(notes[-1][2], first):
            notes[-1] = (notes[-1][0], [*notes[-1][1], text], Word(notes[-1][2].x0, first.y0, first.x1, first.y1, ""))
        else:
            signs += own
    texts = {sign: " ".join(parts).strip() for sign, parts, _ in notes}  # the lowest on the page wins: a list above it is none
    return signs, {sign: Note(sign, text) for sign, text in texts.items() if len(text) >= MIN_NOTE}


def _with_loose_signs(lines: list[list[tuple[dict, Word]]]) -> list[list[tuple[dict, Word]]]:
    """Some PDFs print a raised mark as a line of its own: it goes back to the text it stands behind."""
    loose = [line for line in lines if len(line) == 1 and _SIGNS.fullmatch(line[0][1].text.translate(_SUPERSCRIPT).strip("()[] "))]
    kept = [list(line) for line in lines if line not in loose]
    for line in loose:
        span, w = line[0]
        home = next((k for k in kept if k[-1][0]["size"] * RAISED >= span["size"] and -2 <= w.x0 - k[-1][1].x1 < k[-1][1].height / 2
                     and k[-1][1].y0 - w.height / 2 < w.middle < k[-1][1].middle), None)
        kept.append(line) if home is None else home.append(line[0])
    return kept


def _goes_on(last: Word, line: Word) -> bool:
    return -2 < line.y0 - last.y1 < 1.1 * line.height and -3 <= line.x0 - last.x0 < 60


def _signs_of(line: list[tuple[dict, Word]]) -> list[Word]:
    """The footnote marks of a printed line: smaller raised type, raised figures, stars and numbers in brackets."""
    size, foot = max(s["size"] for s, _ in line), max(w.y1 for _, w in line)
    found = []
    for i, (span, w) in enumerate(line):
        plain = w.text.translate(_SUPERSCRIPT).strip("()[] ")
        raised = span["flags"] & 1 or (span["size"] <= RAISED * size and w.y1 < foot - 0.12 * size)
        if raised and _SIGNS.fullmatch(plain):
            if not (i and _FORMULA.search(line[i - 1][1].text.strip())):
                found += [Word(w.x0, w.y0, w.x1, w.y1, sign) for sign in re.findall(_SIGN, plain)]
        else:
            found += [Word(w.x0, w.y0, w.x1, w.y1, next(filter(None, m.groups())).translate(_SUPERSCRIPT)) for m in _GLUED.finditer(w.text)]
    return found
