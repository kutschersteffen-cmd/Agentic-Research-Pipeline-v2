"""Excel, PowerPoint, Word and PDF files of a voting dashboard or of one widget (spec voting-dashboards, slice D).

The browser draws each chart with the light tokens and sends its PNG with the rows of the table; this module only lays
them out: a white page, the chart colours of the screen, hairline tables. A dashboard export has a title page first, a
widget export has not."""

from __future__ import annotations

import base64
import binascii
import html
import io
import re
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.drawing.image import Image as XlImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from arp.core.csv_safe import csv_text
from arp.core.errors import NotConfigured
from arp.domains.stewardiq.vote_dashboards import MAX_WIDGETS, Name

MAX_ROWS = 1000
MAX_BODY_BYTES = 25 * 1024 * 1024
MEDIA = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
}
# the light tokens of DESIGN.md (Schneeweiß): ink, ink 3 (table headers), hairline, header wash
INK, INK2, INK3, LINE, WASH = "071426", "455B6E", "526577", "E6E8EB", "F6F6F8"
_SLIDE_ROWS = 10
_SHEET_FORBIDDEN = re.compile(r"[\[\]:*?/\\]")
_PPTX_MISSING = "PowerPoint export needs the reporting extra: pip install 'arp[reporting]'"
Cell = str | int | float | None


class ExportWidget(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Name
    subtitle: Annotated[str, StringConstraints(max_length=500)] | None = None
    columns: Annotated[list[Annotated[str, StringConstraints(max_length=100)]], Field(min_length=1, max_length=12)]
    rows: Annotated[list[list[Cell]], Field(max_length=MAX_ROWS)]
    png: str | None = None  # base64


class ExportBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Name
    scope_text: Annotated[str, StringConstraints(max_length=500)] | None = None
    widgets: Annotated[list[ExportWidget], Field(min_length=1, max_length=MAX_WIDGETS)]


def _png(widget: ExportWidget) -> tuple[bytes, tuple[int, int]] | None:
    """The decoded chart picture and its size in pixels."""
    if not widget.png:
        return None
    try:
        data = base64.b64decode(widget.png, validate=True)
        with Image.open(io.BytesIO(data)) as picture:
            if picture.format != "PNG":
                raise ValueError("not a PNG")
            return data, picture.size
    except (binascii.Error, ValueError, UnidentifiedImageError) as exc:
        raise ValueError(f"Widget '{widget.title}': the chart picture is not a PNG") from exc


def _text(value: Cell) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:,.2f}".rstrip("0").rstrip(".")
    if isinstance(value, int):
        return f"{value:,}"
    return ILLEGAL_CHARACTERS_RE.sub("", value)


def _sheet_name(title: str, taken: set[str]) -> str:
    base = _SHEET_FORBIDDEN.sub("_", title)[:31]
    name, n = base, 1
    while name in taken:
        n += 1
        suffix = f" ({n})"
        name = base[: 31 - len(suffix)] + suffix
    return name


def to_xlsx(body: ExportBody) -> bytes:
    """One sheet per widget: the table from `A1`, the chart picture beside it."""
    book = Workbook()
    book.remove(book.active)
    edge = Border(bottom=Side(style="thin", color=LINE))
    for widget in body.widgets:
        sheet = book.create_sheet(_sheet_name(widget.title, set(book.sheetnames)))
        sheet.append(widget.columns)
        for cell in sheet[1]:
            cell.font, cell.fill, cell.border = Font(bold=True, color=INK3), PatternFill("solid", fgColor=WASH), edge
            cell.alignment = Alignment(horizontal="left" if cell.column == 1 else "right")
        for row in widget.rows:
            sheet.append([csv_text(ILLEGAL_CHARACTERS_RE.sub("", v)) if isinstance(v, str) else v for v in row])
        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                cell.font, cell.border = Font(color=INK), edge
                if isinstance(cell.value, float):
                    cell.number_format = "#,##0.00"
                elif isinstance(cell.value, int):
                    cell.number_format = "#,##0"
        for i in range(len(widget.columns)):
            sheet.column_dimensions[chr(65 + i)].width = 30 if i == 0 else 16
        sheet.sheet_view.showGridLines = False
        if picture := _png(widget):
            data, (w, h) = picture
            image = XlImage(io.BytesIO(data))
            image.width, image.height = 640, round(640 * h / w)
            sheet.add_image(image, f"{chr(65 + len(widget.columns) + 1)}1")
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _pptx_border(cell) -> None:
    from lxml import etree
    from pptx.oxml.ns import qn

    properties = cell._tc.get_or_add_tcPr()
    line = etree.SubElement(properties, qn("a:lnB"), w="6350")
    etree.SubElement(etree.SubElement(line, qn("a:solidFill")), qn("a:srgbClr"), val=LINE)


def to_pptx(body: ExportBody, *, title_slide: bool = True) -> bytes:
    """16:9, white: a title slide (dashboard only), then per widget its title, the chart picture left and the table right."""
    try:
        from pptx import Presentation
        from pptx.dml.color import RGBColor
        from pptx.util import Emu, Inches, Pt
    except ImportError as exc:
        raise NotConfigured(_PPTX_MISSING) from exc

    def rgb(hex_: str):
        return RGBColor.from_string(hex_)

    def write(paragraph, text: str, size, color: str, bold: bool = False) -> None:
        run = paragraph.add_run()
        run.text = ILLEGAL_CHARACTERS_RE.sub("", text)
        run.font.size, run.font.bold, run.font.color.rgb = size, bold, rgb(color)

    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
    blank = prs.slide_layouts[6]

    def textbox(slide, left, top, width, height, lines: list[tuple[str, Any, str, bool]]):
        frame = slide.shapes.add_textbox(left, top, width, height).text_frame
        frame.word_wrap = True
        for i, (text, size, color, bold) in enumerate(lines):
            write(frame.paragraphs[0] if i == 0 else frame.add_paragraph(), text, size, color, bold)

    if title_slide:
        slide = prs.slides.add_slide(blank)
        stamp = datetime.now(UTC).date().isoformat()
        textbox(slide, Inches(0.8), Inches(2.4), Inches(11.7), Inches(2.6),
                [(body.title, Pt(36), INK, True), (" · ".join(x for x in (body.scope_text, stamp) if x), Pt(16), INK3, False)])  # fmt: skip
    for widget in body.widgets:
        slide = prs.slides.add_slide(blank)
        lines = [(widget.title, Pt(24), INK, True)] + ([(widget.subtitle, Pt(12), INK3, False)] if widget.subtitle else [])
        textbox(slide, Inches(0.6), Inches(0.35), Inches(12.1), Inches(0.9), lines)
        picture = _png(widget)
        left_table = Inches(0.6)
        if picture:
            data, (w, h) = picture
            width = Inches(6.4)
            slide.shapes.add_picture(io.BytesIO(data), Inches(0.6), Inches(1.5), width=width, height=min(round(width * h / w), Inches(5.4)))
            left_table = Inches(7.3)
        shown = widget.rows[:_SLIDE_ROWS]
        cols = len(widget.columns)
        width = Inches(12.7) - left_table
        frame = slide.shapes.add_table(len(shown) + 1, cols, left_table, Inches(1.5), width, Inches(0.3) * (len(shown) + 1))
        table = frame.table
        table.horz_banding = False
        first = round(width * 0.28) if cols > 1 else width  # the first column holds the group names
        for j in range(cols):
            table.columns[j].width = first if j == 0 else round((width - first) / (cols - 1))
        for i, line in enumerate([widget.columns] + [[_text(v) for v in r] for r in shown]):
            table.rows[i].height = Inches(0.3)
            for j, text in enumerate(line):
                cell = table.cell(i, j)
                _pptx_border(cell)
                cell.fill.solid()
                cell.fill.fore_color.rgb = rgb(WASH if i == 0 else "FFFFFF")
                write(cell.text_frame.paragraphs[0], text if len(text) <= 24 else text[:23] + "…", Pt(9), INK3 if i == 0 else INK, bold=i == 0)
        if len(widget.rows) > _SLIDE_ROWS:
            textbox(slide, Inches(0.6), Inches(6.9), Inches(12.1), Inches(0.4), [(f"Showing the first {_SLIDE_ROWS} of {len(widget.rows)} rows.", Pt(10), INK3, False)])
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def _docx_table(doc, widget: ExportWidget) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt, RGBColor

    cols = len(widget.columns)
    first = Inches(2.0 if cols > 2 else 3.0)  # the first column holds the group names
    table = doc.add_table(rows=1, cols=cols)
    table.autofit = False
    properties = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "bottom", "insideH"):
        element = OxmlElement(f"w:{edge}")
        for key, value in (("val", "single"), ("sz", "4"), ("color", LINE)):
            element.set(qn(f"w:{key}"), value)
        borders.append(element)
    properties.append(borders)
    for i, line in enumerate([widget.columns] + [[_text(v) for v in r] for r in widget.rows]):
        cells = table.rows[0].cells if i == 0 else table.add_row().cells
        for j, (text, cell) in enumerate(zip(line, cells, strict=True)):
            cell.width = first if j == 0 else round((Inches(6.5) - first) / (cols - 1)) if cols > 1 else first
            run = cell.paragraphs[0].add_run(text)
            run.font.size, run.font.bold = Pt(9), i == 0
            run.font.color.rgb = RGBColor.from_string(INK3 if i == 0 else INK)
            if i == 0:
                shade = OxmlElement("w:shd")
                for key, value in (("val", "clear"), ("color", "auto"), ("fill", WASH)):
                    shade.set(qn(f"w:{key}"), value)
                cell._tc.get_or_add_tcPr().append(shade)


def to_docx(body: ExportBody, *, title_heading: bool = True) -> bytes:
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor

    doc = Document()
    for name in ("Heading 1", "Heading 2"):
        style = doc.styles[name]
        style.font.color.rgb = RGBColor.from_string(INK)
        style.font.name = "Calibri"
    if title_heading:
        doc.add_heading(body.title, level=1)
        stamp = datetime.now(UTC).date().isoformat()
        doc.add_paragraph(" · ".join(x for x in (body.scope_text, stamp) if x)).runs[0].font.size = Pt(10)
    for widget in body.widgets:
        doc.add_heading(widget.title, level=2 if title_heading else 1)
        if widget.subtitle:
            doc.add_paragraph(widget.subtitle).runs[0].font.size = Pt(10)
        if picture := _png(widget):
            doc.add_picture(io.BytesIO(picture[0]), width=Inches(6.2))
        _docx_table(doc, widget)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


_CSS = f"""@page {{ size: A4; margin: 16mm; }}
body {{ font-family: Calibri, "Segoe UI", Arial, sans-serif; color: #{INK}; background: #fff; font-size: 10pt; }}
h1 {{ font-size: 22pt; margin: 0 0 2mm; }} h2 {{ font-size: 15pt; margin: 0 0 2mm; }}
p.meta {{ color: #{INK3}; margin: 0 0 6mm; }}
section {{ break-inside: avoid; margin-bottom: 9mm; }}
img {{ display: block; max-width: 100%; max-height: 105mm; margin: 3mm 0; }}
table {{ border-collapse: collapse; width: 100%; font-size: 9pt; }}
th {{ text-align: left; font-weight: 600; color: #{INK3}; background: #{WASH}; }}
th, td {{ padding: 1.2mm 2mm; border-bottom: 0.3pt solid #{LINE}; }}
td.n, th.n {{ text-align: right; }}"""


def _align(column: int) -> str:
    return ' class="n"' if column else ""  # numbers are right-aligned


def to_pdf_html(body: ExportBody, *, title_heading: bool = True) -> str:
    e = html.escape
    parts = ["<!doctype html><html><head><meta charset=\"utf-8\"><title>", e(body.title), f"</title><style>{_CSS}</style></head><body>"]
    if title_heading:
        stamp = datetime.now(UTC).date().isoformat()
        parts.append(f"<h1>{e(body.title)}</h1><p class=\"meta\">{e(' · '.join(x for x in (body.scope_text, stamp) if x))}</p>")
    for widget in body.widgets:
        tag = "h2" if title_heading else "h1"
        parts.append(f"<section><{tag}>{e(widget.title)}</{tag}>")
        if widget.subtitle:
            parts.append(f"<p class=\"meta\">{e(widget.subtitle)}</p>")
        if _png(widget):
            parts.append(f"<img alt=\"{e(widget.title)}\" src=\"data:image/png;base64,{widget.png}\">")
        header = "".join(f"<th{_align(i)}>{e(c)}</th>" for i, c in enumerate(widget.columns))
        parts.append(f"<table><thead><tr>{header}</tr></thead><tbody>")
        for row in widget.rows:
            parts.append("<tr>" + "".join(f"<td{_align(i)}>{e(_text(v))}</td>" for i, v in enumerate(row)) + "</tr>")
        parts.append("</tbody></table></section>")
    parts.append("</body></html>")
    return "".join(parts)


def to_pdf(body: ExportBody, *, title_heading: bool = True) -> bytes:
    from arp.reporting.browser import print_a4_pdf

    return print_a4_pdf(to_pdf_html(body, title_heading=title_heading))


def render(body: ExportBody, fmt: Literal["xlsx", "pptx", "docx", "pdf"]) -> bytes:
    """A dashboard export has a title page, slide or heading first; a body of one widget (a widget export) has not."""
    dashboard = len(body.widgets) > 1
    if fmt == "xlsx":
        return to_xlsx(body)
    if fmt == "pptx":
        return to_pptx(body, title_slide=dashboard)
    if fmt == "docx":
        return to_docx(body, title_heading=dashboard)
    return to_pdf(body, title_heading=dashboard)
