"""One case study per A4 page in Word (spec engagement-case-studies, slice 2): a header, reason, goal and next step in the left
column, timeline and result in the right one, before and after below. A collection adds a cover and a contents page, each
page ending in a page break. The two columns are a table without lines; the release check estimates whether a column fits."""

from __future__ import annotations

import io

from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from arp.reporting.house_style import load_tokens
from arp.reporting.standard.one_page import BODY, SMALL, Sheet, slot_paragraphs

PAGE_WIDTH, PAGE_HEIGHT, MARGIN = 595.0, 842.0, 42.5  # points: A4 with 1.5 cm margins
COLUMN_WIDTH = (PAGE_WIDTH - 2 * MARGIN) / 2 - 12  # a column's text, after its padding
COLUMN_HEIGHT = 560.0  # what a column may take so that header, figure and closing line stay on the page
LEFT_SLOTS, RIGHT_SLOTS = ("reason", "goal", "next_step"), ("timeline", "result")


def _family(stack: str) -> str:
    return stack.split(",")[0].strip().strip("'\"")


def _rgb(color: str) -> RGBColor:
    return RGBColor.from_string(color.lstrip("#"))


def _shade(cell, color: str) -> None:
    props = cell._tc.get_or_add_tcPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:fill"), color.lstrip("#"))
    props.append(shading)


def _run(paragraph, text: str, size: float, bold: bool, color: str, font: str) -> None:
    run = paragraph.add_run(text)
    run.font.name, run.font.size, run.font.bold, run.font.color.rgb = font, Pt(size), bold, _rgb(color)
    run._element.rPr.rFonts.set(qn("w:eastAsia"), font)


def _paragraph(container, text: str, size: float, bold: bool, color: str, font: str, after: float = 3):
    p = container.add_paragraph()
    p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(0), Pt(after)
    _run(p, text, size, bold, color, font)
    return p


def _case(doc, sheet: Sheet, font: str, c) -> None:
    head = doc.add_table(rows=1, cols=1)
    cell = head.cell(0, 0)
    _shade(cell, c.ink)
    cell.paragraphs[0]._element.getparent().remove(cell.paragraphs[0]._element)
    _paragraph(cell, sheet.title, 20, True, "#ffffff", font, after=2)
    _paragraph(cell, sheet.subtitle, 11, False, "#ffffff", font, after=6)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    slots = slot_paragraphs(sheet)
    body = doc.add_table(rows=1, cols=2)
    for cell, names in zip(body.rows[0].cells, (LEFT_SLOTS, RIGHT_SLOTS), strict=True):
        cell.paragraphs[0]._element.getparent().remove(cell.paragraphs[0]._element)
        for name in names:
            heading, *rest = slots[name]
            _paragraph(cell, heading, BODY, True, c.accent, font, after=2)
            for text in rest:
                _paragraph(cell, text, BODY, False, c.ink, font)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    boxes = [
        ("Before", *sheet.figure[0]) if sheet.figure else None,
        ("After", *sheet.figure[1]) if len(sheet.figure) > 1 else None,
    ]
    figure = doc.add_table(rows=1, cols=3)
    for cell, box in zip(figure.rows[0].cells, [*boxes, ("Change", "", "")], strict=True):
        cell.paragraphs[0]._element.getparent().remove(cell.paragraphs[0]._element)
        if box is None or (box[0] == "Change" and not sheet.change):
            continue
        label, year, value, source = (*box, "")[:4] if box[0] != "Change" else ("Change", "", sheet.change, "")
        _paragraph(cell, f"{label} {year}".strip(), SMALL, True, c.ink_muted, font, after=1)
        _paragraph(cell, value, 18, True, c.ink, font, after=1)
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
        (_case if sheet.kind == "case" else _listing)(doc, sheet, font, c)
        if i < len(sheets) - 1:
            doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    doc.core_properties.title, doc.core_properties.author = title, author
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
