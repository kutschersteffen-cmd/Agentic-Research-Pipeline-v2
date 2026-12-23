"""Excel, PowerPoint, Word and PDF files of a voting dashboard or of one widget (spec voting-dashboards, slice D).

The browser draws each chart with the light tokens and sends its PNG with the rows of the table; this module only lays
them out: a white page, the chart colours of the screen, hairline tables. A dashboard export has a title page first, a
widget export has not. With `layout` `report` the sheets of the Excel file are made for reading: a title above the table,
fitted columns, percentages and dates as values."""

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
from openpyxl.utils import get_column_letter
from PIL import Image, UnidentifiedImageError
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from arp.core.csv_safe import csv_text
from arp.core.errors import NotConfigured
from arp.domains.stewardiq.vote_dashboards import MAX_WIDGETS, Name, clean

MAX_ROWS, MAX_COLUMNS = 1000, 12
XLSX_MAX_ROWS, XLSX_MAX_COLUMNS = 5000, 24  # a sheet scrolls; a page or a slide does not
MAX_BODY_BYTES = 25 * 1024 * 1024
MEDIA = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
}
# the light tokens of DESIGN.md (Schneeweiß): ink, ink 3 (table headers), hairline, header wash
INK, INK2, INK3, LINE, WASH = "071426", "455B6E", "526577", "E6E8EB", "F6F6F8"
_SLIDE_ROWS = 16  # 0.3 in a row under the title and above the footnote
MAX_PICTURE_PIXELS = 16_000_000
MAX_PICTURE_SIDE = 6000
_SHEET_RESERVED = {"history"}  # Excel keeps this sheet name
DOCX_TEXT_WIDTH = 6.6  # inches between the margins of an A4 page with 20 mm sides
_SHEET_FORBIDDEN = re.compile(r"[\[\]:*?/\\]")
_PPTX_MISSING = "PowerPoint export needs the reporting extra: pip install 'arp[reporting]'"
Cell = str | int | float | None
Text = Annotated[str, AfterValidator(clean)]


class ExportWidget(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Name
    subtitle: Annotated[Text, StringConstraints(max_length=500)] | None = None
    columns: Annotated[list[Annotated[Text, StringConstraints(max_length=100)]], Field(min_length=1, max_length=XLSX_MAX_COLUMNS)]
    rows: Annotated[list[list[Cell]], Field(max_length=XLSX_MAX_ROWS)]
    png: str | None = None  # base64

    @model_validator(mode="after")
    def _rows_fit_columns(self) -> ExportWidget:
        if any(len(row) != len(self.columns) for row in self.rows):
            raise ValueError("Every row needs one value per column")
        return self


class ExportBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Name
    scope_text: Annotated[Text, StringConstraints(max_length=500)] | None = None
    widgets: Annotated[list[ExportWidget], Field(min_length=1, max_length=MAX_WIDGETS)]
    layout: Literal["plain", "report"] = "plain"  # of the Excel file
    color: Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")] | None = None  # of the header of a report


def _png(widget: ExportWidget) -> tuple[bytes, tuple[int, int]] | None:
    """The decoded chart picture and its size in pixels."""
    if not widget.png:
        return None
    try:
        data = base64.b64decode(widget.png, validate=True)
        with Image.open(io.BytesIO(data)) as picture:
            if picture.format != "PNG":
                raise ValueError("not a PNG")
            width, height = picture.size
    except (binascii.Error, ValueError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ValueError(f"Widget '{widget.title}': the chart picture is not a PNG") from exc
    if max(width, height) > MAX_PICTURE_SIDE or width * height > MAX_PICTURE_PIXELS:
        raise ValueError(f"Widget '{widget.title}': the chart picture is larger than {MAX_PICTURE_SIDE} pixels a side")
    return data, (width, height)


def _text(value: Cell) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:,.2f}".rstrip("0").rstrip(".")
    if isinstance(value, int):
        return f"{value:,}"
    return clean(value)


def _cell(value: Cell) -> Cell:
    """A spreadsheet cell: text can start no formula."""
    return csv_text(clean(value)) if isinstance(value, str) else value


def _sheet_name(title: str, taken: set[str]) -> str:
    """At most 31 characters, none Excel forbids, no edge quote, not `History`, and unique whatever the case."""
    base = _SHEET_FORBIDDEN.sub("_", title).strip("'")[:31] or "Widget"
    if base.casefold() in _SHEET_RESERVED:
        base = f"{base[:29]} 1"
    used = {t.casefold() for t in taken}
    name, n = base, 1
    while name.casefold() in used:
        n += 1
        suffix = f" ({n})"
        name = base[: 31 - len(suffix)] + suffix
    return name


def _column_widths(widget: ExportWidget, total: float, longest: int = 24) -> list[float]:
    """Column widths that add up to `total` (inches), each in proportion to its longest text (header or cell, at most `longest` characters)."""
    need = [
        min(longest, max([len(h)] + [len(_text(r[j])) for r in widget.rows[:_SLIDE_ROWS * 4]])) + 2 for j, h in enumerate(widget.columns)
    ]
    scale = total / sum(need)
    return [n * scale for n in need]


_PERCENT = re.compile(r"-?\d+(\.\d+)?%")
_DAY = re.compile(r"\d{1,2} [A-Z][a-z]{2} \d{4}")
_SIGNED = re.compile(r"[+−]\d+(\.\d+)?")
_NUMBER_LIKE = re.compile(r"[+−-]?\d[\d,]*(\.\d+)?%?")


def _number_columns(widget: ExportWidget) -> list[bool]:
    """Which columns hold nothing but numbers and are right-aligned; the first one names the row."""

    def holds_numbers(j: int) -> bool:
        cells = [row[j] for row in widget.rows if row[j] not in (None, "")]
        return j > 0 and bool(cells) and all(not isinstance(v, str) or _NUMBER_LIKE.fullmatch(v) for v in cells)

    return [holds_numbers(j) for j in range(len(widget.columns))]


def _typed(value: Cell) -> tuple[Any, str]:
    """What a report cell holds, and its number format: `29.7%` and `24 Apr 2026` are values Excel can sort and compute with."""
    if isinstance(value, str):
        if _PERCENT.fullmatch(value):
            return round(float(value[:-1]) / 100, 6), "0.0%"
        if _SIGNED.fullmatch(value):
            return float(value.replace("−", "-")), "+0.0;-0.0;0.0"
        if _DAY.fullmatch(value):
            try:
                return datetime.strptime(value, "%d %b %Y").date(), "d mmm yyyy"
            except ValueError:
                pass  # looks like a day but is none
        return _cell(value), "General"
    return value, "#,##0.00" if isinstance(value, float) else "#,##0"


def _add_picture(sheet: Any, widget: ExportWidget, row: int, width: int | None = None) -> None:
    """The chart to the right of the table, one column apart. The browser draws at twice the size it is shown in."""
    if picture := _png(widget):
        data, (w, h) = picture
        image = XlImage(io.BytesIO(data))
        image.width = width or w // 2
        image.height = round(image.width * h / w)
        sheet.add_image(image, f"{get_column_letter(len(widget.columns) + 2)}{row}")


_REPORT_HEADER_ROW = 3
_WIDEST = 60  # characters; longer text wraps


def _report_sheet(sheet: Any, widget: ExportWidget, color: str) -> None:
    """The title in row 1, what it shows in row 2, the header in row 3; the chart to the right of the table."""
    edge = Border(bottom=Side(style="thin", color=LINE))
    sheet["A1"], sheet["A2"] = _cell(widget.title), _cell(widget.subtitle)
    sheet["A1"].font, sheet["A2"].font = Font(bold=True, size=14, color=INK), Font(color=INK3)
    numbers = _number_columns(widget)
    for j, name in enumerate(widget.columns, start=1):
        cell = sheet.cell(_REPORT_HEADER_ROW, j, _cell(name))
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor=color)
        cell.alignment = Alignment(horizontal="right" if numbers[j - 1] else "left", vertical="center")
    for i, row in enumerate(widget.rows, start=_REPORT_HEADER_ROW + 1):
        for j, value in enumerate(row, start=1):
            cell = sheet.cell(i, j)
            cell.value, cell.number_format = _typed(value)
            cell.font, cell.border = Font(color=INK), edge
            cell.alignment = Alignment(horizontal="right" if numbers[j - 1] else "left", vertical="top", wrap_text=True)
    for j, name in enumerate(widget.columns):
        longest = max([len(name), *(len(line) for row in widget.rows for line in _text(row[j]).split("\n"))])
        sheet.column_dimensions[get_column_letter(j + 1)].width = min(longest, _WIDEST) + 3
    sheet.freeze_panes = sheet.cell(_REPORT_HEADER_ROW + 1, 1)
    sheet.sheet_view.showGridLines = False
    _add_picture(sheet, widget, row=_REPORT_HEADER_ROW)


def _plain_sheet(sheet: Any, widget: ExportWidget) -> None:
    """The table from `A1`, the chart picture beside it."""
    edge = Border(bottom=Side(style="thin", color=LINE))
    sheet.append([_cell(c) for c in widget.columns])
    for cell in sheet[1]:
        cell.font, cell.fill, cell.border = Font(bold=True, color=INK3), PatternFill("solid", fgColor=WASH), edge
        cell.alignment = Alignment(horizontal="left" if cell.column == 1 else "right")
    for row in widget.rows:
        sheet.append([_cell(v) for v in row])
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.font, cell.border = Font(color=INK), edge
            if isinstance(cell.value, float):
                cell.number_format = "#,##0.00"
            elif isinstance(cell.value, int):
                cell.number_format = "#,##0"
    for i in range(len(widget.columns)):
        sheet.column_dimensions[get_column_letter(i + 1)].width = 30 if i == 0 else 16
    sheet.sheet_view.showGridLines = False
    _add_picture(sheet, widget, row=1, width=640)


def to_xlsx(body: ExportBody) -> bytes:
    """One sheet per widget."""
    book = Workbook()
    book.remove(book.active)
    for widget in body.widgets:
        sheet = book.create_sheet(_sheet_name(widget.title, set(book.sheetnames)))
        if body.layout == "report":
            _report_sheet(sheet, widget, (body.color or f"#{INK2}")[1:])
        else:
            _plain_sheet(sheet, widget)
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
            room = 4.8 if len(widget.columns) > 5 else 6.4  # a table of many columns needs the larger share of the slide
            fit = min(Inches(room) / w, Inches(5.4) / h)  # both sides scale together: a tall chart is not squashed
            slide.shapes.add_picture(io.BytesIO(data), Inches(0.6), Inches(1.5), width=round(w * fit), height=round(h * fit))
            left_table = Inches(0.9) + round(w * fit)
        shown = widget.rows[:_SLIDE_ROWS]
        cols = len(widget.columns)
        width = Inches(12.7) - left_table
        frame = slide.shapes.add_table(len(shown) + 1, cols, left_table, Inches(1.5), width, Inches(0.3) * (len(shown) + 1))
        table = frame.table
        table.horz_banding = False
        inches = _column_widths(widget, width / 914400)  # in proportion to what each column holds, so nothing wraps
        fits = [max(4, int((w - 0.2) / 0.065)) for w in inches]  # characters of 9 pt that fit a column
        for j in range(cols):
            table.columns[j].width = Inches(inches[j])
        for i, line in enumerate([widget.columns] + [[_text(v) for v in r] for r in shown]):
            table.rows[i].height = Inches(0.3)
            for j, text in enumerate(line):
                cell = table.cell(i, j)
                _pptx_border(cell)
                cell.fill.solid()
                cell.fill.fore_color.rgb = rgb(WASH if i == 0 else "FFFFFF")
                text = text or "\u00a0"  # an empty cell would get the default 18 pt and a taller row
                write(cell.text_frame.paragraphs[0], text if len(text) <= fits[j] else text[: fits[j] - 1] + "…", Pt(9), INK3 if i == 0 else INK, bold=i == 0)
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
    widths = [Inches(w) for w in _column_widths(widget, DOCX_TEXT_WIDTH)]  # in proportion to what each column holds
    table = doc.add_table(rows=1, cols=cols)
    table.autofit = False
    for j, column in enumerate(table.columns):
        column.width = widths[j]  # the grid, which LibreOffice reads, as well as each cell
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
            cell.width = widths[j]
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
    from docx.shared import Inches, Mm, Pt, RGBColor

    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)  # A4, like the PDF
    section.left_margin = section.right_margin = Mm(20)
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
            data, (w, h) = picture
            doc.add_picture(io.BytesIO(data), width=Inches(min(6.2, 9 * w / h)))  # a tall chart fits one page
        _docx_table(doc, widget)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


_CSS = f"""@page {{ size: A4; margin: 16mm; }}
body {{ font-family: Calibri, "Segoe UI", Arial, sans-serif; color: #{INK}; background: #fff; font-size: 10pt; }}
h1 {{ font-size: 22pt; margin: 0 0 2mm; }} h2 {{ font-size: 15pt; margin: 0 0 2mm; }}
p.meta {{ color: #{INK3}; margin: 0 0 6mm; }}
section {{ break-inside: avoid; margin-bottom: 9mm; }}
img {{ display: block; max-width: 100%; max-height: 105mm; margin: 3mm 0; }} img.tall {{ max-height: 235mm; }}
tr {{ break-inside: avoid; }} td.s {{ white-space: nowrap; }}
table {{ border-collapse: collapse; width: 100%; font-size: 9pt; }}
th {{ text-align: left; font-weight: 600; color: #{INK3}; background: #{WASH}; }}
th, td {{ padding: 1.2mm 2mm; border-bottom: 0.3pt solid #{LINE}; }}
td.n, th.n {{ text-align: right; }}"""


def _cell_class(is_number: bool, text: str = "") -> str:
    return ' class="n"' if is_number else ' class="s"' if _DAY.fullmatch(text) else ""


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
        if picture := _png(widget):
            _, (w, h) = picture
            tall = ' class="tall"' if h > w else ""
            parts.append(f"<img{tall} alt=\"{e(widget.title)}\" src=\"data:image/png;base64,{widget.png}\">")
        numbers = _number_columns(widget)
        header = "".join(f"<th{_cell_class(n)}>{e(c)}</th>" for n, c in zip(numbers, widget.columns, strict=True))
        parts.append(f"<table><thead><tr>{header}</tr></thead><tbody>")
        for row in widget.rows:
            parts.append("<tr>" + "".join(f"<td{_cell_class(n, _text(v))}>{e(_text(v))}</td>" for n, v in zip(numbers, row, strict=True)) + "</tr>")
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
    for widget in body.widgets:
        if len(widget.rows) > MAX_ROWS or len(widget.columns) > MAX_COLUMNS:
            raise ValueError(f"Widget '{widget.title}': a {fmt} file takes at most {MAX_ROWS:,} rows and {MAX_COLUMNS} columns")
    if fmt == "pptx":
        return to_pptx(body, title_slide=dashboard)
    if fmt == "docx":
        return to_docx(body, title_heading=dashboard)
    return to_pdf(body, title_heading=dashboard)
