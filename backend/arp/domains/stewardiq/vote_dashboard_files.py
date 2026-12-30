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
import textwrap
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.drawing.image import Image as XlImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from PIL import Image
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
_CHAR, _CELL_SIDES = 0.068, 0.22  # inches: a character of 9 pt, and the space left and right of a cell's text
_SLIDE_TOP, _SLIDE_HEIGHT, _SLIDE_WIDTH = 1.5, 5.3, 12.1  # inches: what a slide leaves under the title and above the footnote
_READABLE = 1 / 200  # inches a pixel of a chart needs; the browser draws at twice the size, so 14 px become 10 pt
_GAP_PIXELS = 16  # the least there is between two rows or two boxes of a chart, more than between two lines of one text
_GAP, _ROW_HEIGHT, _LINE_HEIGHT = 0.3, 0.3, 0.15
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
    total_rows: int | None = None  # when `rows` holds only the first ones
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


def _scope_line(body: ExportBody) -> str:
    """Under the title of a file: the selection and today's date."""
    return " · ".join(x for x in (body.scope_text, datetime.now(UTC).date().isoformat()) if x)


def checked_png(widget: ExportWidget) -> tuple[bytes, tuple[int, int]] | None:
    """The decoded chart picture and its size in pixels."""
    if not widget.png:
        return None
    try:
        data = base64.b64decode(widget.png, validate=True)
        with Image.open(io.BytesIO(data)) as picture:
            if picture.format != "PNG":
                raise ValueError("not a PNG")
            width, height = picture.size
            too_large = max(width, height) > MAX_PICTURE_SIDE or width * height > MAX_PICTURE_PIXELS
            if not too_large:
                picture.load()  # a picture that ends early has a good header
    except (binascii.Error, ValueError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError(f"Widget '{widget.title}': the chart picture is not a PNG") from exc
    if too_large:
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


def _needed_widths(widget: ExportWidget, longest: int) -> list[float]:
    """The inches each column takes on one line, header included; text beyond `longest` characters is not counted."""
    lengths = [max([len(h), *(len(_text(row[j])) for row in widget.rows)]) for j, h in enumerate(widget.columns)]
    return [min(longest, n) * _CHAR + _CELL_SIDES for n in lengths]


def _column_widths(needed: list[float], total: float) -> list[float]:
    """Widths that add up to `total`: short columns get what they need, the long ones share the rest."""
    widths, left = [0.0] * len(needed), total
    for done, j in enumerate(sorted(range(len(needed)), key=needed.__getitem__)):
        widths[j] = min(needed[j], left / (len(needed) - done))
        left -= widths[j]
    return [w * total / sum(widths) for w in widths]


_PERCENT = re.compile(r"-?\d+(\.\d+)? ?%")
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
    if picture := checked_png(widget):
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


def _slide_rows(widget: ExportWidget, widths: list[float], cell_lines: int) -> tuple[list[list[str]], list[float]]:
    """The header and as many rows as a slide holds, with their heights in inches; a cell is cut after `cell_lines` lines."""
    fits = [max(4, int((w - _CELL_SIDES) / _CHAR)) for w in widths]  # characters on a line
    rows: list[list[str]] = []
    heights: list[float] = []
    for line in [widget.columns, *widget.rows]:
        texts = [" ".join(_text(v).split()) for v in line]
        texts = [t if len(t) <= n * cell_lines else t[: n * cell_lines - 1] + "…" for t, n in zip(texts, fits, strict=True)]
        lines = max(len(textwrap.wrap(t, n)) for t, n in zip(texts, fits, strict=True))
        height = _ROW_HEIGHT + _LINE_HEIGHT * max(0, lines - 1)
        if sum(heights) + height > _SLIDE_HEIGHT:
            break
        rows.append(texts)
        heights.append(height)
    return rows, heights


def _slide_pictures(data: bytes, size: tuple[int, int]) -> list[tuple[bytes, float]]:
    """A chart that has whole slides for itself, as one picture and its width in inches per slide: one that is more than a third too tall
    is cut, so that its text stays readable."""
    w, h = size
    scale = min(_SLIDE_WIDTH / w, max(_SLIDE_HEIGHT / h, _READABLE))
    room = int(_SLIDE_HEIGHT / scale)  # pixels a slide holds from top to bottom
    if h <= room * 4 / 3:
        return [(data, w * min(scale, _SLIDE_HEIGHT / h))]
    pictures, top = [], 0
    with Image.open(io.BytesIO(data)) as opened:
        picture = opened.convert("RGB")
    marks = picture.convert("L").point(lambda v: 0 if v > 245 else 1).tobytes()
    while top < h:
        end = min(top + room, h)
        if end < h:
            end = min(range(end - room // 3, end), key=lambda y: (marks.count(1, (y - _GAP_PIXELS) * w, y * w), -y)) - _GAP_PIXELS // 2
        out = io.BytesIO()
        picture.crop((0, top, w, end)).save(out, "PNG")
        pictures.append((out.getvalue(), w * scale))
        top = end
    return pictures


def _slides_of(widget: ExportWidget) -> list[tuple[bytes | None, float, list[float] | None, int]]:
    """Per slide the picture and its width, the widths of the table's columns, and the lines a cell may take. The table stands beside the
    chart, or on a slide of its own when it is too wide to be read there."""
    table_alone = (None, 0.0, _column_widths(_needed_widths(widget, longest=60), _SLIDE_WIDTH), 3)
    picture = checked_png(widget)
    if not picture:
        return [table_alone]
    data, (w, h) = picture
    needed = _needed_widths(widget, longest=24)
    for share in (6.4, 4.8):  # inches for the chart; a wider table leaves it less
        if sum(needed) <= _SLIDE_WIDTH - share - _GAP:
            width = min(share, _SLIDE_HEIGHT * w / h)  # both sides scale together: a tall chart is not squashed
            return [(data, width, _column_widths(needed, _SLIDE_WIDTH - width - _GAP), 1)]
    return [*((part, width, None, 0) for part, width in _slide_pictures(data, (w, h))), table_alone]


def to_pptx(body: ExportBody, *, title_slide: bool = True) -> bytes:
    """16:9, white: a title slide (dashboard only), then per widget its title, the chart picture left and the table right.
    A table too wide for that gets a slide of its own after the chart."""
    try:
        from pptx import Presentation
        from pptx.dml.color import RGBColor
        from pptx.util import Emu, Inches, Pt
    except ImportError as exc:
        raise NotConfigured(_PPTX_MISSING) from exc

    def write(paragraph, text: str, size, color: str, bold: bool = False) -> None:
        run = paragraph.add_run()
        run.text = ILLEGAL_CHARACTERS_RE.sub("", text)
        run.font.size, run.font.bold, run.font.color.rgb = size, bold, RGBColor.from_string(color)

    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
    blank = prs.slide_layouts[6]

    def textbox(slide, left, top, width, height, lines: list[tuple[str, Any, str, bool]]):
        frame = slide.shapes.add_textbox(left, top, width, height).text_frame
        frame.word_wrap = True
        for i, (text, size, color, bold) in enumerate(lines):
            write(frame.paragraphs[0] if i == 0 else frame.add_paragraph(), text, size, color, bold)

    def add_table(slide, widget: ExportWidget, widths: list[float], cell_lines: int) -> None:
        rows, heights = _slide_rows(widget, widths, cell_lines)
        left = Inches(0.6 + _SLIDE_WIDTH - sum(widths))
        table = slide.shapes.add_table(len(rows), len(widths), left, Inches(_SLIDE_TOP), Inches(sum(widths)), Inches(sum(heights))).table
        table.horz_banding = False
        for j, w in enumerate(widths):
            table.columns[j].width = Inches(w)
        for i, texts in enumerate(rows):
            table.rows[i].height = Inches(heights[i])
            for j, text in enumerate(texts):
                cell = table.cell(i, j)
                _pptx_border(cell)
                cell.fill.solid()
                cell.fill.fore_color.rgb = RGBColor.from_string(WASH if i == 0 else "FFFFFF")
                cell.text_frame.word_wrap = True
                # an empty cell would get the default 18 pt and a taller row
                write(cell.text_frame.paragraphs[0], text or "\u00a0", Pt(9), INK3 if i == 0 else INK, bold=i == 0)
        shown = len(rows) - 1
        total = widget.total_rows or len(widget.rows)
        if total > shown:
            textbox(slide, Inches(0.6), Inches(6.9), Inches(12.1), Inches(0.4), [(f"Showing the first {shown} of {total:,} rows.", Pt(10), INK3, False)])

    if title_slide:
        slide = prs.slides.add_slide(blank)
        textbox(slide, Inches(0.8), Inches(2.4), Inches(11.7), Inches(2.6),
                [(body.title, Pt(36), INK, True), (_scope_line(body), Pt(16), INK3, False)])  # fmt: skip
    for widget in body.widgets:
        for data, width, columns, cell_lines in _slides_of(widget):
            slide = prs.slides.add_slide(blank)
            lines = [(widget.title, Pt(24), INK, True), (widget.subtitle or "", Pt(12), INK3, False)]
            textbox(slide, Inches(0.6), Inches(0.35), Inches(12.1), Inches(0.9), lines)
            if data:
                slide.shapes.add_picture(io.BytesIO(data), Inches(0.6), Inches(_SLIDE_TOP), width=Inches(width))
            if columns:
                add_table(slide, widget, columns, cell_lines)
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def _docx_table(doc, widget: ExportWidget) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt, RGBColor

    cols = len(widget.columns)
    widths = [Inches(w) for w in _column_widths(_needed_widths(widget, longest=60), DOCX_TEXT_WIDTH)]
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
        row = table.rows[0] if i == 0 else table.add_row()
        # a row stays on one page, and every page starts with the header
        for tag in ("w:cantSplit", "w:tblHeader") if i == 0 else ("w:cantSplit",):
            row._tr.get_or_add_trPr().append(OxmlElement(tag))
        cells = row.cells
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
        doc.add_paragraph(_scope_line(body)).runs[0].font.size = Pt(10)
    for widget in body.widgets:
        above = [doc.add_heading(widget.title, level=2 if title_heading else 1)]
        if widget.subtitle:
            above.append(doc.add_paragraph(widget.subtitle))
            above[-1].runs[0].font.size = Pt(10)
        if picture := checked_png(widget):
            data, (w, h) = picture
            doc.add_picture(io.BytesIO(data), width=Inches(min(6.2, 7.8 * w / h)))  # a tall chart fits one page with its heading
        for paragraph in above:
            paragraph.paragraph_format.keep_with_next = True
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
        parts.append(f"<h1>{e(body.title)}</h1><p class=\"meta\">{e(_scope_line(body))}</p>")
    for widget in body.widgets:
        tag = "h2" if title_heading else "h1"
        parts.append(f"<section><{tag}>{e(widget.title)}</{tag}>")
        if widget.subtitle:
            parts.append(f"<p class=\"meta\">{e(widget.subtitle)}</p>")
        if picture := checked_png(widget):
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
