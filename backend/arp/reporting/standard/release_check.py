"""The release check of a standard report (spec fast-rfp-and-reports, slice 4): the finished file is read back and compared
piece by piece with the content it was made from, so a report that shows a figure that is not in the data is never sent.

`check(data, fmt, content)` returns every miss; the caller sends nothing when there is one. `content` is what the writer
got (`prepare`d, with its closing line). The writers and this module share the position maps (`xlsx.cells`, `blocks`,
`deck.slides_of`), so a piece is always compared with the piece at its own place."""

from __future__ import annotations

import io
import re
import unicodedata
from dataclasses import dataclass, replace
from math import isclose
from typing import Literal

from arp.reporting.standard import xlsx
from arp.reporting.standard.blocks import blocks, clean, grid, shown
from arp.reporting.standard.content import Chart, Label, Num, ReportContent, all_nums, display, excel_format, table_of
from arp.reporting.standard.deck import SlideSpec, deck_html, slides_of

Reason = Literal["different", "missing", "not in data", "total", "cut off"]
_FIT_RULES = {"overflow", "overflow_x", "subheading_overflow", "collision"}
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_SUM_TOLERANCE = 1e-9
_STORED_TOLERANCE = 1e-12  # openpyxl writes 16 significant digits


@dataclass(frozen=True)
class Miss:
    where: str
    text: str  # what the file shows
    expected: str  # what the content says
    reason: Reason


def _words(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).split())


_ALEF = str.maketrans("", "", "\u0627\u0623\u0625\u0622\u0671")  # the PDF text layer drops the alef of a lam-alef ligature
_RTL = re.compile(r"[\u0590-\u08ff]")
_SCRIPT_EDGE = re.compile(r"(?<=[\u0590-\u08ff])(?=[A-Za-z0-9])|(?<=[A-Za-z0-9])(?=[\u0590-\u08ff])")


def _squash(text: str) -> str:
    visible = "".join(c for c in unicodedata.normalize("NFKC", text) if unicodedata.category(c) != "Cf")  # the PDF drops invisible format characters
    return "".join(visible.split()).translate(_ALEF)


def _logical(line: str) -> str:
    """A line as the PDF text layer gives it, with the words of every run of Arabic or Hebrew in their visual order, back in reading order."""
    out, run = [], []
    for word in _SCRIPT_EDGE.sub(" ", line).split(" "):  # two cells may run together: "شركةELECTION"
        if _RTL.search(word):
            run.append(word)
            continue
        out += [*reversed(run), word]
        run = []
    return " ".join([*out, *reversed(run)])


def _differs(where: str, found: str, expected: str) -> Miss | None:
    if _words(found) == _words(expected):
        return None
    return Miss(where, _words(found), _words(expected), "missing" if not found.strip() else "different")


def _stored(num: Num, found: object) -> bool:
    return isinstance(found, int | float) and not isinstance(found, bool) and isclose(found, num.value, rel_tol=_STORED_TOLERANCE, abs_tol=_STORED_TOLERANCE)


def _num_miss(where: str, num: Num, found: object) -> Miss | None:
    """A stored number against the `Num`: the value must be equal, not only its display."""
    if found is None:
        return Miss(where, "", display(num), "missing")
    if _stored(num, found):
        return None
    text = display(replace(num, value=float(found))) if isinstance(found, int | float) and not isinstance(found, bool) else str(found)
    return Miss(where, text, display(num), "different")


# --- what the numbers may be outside the pieces ---


def _allowed_digits(content: ReportContent, pages: int) -> set[str]:
    """Digit runs that may stand outside the pieces: page and slide numbers, and what a `Label` or a plain heading says."""
    texts = [content.title, content.subtitle, content.as_of.isoformat(), *(p.text for p in content.closing if isinstance(p, Label))]
    for sec in content.sections:
        texts += [sec.heading, *(p.text for s in sec.sentences for p in s if isinstance(p, Label))]
        if table := table_of(sec):
            texts += [*table.columns, *(c.text for r in table.rows for c in r if isinstance(c, Label))]
    return {run for t in texts for run in _NUMBER.findall(t)} | {str(n) for n in range(1, pages + 1)}


def _stray_on_page(where: str, texts: list[str], n: int) -> list[Miss]:
    """What a page or slide says outside its pieces: its own number and no other digit."""
    return [Miss(f"{where} {n}", t.strip(), "", "not in data") for t in texts if re.search(r"\d", t) and t.strip() != str(n)]


def _stray(where: str, texts: list[str], content: ReportContent, pages: int) -> list[Miss]:
    allowed = _allowed_digits(content, pages)
    return [Miss(where, run, "", "not in data") for t in texts for run in _NUMBER.findall(t) if run not in allowed]


# --- sums ---


def _totals(content: ReportContent) -> list[Miss]:
    """Sums add up and changes follow from their two values, both within a relative 1e-9."""
    out, seen = [], set()
    for num in all_nums(content):
        if num.source in seen:
            continue
        if num.parts:
            expected = sum(p.value for p in num.parts)
        elif num.of and num.of[0].value:
            expected = (num.of[1].value - num.of[0].value) / num.of[0].value * 100
        else:
            continue
        seen.add(num.source)
        if abs(num.value - expected) > _SUM_TOLERANCE * max(abs(num.value), abs(expected), 1e-300):
            out.append(Miss(num.source, display(num), display(replace(num, value=expected)), "total"))
    return out


# --- Excel ---


def _xlsx(data: bytes, content: ReportContent) -> list[Miss]:
    from openpyxl import load_workbook

    ws = load_workbook(io.BytesIO(data)).worksheets[0]
    out: list[Miss] = []
    slots = xlsx.cells(content)
    for slot in slots:
        where = f"{ws.title}!{ws.cell(slot.row, slot.col).coordinate}"
        found = ws.cell(slot.row, slot.col).value
        miss = _num_miss(where, slot.num, found) if slot.num is not None else _differs(where, "" if found is None else str(found), str(slot.value))
        if miss is None and slot.num is not None and (fmt := ws.cell(slot.row, slot.col).number_format) != excel_format(slot.num):
            miss = Miss(where, fmt, excel_format(slot.num), "different")
        if miss:
            out.append(miss)
    known = {(s.row, s.col) for s in slots}
    extra = [(c.coordinate, str(c.value)) for row in ws.iter_rows() for c in row if c.value is not None and (c.row, c.column) not in known]
    return out + [m for coord, text in extra for m in _stray(f"{ws.title}!{coord}", [text], content, 0)]


# --- Word ---


def _docx_items(data: bytes) -> list[tuple[str, object]]:
    from docx import Document
    from docx.table import Table as DocxTable
    from docx.text.paragraph import Paragraph

    doc = Document(io.BytesIO(data))
    items: list[tuple[str, object]] = []
    for child in doc.element.body.iterchildren():
        if child.tag.endswith("}p"):
            if text := Paragraph(child, doc).text:  # the empty line after a table is not a piece
                items.append(("p", text))
        elif child.tag.endswith("}tbl"):
            items.append(("t", [[c.text for c in row.cells] for row in DocxTable(child, doc).rows]))
    return items


def _table_misses(where: str, expected: list[list[str]], found: list[list[str]]) -> tuple[list[Miss], list[str]]:
    """Cell by row and column; what the file has beyond the expected cells comes back as stray text."""
    out: list[Miss] = []
    for r, row in enumerate(expected):
        for c, text in enumerate(row):
            have = found[r][c] if r < len(found) and c < len(found[r]) else None
            miss = _differs(f"{where}, row {r + 1}, column {c + 1}", "" if have is None else have, text)
            if miss:
                out.append(miss)
    extra = [t for r, row in enumerate(found) for c, t in enumerate(row) if r >= len(expected) or c >= len(expected[r])]
    return out, extra


def _docx(data: bytes, content: ReportContent) -> list[Miss]:
    found = _docx_items(data)
    out: list[Miss] = []
    stray: list[str] = []
    n_table = 0
    pieces = [b for b in blocks(content) if b.kind != "picture"]  # the paragraph of a picture has no text
    for i, block in enumerate(pieces):
        have = found[i] if i < len(found) else None
        if block.kind == "table":
            n_table += 1
            rows = [[clean(shown(c)) for c in row] for row in grid(block.table)]
            misses, extra = _table_misses(f"Word table {n_table}", rows, have[1] if have and have[0] == "t" else [])
            out += misses
            stray += extra
        else:
            miss = _differs(f"Word paragraph {i + 1}", have[1] if have and have[0] == "p" else "", clean(block.text))
            if miss:
                out.append(miss)
    for kind, value in found[len(pieces) :]:
        stray += [value] if kind == "p" else [t for row in value for t in row]  # type: ignore[union-attr]
    return out + _stray("Word", stray, content, 0)


# --- PowerPoint ---


def _shapes(slide) -> dict[str, object]:
    return {sh.name: sh for sh in slide.shapes}


def _pptx_chart(where: str, shape, chart: Chart) -> list[Miss]:
    plot = shape.chart.plots[0]
    categories, series = list(plot.categories), list(plot.series)[0]
    out = []
    for i, (name, num) in enumerate(zip(chart.categories, chart.series[0].values, strict=True)):
        label = categories[i] if i < len(categories) else None
        if miss := _differs(f"{where}, category {i + 1}", "" if label is None else str(label), name):
            out.append(miss)
        value = list(series.values)[i] if i < len(series.values) else None
        if num is None:
            if value is not None:
                out.append(Miss(f"{where}, {name}", str(value), "", "not in data"))
        elif miss := _num_miss(f"{where}, {name}", num, value):
            out.append(miss)
    return out


def _pptx_slide(n: int, spec: SlideSpec, slide) -> tuple[list[Miss], list[str]]:
    where, shapes, out, used = f"slide {n + 1}", _shapes(slide), [], set()

    def text(name: str, expected: str) -> None:
        used.add(name)
        shape = shapes.get(name)
        if miss := _differs(f"{where} {name}", shape.text_frame.text if shape is not None and shape.has_text_frame else "", expected):
            out.append(miss)

    if spec.kind == "title":
        text("slot:title", spec.headline)
        text("slot:subtitle", spec.subtitle)
        return out, _unused_text(slide, used)
    text("headline", spec.headline)
    if spec.kind == "bullets":
        used.add("slot:items")
        paragraphs = [p.text for p in shapes["slot:items"].text_frame.paragraphs] if "slot:items" in shapes else []
        for i, item in enumerate(spec.items):
            if miss := _differs(f"{where} item {i + 1}", paragraphs[i] if i < len(paragraphs) else "", item):
                out.append(miss)
        stray = paragraphs[len(spec.items) :]
    elif spec.kind == "table":
        used.add("slot:table")
        table = shapes.get("slot:table")
        found = [[c.text for c in row.cells] for row in table.table.rows] if table is not None and table.has_table else []
        misses, stray = _table_misses(f"{where} table", [list(spec.columns), *(list(r) for r in spec.rows)], found)
        out += misses
    else:
        used.add("slot:chart")
        chart = shapes.get("slot:chart")
        if chart is None or not chart.has_chart:
            out.append(Miss(f"{where} chart", "", spec.headline, "missing"))
        else:
            out += _pptx_chart(f"{where} chart", chart, spec.chart)
        stray = []
    return out, stray + _unused_text(slide, used)


def _unused_text(slide, used: set[str]) -> list[str]:
    return [sh.text_frame.text for sh in slide.shapes if sh.has_text_frame and sh.name not in used and sh.name != "headline"]


def _pptx(data: bytes, content: ReportContent) -> list[Miss]:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    specs, slides = slides_of(content), list(prs.slides)
    out: list[Miss] = []
    stray: list[str] = []
    for n, spec in enumerate(specs):
        if n >= len(slides):
            out.append(Miss(f"slide {n + 1}", "", spec.headline, "missing"))
            continue
        misses, extra = _pptx_slide(n, spec, slides[n])
        out += [*misses, *_stray_on_page("slide", extra, n + 1)]
    for slide in slides[len(specs) :]:
        stray += [sh.text_frame.text for sh in slide.shapes if sh.has_text_frame]
    return out + _stray("PowerPoint", stray, content, len(slides)) + _fit(content)


# --- PDF ---


def _pdf_pages(data: bytes) -> list[str]:
    import pymupdf

    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        return [_squash("\n".join(map(_logical, page.get_text().split("\n")))) for page in pdf]


class _Page:
    """One page's text without white space, read forward: a piece is searched after the previous one, and what is not a piece stays."""

    def __init__(self, text: str, number: str) -> None:
        self.text, self.number, self.at, self.rest = text, number, 0, []

    def take(self, piece: str) -> int | None:
        """The place of `piece` after the cursor, which moves behind it; the text skipped is kept as left over."""
        i = self.text.find(_squash(piece), self.at)
        if i < 0:
            return None
        self.rest.append(self.text[self.at : i])
        self.at = i + len(_squash(piece))
        return i

    def take_number(self, shown: str) -> bool:
        """`shown` as a whole number: what stands between it and its label may not end in a sign, digit or separator."""
        i = self.text.find(_squash(shown), self.at)
        between = self.text[self.at : i].removesuffix("...")  # a shortened label ends in an ellipsis
        return i >= 0 and between[-1:] not in tuple("-−.,0123456789") and self.take(shown) is not None

    def left_over(self) -> list[str]:
        return [*self.rest, self.text[self.at :]]


def _pdf_table(where: str, page: _Page, spec: SlideSpec) -> list[Miss]:
    out = []
    if page.take("".join(spec.columns)) is None:
        out.append(Miss(f"{where} table header", "", " ".join(spec.columns), "missing"))
    squashed = [[_squash(c) for c in row] for row in spec.rows]
    for r, row in enumerate(squashed):
        label = f"{where} table row {r + 1}"
        start = page.text.find(row[0], page.at) if row[0] else page.at
        if start < 0:
            out.append(Miss(label, "", " ".join(spec.rows[r]), "missing"))
            continue
        page.rest.append(page.text[page.at : start])
        body = start + len(row[0])
        nxt = next((j for j in (page.text.find(squashed[k][0], body) for k in range(r + 1, len(squashed)) if squashed[k][0]) if j >= 0), -1)
        expected = "".join(row[1:])
        after = squashed[r + 1][0] if r + 1 < len(squashed) else page.number
        if after and page.text.startswith(expected + after, body):  # the next row's name may also stand in this row's text
            page.at = body + len(expected)
            continue
        found = page.text[body:nxt] if nxt >= 0 else page.text[body : body + len(expected)]
        end = nxt if nxt >= 0 else body + len(expected)
        if found != expected:
            if nxt < 0:  # the last row: all of it up to the footer, so a longer wrong value is one miss
                found, end = page.text[body:].removesuffix(page.number), len(page.text) - len(page.number)
            out.append(Miss(label, found, expected, "different"))
        page.at = end
    return out


def _label_there(page: _Page, name: str) -> bool:
    """A long chart label may be wrapped or end in an ellipsis (chart_svg._label), so its beginning has to be there."""
    return any(page.take(name[:n]) is not None for n in range(len(name), min(len(name), 8) - 1, -1))


def _pdf_chart(where: str, page: _Page, chart: Chart) -> list[Miss]:
    out = []
    for name, num in zip(chart.categories, chart.series[0].values, strict=True):
        if not _label_there(page, name):
            out.append(Miss(f"{where} chart {name}", "", name, "missing"))
        elif num is not None and not page.take_number(display(num)):
            out.append(Miss(f"{where} chart {name}", "", display(num), "missing"))
    return out


def _pdf(data: bytes, content: ReportContent) -> list[Miss]:
    pages, out, stray = _pdf_pages(data), [], []
    for n, spec in enumerate(slides_of(content)):
        where = f"page {n + 1}"
        if n >= len(pages):
            out.append(Miss(where, "", spec.headline, "missing"))
            continue
        page = _Page(pages[n], str(n + 1))
        pieces = [spec.headline, spec.subtitle] if spec.kind == "title" else [spec.headline]
        pieces += list(spec.items)
        for piece in pieces:
            if piece and page.take(piece) is None:
                out.append(Miss(where, "", piece, "missing"))
        if spec.kind == "table":
            out += _pdf_table(where, page, spec)
        elif spec.kind == "chart":
            out += _pdf_chart(where, page, spec.chart)
        *between, end = page.left_over()
        out += _stray_on_page("page", [*between, end.removesuffix(page.number)], n + 1)  # the footer is the page number
    for text in pages[len(slides_of(content)) :]:
        stray.append(text)
    return out + _stray("PDF", stray, content, len(pages)) + _fit(content)


# --- the deck fits its slots ---


def _fit(content: ReportContent) -> list[Miss]:
    import asyncio

    from arp.reporting.browser import BrowserUnavailable, measure

    try:
        findings = asyncio.run(measure(deck_html(content)))
    except BrowserUnavailable:
        return []  # PowerPoint without a browser: the fit cannot be measured; a PDF has rendered, so it cannot get here
    return [Miss(f"slide {f.slide + 1}", f"{f.slot or 'slot'}: {f.message}", "", "cut off") for f in findings if f.rule in _FIT_RULES]


# --- the entry ---

_READERS = {"xlsx": _xlsx, "docx": _docx, "pptx": _pptx, "pdf": _pdf}


def check(data: bytes, fmt: str, content: ReportContent) -> list[Miss]:
    """Every figure of `content` against the finished file; an empty list releases it."""
    misses = [*_totals(content), *_READERS[fmt](data, content)]
    cut = {m.where.split()[-1] for m in misses if m.reason == "cut off"}  # "slide 3"
    # text that is not on a slide that is cut off is the same fault, said once
    return [m for m in misses if not (m.reason == "missing" and m.where.startswith("page ") and m.where.split()[1] in cut)]
