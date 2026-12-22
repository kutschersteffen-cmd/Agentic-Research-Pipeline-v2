"""One case study per A4 page in Word (spec engagement-case-studies, slice 2): a header, reason, goal and next step in the left
column, timeline and result in the right one, before and after below. A collection adds a cover and contents pages. A page
starts with a paragraph that has "page break before", so a full page is never followed by an empty one. The two columns are a
table without lines; the release check estimates whether a column fits."""

from __future__ import annotations

import io
from datetime import UTC, datetime

from docx import Document
from docx.enum.text import WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from arp.reporting.house_style import load_tokens
from arp.reporting.standard.one_page import BODY, CONTENTS_PER_PAGE, SMALL, Sheet, height_of, lines_of, slot_paragraphs

TITLE, SUBTITLE, VALUE = 18.0, 11.0, 18.0
PAGE_WIDTH, MARGIN = 595.0, 42.5  # points: A4 with 1.5 cm margins
TEXT_WIDTH = PAGE_WIDTH - 2 * MARGIN
COLUMN_WIDTH = TEXT_WIDTH / 2 - 12  # a column's text, after its padding
COLUMN_HEIGHT = 580.0  # what a column may take so that header, figure and closing line stay on the page
FIGURE_WIDTH, FIGURE_HEIGHT = TEXT_WIDTH / 3 - 12, 90.0
LEAD = 1.15  # line height of the text, a little under the 1.2 of the estimate
LEFT_SLOTS, RIGHT_SLOTS = ("reason", "goal", "next_step"), ("timeline", "result")


def _family(stack: str) -> str:
    return stack.split(",")[0].strip().strip("'\"")


def _rgb(color: str) -> RGBColor:
    return RGBColor.from_string(color.lstrip("#"))


def _shade(cell, color: str) -> None:
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:fill"), color.lstrip("#"))
    cell._tc.get_or_add_tcPr().append(shading)


def _paragraph(container, text: str, size: float, bold: bool, color: str, font: str, after: float = 3):
    p = container.add_paragraph()
    p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(0), Pt(after)
    p.paragraph_format.line_spacing_rule, p.paragraph_format.line_spacing = (
        WD_LINE_SPACING.EXACTLY,
        Pt(size * LEAD),
    )  # the same height in every program
    run = p.add_run(text)
    run.font.name, run.font.size, run.font.bold, run.font.color.rgb = font, Pt(size), bold, _rgb(color)
    run._element.rPr.rFonts.set(qn("w:eastAsia"), font)
    return p


def _empty(cell) -> None:
    cell.paragraphs[0]._element.getparent().remove(cell.paragraphs[0]._element)  # a cell starts with an empty paragraph


def _new_page(doc) -> None:
    """A paragraph of one point that starts the page; the page's first block may be a table, which has no page break of its own."""
    p = doc.add_paragraph()
    p.paragraph_format.page_break_before = True
    p.paragraph_format.space_before = p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing_rule, p.paragraph_format.line_spacing = WD_LINE_SPACING.EXACTLY, Pt(1)


def too_large(sheet: Sheet) -> list[str]:
    """The parts whose text needs more room than there is, estimated."""
    if sheet.kind != "case":
        return ["lines"] if len(sheet.lines) > CONTENTS_PER_PAGE else []
    slots, out = slot_paragraphs(sheet), []
    for names in (LEFT_SLOTS, RIGHT_SLOTS):
        if sum(height_of(slots[n], COLUMN_WIDTH, BODY) + 8 for n in names) > COLUMN_HEIGHT:
            out.append(names[0])
    out += ["title"] if lines_of(sheet.title, TEXT_WIDTH - 12, TITLE) > 1 else []
    out += ["subtitle"] if lines_of(sheet.subtitle, TEXT_WIDTH - 12, SUBTITLE) > 2 else []
    out += ["closing"] if lines_of(sheet.closing, TEXT_WIDTH, SMALL) > 2 else []
    for label, year, value, source in sheet.boxes():
        used = height_of([f"{label} {year}".strip()], FIGURE_WIDTH, SMALL) + height_of([value], FIGURE_WIDTH, VALUE)
        if used + height_of([source] if source else [], FIGURE_WIDTH, SMALL) > FIGURE_HEIGHT:
            out.append(label.lower())
    return out


def _case(doc, sheet: Sheet, font: str, c) -> None:
    head = doc.add_table(rows=1, cols=1)
    cell = head.cell(0, 0)
    _shade(cell, c.ink)
    _empty(cell)
    _paragraph(cell, sheet.title, TITLE, True, "#ffffff", font, after=2)
    _paragraph(cell, sheet.subtitle, SUBTITLE, False, "#ffffff", font, after=6)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    slots = slot_paragraphs(sheet)
    body = doc.add_table(rows=1, cols=2)
    for cell, names in zip(body.rows[0].cells, (LEFT_SLOTS, RIGHT_SLOTS), strict=True):
        _empty(cell)
        for name in names:
            heading, *rest = slots[name]
            _paragraph(cell, heading, BODY, True, c.accent, font, after=2)
            for text in rest:
                _paragraph(cell, text, BODY, False, c.ink, font)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    boxes = sheet.boxes()
    figure = doc.add_table(rows=1, cols=3)
    for i, cell in enumerate(figure.rows[0].cells):
        _empty(cell)
        if i < len(boxes):
            label, year, value, source = boxes[i]
            _paragraph(cell, f"{label} {year}".strip(), SMALL, True, c.ink_muted, font, after=1)
            _paragraph(cell, value, VALUE, True, c.ink, font, after=1)
            if source:
                _paragraph(cell, source, SMALL, False, c.ink_muted, font)
    _paragraph(doc, sheet.closing, SMALL, False, c.ink_muted, font)


def _listing(doc, sheet: Sheet, font: str, c) -> None:
    _paragraph(doc, sheet.title, 20, True, c.ink, font, after=2)
    _paragraph(doc, sheet.subtitle, 11, False, c.ink_muted, font, after=12)
    for line in sheet.lines:
        _paragraph(doc, line, 12, False, c.ink, font, after=4)


def render(sheets: list[Sheet], title: str, author: str = "ARP") -> bytes:
    tokens = load_tokens()
    c, font = tokens.colors("light"), _family(tokens.fonts.body)
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = section.top_margin = section.bottom_margin = Cm(1.5)
    for i, sheet in enumerate(sheets):
        if i:
            _new_page(doc)
        (_case if sheet.kind == "case" else _listing)(doc, sheet, font, c)
    props, now = doc.core_properties, datetime.now(UTC)
    props.title, props.author, props.last_modified_by, props.created, props.modified = title, author, author, now, now
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
