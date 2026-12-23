"""The fact sheet as one A4 page (PDF, Word) or one slide (spec company-page, slice 4), and its release check: the finished
file is read back, and its whole text must be the text of the `Page` it was made from, on one page, with nothing cut off."""

from __future__ import annotations

import io
from collections.abc import Sequence
from datetime import UTC, datetime
from html import escape
from textwrap import wrap

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm
from docx.shared import Pt as DocxPt
from pptx import Presentation
from pptx.enum.text import PP_ALIGN
from pptx.util import Pt

from arp.reporting.browser import overflowing_slots, print_a4_pdf
from arp.reporting.house_style import load_tokens
from arp.reporting.standard.content import ReportContent
from arp.reporting.standard.fact_sheet import Block, Page, page_of
from arp.reporting.standard.one_page import CHAR_WIDTH
from arp.reporting.standard.one_page_docx import _empty, _paragraph
from arp.reporting.standard.one_page_pptx import _family, _rgb, _text
from arp.reporting.standard.release_check import Miss, _logical, _squash

Columns = tuple[tuple[Block, ...], ...]
_SHORT = 8  # characters of a count or a weight


def _tall(page: Page) -> Columns:
    return (*page.about, *page.breakdowns, *page.financials, *page.notes), page.facts


def _wide(page: Page) -> Columns:
    """A slide is low, so a third breakdown goes under the financials and the facts take two columns."""
    first = [b for b in page.facts if b.heading in ("At a glance", "Stewardship")]
    rest = [b for b in page.facts if b not in first]
    return page.breakdowns[:2], (*page.financials, *page.breakdowns[2:]), (*page.about, *first), (*rest, *page.notes)


def _shares(block: Block) -> list[float]:
    """The width of each table column: the first takes what the others leave."""
    n = len(block.rows[0])
    if n == 2 and max(len(r[1]) for r in block.rows) > _SHORT:
        return [0.42, 0.58]
    other = {2: 0.25, 3: 0.27}.get(n, 0.74 / (n - 1))
    return [1 - other * (n - 1), *[other] * (n - 1)]


# ---- PDF -----------------------------------------------------------------------------------------------------------------

_CSS = """
@page { size: A4; margin: 0 }
* { box-sizing: border-box }
body { margin: 0; font-family: %(font)s; color: %(ink)s; font-size: 8.5pt; line-height: 1.25 }
.page { width: 210mm; height: 297mm; padding: 12mm; position: relative; overflow: hidden }
h1 { margin: 0; font-size: 18pt; line-height: 1.2; font-weight: 600 } h2 { margin: 0 0 1mm; font-size: 9.5pt; font-weight: 600 }
p { margin: 0 } small, .muted, th { color: %(muted)s; font-weight: 400 }
.figures { display: grid; grid-template-columns: repeat(6, 1fr); gap: 3mm; margin: 4mm 0 5mm; padding: 3mm 0; border: solid %(line)s; border-width: .3mm 0 }
.figures b { display: block; font-size: 12pt; font-weight: 500; white-space: nowrap } .figures small { display: block; font-size: 7pt }
.columns { display: grid; grid-template-columns: 116mm 62mm; gap: 8mm; height: 222mm; overflow: hidden }
.block + .block { margin-top: 3.5mm }
table { width: 100%%; border-collapse: collapse; table-layout: fixed }
td, th { padding: .5mm 0; border-bottom: .2mm solid %(line)s; text-align: right; overflow-wrap: anywhere }
:is(td, th):first-child { text-align: left }
h2, p, tr, .figures { position: relative } /* all of them, so that the file holds the text in reading order */
i { position: absolute; left: 0; bottom: 0; height: .5mm; background: %(accent)s }
.closing { position: absolute; left: 12mm; right: 12mm; bottom: 8mm; font-size: 7pt }
"""


def _html_row(cells: Sequence[str], tag: str = "td", bar: float | None = None) -> str:
    """`bar`: the percentage of the row's width that is underlined."""
    first, *rest = (escape(c) for c in cells)
    line = "" if bar is None else f'<i style="width:{bar:.1f}%"></i>'
    return f"<tr><{tag}>{first}{line}</{tag}>{''.join(f'<{tag}>{c}</{tag}>' for c in rest)}</tr>"


def _html_block(block: Block) -> str:
    out = f"<h2>{escape(block.heading)}</h2>" + "".join(f"<p>{escape(line)}</p>" for line in block.lines)
    if block.rows:
        widths = "".join(f'<col style="width:{w:.1%}">' for w in _shares(block))
        rows = []
        for i, row in enumerate(block.rows):
            bar = min(100.0, max(0.0, block.shares[i])) if block.shares else None
            rows.append(_html_row(row, bar=bar))
        out += f"<table><colgroup>{widths}</colgroup>{_html_row(block.columns, 'th') if block.columns else ''}{''.join(rows)}</table>"
    return f'<div class="block">{out}</div>'


def _html(page: Page) -> str:
    tokens = load_tokens()
    c = tokens.colors("light")
    css = _CSS % {"font": tokens.fonts.body, "ink": c.ink, "muted": c.ink_muted, "line": c.neutral, "accent": c.accent}
    figures = "".join(f"<div><small>{escape(label)}</small><b>{escape(value)}</b><small>{escape(note)}</small></div>" for label, value, note in page.figures)
    columns = "".join(f'<div>{"".join(_html_block(b) for b in col)}</div>' for col in _tall(page))
    return (
        f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{css}</style></head><body><div class='page' data-slot='page'>"
        f"<h1>{escape(page.title)}</h1><p class='muted'>{escape(page.subtitle)}</p>"
        f"{f'<div class=figures>{figures}</div>' if figures else ''}"
        f"<div class='columns' data-slot='columns'>{columns}</div><p class='closing muted'>{escape(page.closing)}</p></div></body></html>"
    )


def _pdf(page: Page) -> bytes:
    import pymupdf

    with pymupdf.open(stream=print_a4_pdf(_html(page)), filetype="pdf") as pdf:
        pdf.set_metadata({"title": page.title, "author": "ARP", "creator": "ARP", "producer": "ARP"})
        return pdf.tobytes()


# ---- Word ----------------------------------------------------------------------------------------------------------------

_SIZE, _ROW, _LINE = 8.5, 12.5, 10.7  # points: the text, a table row and a line of running text
_A4_WIDTH, _A4_COLUMNS, _A4_HEIGHT = 510.0, (320.0, 20.0, 170.0), 640.0


def _fixed(table, widths: Sequence[float]) -> None:
    """The columns as wide as given, in points, and cells without padding."""
    table.autofit = False
    margins = OxmlElement("w:tblCellMar")
    for side in ("left", "right"):
        margin = OxmlElement(f"w:{side}")
        margin.set(qn("w:w"), "0")
        margin.set(qn("w:type"), "dxa")
        margins.append(margin)
    table._tbl.tblPr.append(margins)
    for column, width in zip(table.columns, widths, strict=True):
        column.width = DocxPt(width)
        for cell in column.cells:
            cell.width = DocxPt(width)


def _word_table(cell, block: Block, width: float, font: str, c) -> None:
    rows = [*([block.columns] if block.columns else []), *block.rows]
    table = cell.add_table(rows=len(rows), cols=len(rows[0]))
    _fixed(table, [width * share for share in _shares(block)])
    for i, row in enumerate(rows):
        for j, text in enumerate(row):
            target = table.cell(i, j)
            _empty(target)
            color = c.ink_muted if block.columns and i == 0 else c.ink
            _paragraph(target, text, _SIZE, False, color, font, after=2).alignment = WD_ALIGN_PARAGRAPH.RIGHT if j else WD_ALIGN_PARAGRAPH.LEFT


def _empty_line(paragraph) -> None:
    paragraph.paragraph_format.space_after = DocxPt(0)
    paragraph.paragraph_format.line_spacing_rule, paragraph.paragraph_format.line_spacing = WD_LINE_SPACING.EXACTLY, DocxPt(8)


def _docx(page: Page) -> bytes:
    tokens = load_tokens()
    c, font = tokens.colors("light"), _family(tokens.fonts.body)
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = section.top_margin = section.bottom_margin = Cm(1.5)
    _paragraph(doc, page.title, 18, True, c.ink, font, after=2)
    _paragraph(doc, page.subtitle, 9, False, c.ink_muted, font, after=8)
    if page.figures:
        strip = doc.add_table(rows=1, cols=len(page.figures))
        _fixed(strip, [_A4_WIDTH / len(page.figures)] * len(page.figures))
        for cell, (label, value, note) in zip(strip.rows[0].cells, page.figures, strict=True):
            _empty(cell)
            _paragraph(cell, label, 7, False, c.ink_muted, font, after=1)
            _paragraph(cell, value, 11, True, c.ink, font, after=1)
            _paragraph(cell, note, 7, False, c.ink_muted, font, after=8)
    body = doc.add_table(rows=1, cols=3)  # the middle column is the gap
    _fixed(body, _A4_COLUMNS)
    left, _, right = body.rows[0].cells
    for cell, blocks, width in zip((left, right), _tall(page), _A4_COLUMNS[::2], strict=True):
        _empty(cell)
        for block in blocks:
            _paragraph(cell, block.heading, 9.5, True, c.ink, font)
            for line in block.lines:
                _paragraph(cell, line, _SIZE, False, c.ink, font)
            if block.rows:
                _word_table(cell, block, width, font, c)
            else:
                cell.add_paragraph()
            _empty_line(cell.paragraphs[-1])  # python-docx ends a nested table with a paragraph
        if not blocks:
            _paragraph(cell, "", _SIZE, False, c.ink, font)
    _paragraph(doc, page.closing, 7, False, c.ink_muted, font, after=0)
    _properties(doc.core_properties, page.title)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


# ---- PowerPoint ----------------------------------------------------------------------------------------------------------

_SLIDE = (960.0, 540.0)
_SLIDE_COLUMNS, _TOP, _BOTTOM = ((28.0, 232.0), (276.0, 296.0), (588.0, 172.0), (776.0, 156.0)), 112.0, 518.0


def _slide_table(slide, block: Block, x: float, y: float, width: float, font: str, c) -> None:
    rows = [*([block.columns] if block.columns else []), *block.rows]
    shape = slide.shapes.add_table(len(rows), len(rows[0]), Pt(x), Pt(y), Pt(width), Pt(_ROW * len(rows)))
    table = shape.table
    table.first_row = table.horz_banding = False
    for col, share in zip(table.columns, _shares(block), strict=True):
        col.width = Pt(width * share)
    for i, row in enumerate(rows):
        table.rows[i].height = Pt(_ROW)
        for j, text in enumerate(row):
            cell = table.cell(i, j)
            cell.fill.background()
            cell.margin_left = cell.margin_right = cell.margin_top = cell.margin_bottom = 0
            para = cell.text_frame.paragraphs[0]
            para.alignment = PP_ALIGN.RIGHT if j else PP_ALIGN.LEFT
            run = para.add_run()
            run.text = text
            run.font.name, run.font.size, run.font.color.rgb = font, Pt(_SIZE), _rgb(c.ink_muted if block.columns and i == 0 else c.ink)


def _pptx(page: Page) -> bytes:
    tokens = load_tokens()
    c, font = tokens.colors("light"), _family(tokens.fonts.body)
    prs = Presentation()
    prs.slide_width, prs.slide_height = Pt(_SLIDE[0]), Pt(_SLIDE[1])
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _text(slide, "title", (28, 14, 904, 28), [(page.title, 20, True, c.ink)], font)
    _text(slide, "subtitle", (28, 42, 904, 14), [(page.subtitle, 9, False, c.ink_muted)], font)
    for i, (label, value, note) in enumerate(page.figures):
        _text(slide, f"figure {i + 1}", (28 + i * 151, 62, 148, 46), [(label, 7.5, False, c.ink_muted), (value, 13, True, c.ink), (note, 7.5, False, c.ink_muted)], font)
    for blocks, (x, width) in zip(_wide(page), _SLIDE_COLUMNS, strict=True):
        y = _TOP
        for block in blocks:
            _text(slide, block.heading, (x, y, width, 14), [(block.heading, 9.5, True, c.ink)], font)
            if block.lines:
                _text(slide, f"{block.heading} text", (x, y + 15, width, _height(block, width) - 24), [(line, _SIZE, False, c.ink) for line in block.lines], font)
            if block.rows:
                _slide_table(slide, block, x, y + 15, width, font, c)
            y += _height(block, width)
    _text(slide, "closing", (28, 522, 904, 12), [(page.closing, 7.5, False, c.ink_muted)], font)
    _properties(prs.core_properties, page.title)
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def _properties(core, title: str) -> None:
    now = datetime.now(UTC)
    core.title, core.author, core.last_modified_by, core.created, core.modified = title, "ARP", "ARP", now, now


def _lines(text: str, width: float) -> int:
    """The lines of a text that wraps between words, at most."""
    return max(1, len(wrap(text, max(1, int(width / (CHAR_WIDTH * _SIZE))))))


def _height(block: Block, width: float) -> float:
    """What a block takes in Word and PowerPoint, in points: its heading, its lines, its rows and the space after it."""
    rows = [*([block.columns] if block.columns else []), *block.rows]
    lines = sum(_lines(line, width) for line in block.lines)
    deep = sum(max(_lines(t, width * s) for t, s in zip(r, _shares(block), strict=True)) for r in rows)
    return 15 + lines * _LINE + deep * _ROW + 9


# ---- release check ---------------------------------------------------------------------------------------------------------

_WRITERS = {"pdf": (_pdf, _tall), "docx": (_docx, _tall), "pptx": (_pptx, _wide)}


def render(fmt: str, content: ReportContent) -> bytes:
    """Call from a worker thread: the PDF runs its own event loop."""
    return _WRITERS[fmt][0](page_of(content))


def _read(data: bytes, fmt: str) -> list[str]:
    """The text of each page of the file."""
    if fmt == "pdf":
        import pymupdf

        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            return ["\n".join(map(_logical, page.get_text().split("\n"))) for page in pdf]
    if fmt == "docx":
        return ["\n".join(t.text or "" for t in Document(io.BytesIO(data)).element.body.iter() if t.tag.endswith("}t"))]
    return ["\n".join(t.text or "" for s in slide.shapes for t in s._element.iter() if t.tag.endswith("}t")) for slide in Presentation(io.BytesIO(data)).slides]


def _too_tall(page: Page, fmt: str) -> bool:
    if fmt == "pdf":
        return bool(overflowing_slots(_html(page)))
    if fmt == "docx":
        return any(sum(_height(b, w) for b in col) > _A4_HEIGHT for col, w in zip(_tall(page), _A4_COLUMNS[::2], strict=True))
    return any(sum(_height(b, w) for b in col) > _BOTTOM - _TOP for col, (_, w) in zip(_wide(page), _SLIDE_COLUMNS, strict=True))


def check(data: bytes, fmt: str, content: ReportContent) -> list[Miss]:
    page, pages = page_of(content), _read(data, fmt)
    if len(pages) != 1:
        return [Miss("file", f"{len(pages)} pages", "1 page", "different")]
    found, expected = _squash(pages[0]), _squash("".join(page.drawn(_WRITERS[fmt][1](page))))
    misses = [Miss("page", "", "", "cut off")] if _too_tall(page, fmt) else []
    if found != expected:
        i = next((k for k, (a, b) in enumerate(zip(found, expected, strict=False)) if a != b), min(len(found), len(expected)))
        misses.append(Miss("page", found[i : i + 40], expected[i : i + 40], "different"))
    return misses
