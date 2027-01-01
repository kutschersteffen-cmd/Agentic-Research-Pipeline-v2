"""What a standard report says (spec fast-rfp-and-reports, slice 3).

Every number is a `Num`: the raw value, a format from a fixed list, and where it comes from. The text a reader sees is
derived from the raw value, so a file can be read back and compared with it. Plain text in a sentence has no digit;
text that may hold digits is a `Label` (names, dates, headings) or a `Quoted` (stored text, character for character)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

Fmt = Literal["int", "dec1", "pct1", "pct2", "amount0", "amount", "amount2", "number"]
ChartKind = Literal["bar", "column", "line"]
MAX_ROWS = 60  # rows of a table that PowerPoint, Word and PDF show
MAX_CELL = 90  # characters of a text cell that PowerPoint and PDF show
GAP = "–"  # a cell without a value
NO_DATA = "No data for this period."
_DIGIT = re.compile(r"\d")


@dataclass(frozen=True)
class Num:
    """`value` is what is stored; `fmt` says how it is shown. `parts` makes it a sum: `value` must equal their total.
    `of` makes it a change in percent: `value` must equal (b - a) / a * 100 of the two values."""

    value: float
    fmt: Fmt
    source: str
    unit: str = ""
    parts: tuple[Num, ...] = ()
    of: tuple[Num, Num] | None = None


@dataclass(frozen=True)
class Label:
    """Text that may hold digits: a name, a date, a period, a fixed heading or field name."""

    text: str


@dataclass(frozen=True)
class Quoted:
    """Stored text, shown character for character (a rationale, an item description, a commitment)."""

    text: str
    source: str


Part = str | Num | Label | Quoted
Sentence = tuple[Part, ...]
Cell = Num | Label | Quoted | None


def _round(value: float, places: int) -> str:
    """Half up, never `-0.0`, thousands separated."""
    q = Decimal(str(value)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return f"{q:,.{places}f}" if q != 0 else f"{abs(q):,.{places}f}"


_EXCEL = {"int": "#,##0", "dec1": "#,##0.0", "pct1": '0.0" %"', "pct2": '0.00" %"', "amount0": "#,##0", "amount": "#,##0.0", "amount2": "#,##0.00", "number": "General"}
_WITH_UNIT = ("amount0", "amount", "amount2")


def excel_format(num: Num) -> str:
    """The Excel number format that shows `num` the way `display` does (also the PowerPoint chart's label format)."""
    return _EXCEL[num.fmt] + (f' "{num.unit}"' if num.fmt in _WITH_UNIT and num.unit else "")


def display(num: Num) -> str:
    """The text of a number: `38.26` is `38`, `38.3`, `38.3 %`, `38.3 EUR m` or `38.26` in the five formats."""
    v = num.value
    if num.fmt == "int":
        return _round(v, 0)
    if num.fmt == "dec1":
        return _round(v, 1)
    places = {"0": 0, "2": 2}.get(num.fmt[-1], 1)
    if num.fmt in ("pct1", "pct2"):
        return f"{_round(v, places)} %"
    if num.fmt in _WITH_UNIT:
        return f"{_round(v, places)} {num.unit}".strip()
    return f"{int(v):,}" if float(v).is_integer() else f"{v:,.10g}"  # "number": as stored


def cell_text(cell: Cell) -> str:
    if cell is None:
        return GAP
    return display(cell) if isinstance(cell, Num) else cell.text


def sentence_text(sentence: Sentence) -> str:
    return "".join(p if isinstance(p, str) else display(p) if isinstance(p, Num) else p.text for p in sentence)


def said(*parts: Part) -> Sentence:
    """A sentence; plain text with a digit is refused, so a number can only come in as a `Num`."""
    for p in parts:
        if isinstance(p, str) and _DIGIT.search(p):
            raise ValueError(f"A digit in plain text: {p!r}. Use Num, Label or Quoted.")
    return parts


@dataclass(frozen=True)
class Table:
    columns: tuple[str, ...]
    rows: tuple[tuple[Cell, ...], ...]
    widths: tuple[float, ...] = ()  # of the columns in Word, in inches (a page holds 6); without them all are equal


@dataclass(frozen=True)
class Series:
    name: str
    values: tuple[Num | None, ...]  # None is a gap, never 0


@dataclass(frozen=True)
class Chart:
    kind: ChartKind
    category_label: str
    categories: tuple[str, ...]
    series: tuple[Series, ...]
    color: str | None = None  # of the bars in PowerPoint, as `#RRGGBB`; without one the first colour of the house

    def __post_init__(self) -> None:
        if len(self.series) != 1 or len(self.series[0].values) != len(self.categories):
            raise ValueError("A chart has one series with a value (or a gap) per category.")


@dataclass(frozen=True)
class Picture:
    """A chart drawn elsewhere. Only Word and a running text show it; what it says is not checked against the data."""

    png: bytes
    width: float  # inches
    text: str  # what it shows, for a person who cannot see it


@dataclass(frozen=True)
class Section:
    heading: str
    sentences: tuple[Sentence, ...] = ()
    table: Table | None = None
    chart: Chart | None = None
    picture: Picture | None = None  # stands after the sentences
    excel_only: bool = False  # the full table that the other formats leave out
    part: bool = False  # belongs to the section before it: a smaller heading in Word and in a running text

    def __post_init__(self) -> None:
        for s in self.sentences:
            said(*s)


@dataclass(frozen=True)
class ReportContent:
    title: str
    subtitle: str
    as_of: date
    sections: tuple[Section, ...]
    closing: Sentence = field(default=())  # the last line of the file (slice 4)
    one_page: bool = False  # drawn by `fact_sheet_files` instead of the deck and the plain Word file
    running_text: bool = False  # mostly text: its PDF is A4 pages by `running_text`, not slides, and no cell is cut there


def chart_table(chart: Chart) -> Table:
    """The data of a chart as a table, for the formats that have no chart."""
    rows = tuple((Label(c), *(s.values[i] for s in chart.series)) for i, c in enumerate(chart.categories))
    return Table((chart.category_label, *(s.name for s in chart.series)), rows)


def table_of(section: Section) -> Table | None:
    """The table a format without charts shows for a section: its own, else the data of its chart."""
    return section.table or (chart_table(section.chart) if section.chart else None)


def _nums_of_table(table: Table) -> Iterator[Num]:
    for row in table.rows:
        yield from (c for c in row if isinstance(c, Num))


def all_nums(content: ReportContent) -> Iterator[Num]:
    """Every number of the content, in reading order (the closing line is not counted)."""
    for sec in content.sections:
        for s in sec.sentences:
            yield from (p for p in s if isinstance(p, Num))
        if sec.table:
            yield from _nums_of_table(sec.table)
        if sec.chart:
            yield from (v for s in sec.chart.series for v in s.values if v is not None)


def with_closing(content: ReportContent) -> ReportContent:
    """The content with its last line: the date and how many figures there are to check (every `Num` before it)."""
    n = sum(1 for _ in all_nums(content))
    return replace(content, closing=said("Data as of ", Label(content.as_of.isoformat()), ". ", Label(str(n)), " figures checked against the data."))


def cut_text(text: str) -> str:
    return text if len(text) <= MAX_CELL else text[: MAX_CELL - 1] + "…"


def _cut_cell(cell: Cell) -> Cell:
    if isinstance(cell, Quoted):
        return replace(cell, text=cut_text(cell.text))
    if isinstance(cell, Label):
        return replace(cell, text=cut_text(cell.text))
    return cell


def prepare(content: ReportContent, fmt: str) -> ReportContent:
    """The content as one format shows it: no Excel-only section, tables of at most 60 rows with a line that says so,
    and in PowerPoint and PDF text cells of at most 90 characters. Excel shows everything."""
    if fmt == "xlsx":
        return content
    out = []
    for sec in content.sections:
        if sec.excel_only:
            continue
        table, sentences = sec.table, sec.sentences
        if table is not None:
            shown = table.rows[:MAX_ROWS]
            if len(table.rows) > MAX_ROWS:
                sentences += (said("Showing ", Num(MAX_ROWS, "int", "table rows shown"), " of ",
                                   Num(len(table.rows), "int", "table rows"), ". The Excel file has all rows."),)
            if fmt == "pptx" or (fmt == "pdf" and not content.running_text):
                shown = tuple(tuple(_cut_cell(c) for c in row) for row in shown)
            table = replace(table, rows=shown)
        out.append(replace(sec, sentences=sentences, table=table))
    return replace(content, sections=tuple(out))


def empty_section(heading: str) -> Section:
    return Section(heading, (said(NO_DATA),))
