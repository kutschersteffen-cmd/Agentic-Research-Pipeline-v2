"""The voting record of each company in the files of an answer about votes: what the Proxy Desk shows about it. The browser draws the charts
(`AnswerVotesFile.tsx`) and sends each as a PNG with the rows of its table; this module only lays them out."""
from __future__ import annotations

import base64
import binascii
import html
import io
import re
from typing import Annotated, Any

from openpyxl.drawing.image import Image as XlImage
from openpyxl.utils import get_column_letter
from PIL import Image, UnidentifiedImageError
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator

MOST_COMPANIES = 10
_MOST_PIXELS, _MOST_SIDE = 16_000_000, 6000
_PAPER_COLUMNS = 5
_PERCENT = re.compile(r"-?\d+(?:[.,]\d+)? ?%")


def _checked_png(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        with Image.open(io.BytesIO(base64.b64decode(value, validate=True))) as picture:
            width, height = picture.size
            if picture.format != "PNG" or max(width, height) > _MOST_SIDE or width * height > _MOST_PIXELS:
                raise ValueError("wrong format or size")
    except (binascii.Error, ValueError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ValueError("The chart picture is not a PNG of a usual size") from exc
    return value


class RecordSheet(BaseModel):
    """One widget: its chart and the rows behind it."""

    model_config = ConfigDict(extra="forbid")
    title: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    subtitle: Annotated[str, StringConstraints(max_length=500)] = ""
    columns: Annotated[list[Annotated[str, StringConstraints(max_length=100)]], Field(min_length=1, max_length=24)]
    rows: Annotated[list[list[str | int | float | None]], Field(max_length=1000)]
    png: Annotated[str | None, AfterValidator(_checked_png)] = None
    wide: bool = False  # it needs the whole width, and its table stands in the files on paper too

    @model_validator(mode="after")
    def _rows_fit_columns(self) -> RecordSheet:
        if any(len(row) != len(self.columns) for row in self.rows):
            raise ValueError("Every row needs one value per column")
        return self

    def picture(self) -> io.BytesIO | None:
        return io.BytesIO(base64.b64decode(self.png)) if self.png else None

    def cells(self) -> list[list[str]]:
        """The table on paper: when, what, how and why in short. The published reasons are long; Excel has them."""
        return [self.columns[:_PAPER_COLUMNS], *([("" if v is None else str(v)) for v in row[:_PAPER_COLUMNS]] for row in self.rows)]


class CompanyRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    company: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    lead: Annotated[str, StringConstraints(max_length=1000)] = ""
    sheets: Annotated[list[RecordSheet], Field(max_length=12)]


def records_of(payload: dict[str, Any]) -> list[CompanyRecord]:
    return [CompanyRecord.model_validate(r) for r in payload.get("records") or []]


def _pairs(record: CompanyRecord) -> list[list[RecordSheet]]:
    """The charts that share a line, two and two."""
    small = [s for s in record.sheets if not s.wide and s.png]
    return [small[i:i + 2] for i in range(0, len(small), 2)]


def as_html(payload: dict[str, Any], cells_html) -> str:
    """For the PDF page: every company on a new page, the wide chart with its table, then the others two on a line."""
    def figure(sheet: RecordSheet, tag: str) -> str:
        image = f'<img src="data:image/png;base64,{sheet.png}" alt="{html.escape(sheet.title)}">' if sheet.png else ""
        return f"<{tag}><h3>{html.escape(sheet.title)}</h3><p class=\"note\">{html.escape(sheet.subtitle)}</p>{image}</{tag}>"

    parts = []
    for record in records_of(payload):
        parts.append(f'<h2 class="company">{html.escape(record.company)}</h2><p>{html.escape(record.lead)}</p>')
        parts += [figure(s, "div") for s in record.sheets if s.wide]
        parts += ['<div class="pair">' + "".join(figure(s, "section") for s in pair) + "</div>" for pair in _pairs(record)]
        parts += [cells_html(s.cells(), html.escape) for s in record.sheets if s.wide and s.rows]
    return "".join(parts)


def add_to_docx(doc, payload: dict[str, Any], heading, cells) -> None:
    """The same for Word; `heading` and `cells` write a section title and a table in the look of the file."""
    from docx.shared import Inches, Pt

    from arp.agent.file_style import INK, INK_2, rgb

    def line(place, text: str, size: float, color: str, *, bold: bool = False) -> None:
        from docx.shared import RGBColor

        run = place.add_run(text)
        run.bold, run.font.size, run.font.color.rgb = bold, Pt(size), RGBColor.from_string(rgb(color))
        place.paragraph_format.space_after, place.paragraph_format.keep_with_next = Pt(3), True

    def figure(place, sheet: RecordSheet, width: float) -> None:
        line(place.paragraphs[0] if hasattr(place, "paragraphs") and place is not doc else place.add_paragraph(), sheet.title, 10.5, INK, bold=True)
        line(place.add_paragraph(), sheet.subtitle, 8.5, INK_2)
        if picture := sheet.picture():
            w, h = Image.open(picture).size
            picture.seek(0)
            place.add_paragraph().add_run().add_picture(picture, width=Inches(min(width, 7.4 * w / h)))

    for record in records_of(payload):
        heading(record.company).paragraph_format.page_break_before = True
        line(doc.add_paragraph(), record.lead, 10, INK)
        for sheet in (s for s in record.sheets if s.wide):
            figure(doc, sheet, 6.9)
        for pair in _pairs(record):
            grid = doc.add_table(rows=1, cols=2)
            for cell, sheet in zip(grid.rows[0].cells, pair, strict=False):
                figure(cell, sheet, 3.3)
        for sheet in (s for s in record.sheets if s.wide and s.rows):
            doc.add_paragraph()
            cells(sheet.cells())


def _value(value: Any) -> tuple[Any, str]:
    """A percentage as a number Excel can compute with."""
    if isinstance(value, str) and _PERCENT.fullmatch(value):
        return round(float(value.rstrip("% ").replace(",", ".")) / 100, 6), "0.0%"
    return value, "General"


def add_to_workbook(payload: dict[str, Any], add_sheet) -> None:
    """One sheet per chart: every row, with the chart to the right."""
    records = records_of(payload)
    if records:
        add_sheet("Proxy Desk", ["Proxy Desk", ""], [[r.company, r.lead] for r in records])
    for record in records:
        for sheet in record.sheets:
            short = record.company.split(" ")[0]
            ws = add_sheet(f"{short}, {sheet.title}", sheet.columns, sheet.rows)
            for line in ws.iter_rows(min_row=2):
                for cell in line:
                    value, form = _value(cell.value)
                    if form != "General":
                        cell.value, cell.number_format = value, form
            if picture := sheet.picture():
                image = XlImage(picture)
                image.width, image.height = image.width // 2, image.height // 2  # the browser draws at twice the size
                ws.add_image(image, f"{get_column_letter(len(sheet.columns) + 2)}2")


def add_to_slides(payload: dict[str, Any], new_slide, write) -> None:
    """Per company one slide with the wide chart and one with the others, four at most."""
    from pptx.util import Inches, Pt

    from arp.agent.file_style import INK_2

    def text(slide, words: str, left: float, top: float, width: float, *, bold: bool = False) -> None:
        frame = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(0.35)).text_frame
        frame.word_wrap, frame.margin_left = True, 0
        write(frame.paragraphs[0], words, Pt(12), bold=bold, **({} if bold else {"color": INK_2}))

    def picture(slide, sheet: RecordSheet, box: tuple[float, float, float, float]) -> None:
        data = sheet.picture()
        w, h = Image.open(data).size
        data.seek(0)
        left, top, width, height = box
        scale = min(width / w, height / h)
        slide.shapes.add_picture(data, Inches(left), Inches(top), width=Inches(w * scale))

    for record in records_of(payload):
        for sheet in (s for s in record.sheets if s.wide and s.png):
            slide = new_slide(f"{record.company}: {sheet.title}")
            text(slide, record.lead, 0.6, 1.4, 12.1)
            picture(slide, sheet, (0.6, 2.05, 12.1, 5.2))
        small = [s for pair in _pairs(record) for s in pair][:4]
        if small:
            slide = new_slide(record.company)
            for i, sheet in enumerate(small):
                left, top = 0.6 + 6.2 * (i % 2), 1.45 + 2.95 * (i // 2)
                text(slide, sheet.title, left, top, 5.9, bold=True)
                picture(slide, sheet, (left, top + 0.4, 5.8, 2.4))
