"""Excel and PowerPoint files of an agent turn (spec answer-export); the answer model is in `answer_export`."""
from __future__ import annotations

import io
import re
from typing import Any

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font

from arp.agent.answer_export import (
    MAX_TABLES,
    answer_figures,
    answer_tables,
    clean_question,
    company_names,
    format_value,
    narrative_text,
    plain_lines,
    today,
    xml_safe,
)
from arp.core.errors import NotConfigured
from arp.db.strata_dataset import shown_ids

_SHEET_MAX = 31
_SHEET_FORBIDDEN = re.compile(r"[\[\]:*?/\\]")
_SLIDE_ROWS = 12
_SLIDE_COLS = 6
_SLIDE_TEXT_LINES = 12
_PPTX_MISSING = "PowerPoint export needs the reporting extra: pip install 'arp[reporting]'"


def _sheet_name(title: str, taken: set[str]) -> str:
    base = _SHEET_FORBIDDEN.sub("_", title)[:_SHEET_MAX]
    name, n = base, 1
    while name in taken:
        n += 1
        suffix = f" ({n})"
        name = base[: _SHEET_MAX - len(suffix)] + suffix
    return name


def _set_cell(ws, row: int, col: int, value: Any) -> None:
    """Numbers stay numbers; a string is never read as a formula; a list of scalars is joined, a dict shows as `…`."""
    if value is not None and not isinstance(value, (str, int, float, bool)):
        value = format_value("", value)
    if isinstance(value, str):
        value = shown_ids(ILLEGAL_CHARACTERS_RE.sub("", value))
    cell = ws.cell(row=row, column=col, value=value)
    if isinstance(value, str) and value.startswith("="):
        cell.data_type = "s"
    if isinstance(value, float):
        cell.number_format = "#,##0.00" if abs(value) >= 1 or value == 0 else "General"  # a fraction keeps its digits


def _write(paragraph, text: str, size) -> None:
    """The text in one run with its own size (a paragraph-level font is ignored by PowerPoint)."""
    run = paragraph.add_run()
    run.text = xml_safe(text)
    run.font.size = size


def render_turn_xlsx(payload: dict[str, Any]) -> bytes:
    """Sheet `Answer` (question, date, figures, narrative), then one sheet per table with every row."""
    result = payload.get("result")
    wb = Workbook()
    ws = wb.active
    ws.title = "Answer"
    _set_cell(ws, 1, 1, clean_question(payload)[0])
    _set_cell(ws, 2, 1, f"Exported {today()}")
    row = 4
    for _, label, value in answer_figures(result):
        _set_cell(ws, row, 1, label)
        _set_cell(ws, row, 2, value)
        row += 1
    row += 1
    for line in plain_lines(narrative_text(payload)):
        _set_cell(ws, row, 1, line)
        row += 1
    taken = {"Answer"}
    for title, rows in answer_tables(result, company_names(result)):
        sheet = wb.create_sheet(_sheet_name(title, taken))
        taken.add(sheet.title)
        cols = list(rows[0])
        for j, col in enumerate(cols, 1):
            _set_cell(sheet, 1, j, col)
            sheet.cell(row=1, column=j).font = Font(bold=True)
        for i, data in enumerate(rows, 2):
            for j, col in enumerate(cols, 1):
                _set_cell(sheet, i, j, data.get(col))
        sheet.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def render_turn_pptx(payload: dict[str, Any]) -> bytes:
    """16:9 deck: title, `Key figures` (when there are figures or a narrative), then one native table per answer table."""
    try:
        from pptx import Presentation
        from pptx.util import Emu, Inches, Pt
    except ImportError as exc:
        raise NotConfigured(_PPTX_MISSING) from exc

    result = payload.get("result")
    figures = answer_figures(result)
    narrative = plain_lines(narrative_text(payload))
    tables = answer_tables(result, company_names(result))[:MAX_TABLES]

    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)  # 16:9, 13.333 x 7.5 in
    # The default template is 4:3: each placeholder is placed again for the wide slide.
    wide = (Inches(0.6), Inches(0.4), Inches(12.1), Inches(1.0))

    def place(shape, left, top, width, height) -> None:
        shape.left, shape.top, shape.width, shape.height = left, top, width, height

    title_slide = prs.slides.add_slide(prs.slide_layouts[0])
    title_slide.shapes.title.text = clean_question(payload)[0]
    title_slide.placeholders[1].text = f"ARP answer · {today()}"
    place(title_slide.shapes.title, Inches(0.8), Inches(2.2), Inches(11.7), Inches(1.6))
    place(title_slide.placeholders[1], Inches(0.8), Inches(4.0), Inches(11.7), Inches(0.8))

    def table_only_slide(title: str):
        slide = prs.slides.add_slide(prs.slide_layouts[5])
        slide.shapes.title.text = title
        place(slide.shapes.title, *wide)
        return slide

    figure_lines = [f"{label}: {format_value(key, value)}" for key, label, value in figures]
    pages = [narrative[i:i + _SLIDE_TEXT_LINES] for i in range(0, len(narrative), _SLIDE_TEXT_LINES)] or [[]]
    for n, page in enumerate(pages, 1):
        lines = (figure_lines if n == 1 else []) + page
        if not lines:
            continue
        slide = table_only_slide("Key figures" if n == 1 else f"Key figures ({n})")
        box = slide.shapes.add_textbox(Inches(0.6), Inches(1.6), Inches(12.1), Inches(5.4))
        box.text_frame.word_wrap = True
        size = Pt(14 if len(lines) <= 10 else 11)
        for i, line in enumerate(lines):
            paragraph = box.text_frame.paragraphs[0] if i == 0 else box.text_frame.add_paragraph()
            _write(paragraph, line, size)

    for title, rows in tables:
        slide = table_only_slide(title)
        cols = list(rows[0])[:_SLIDE_COLS]
        shown = rows[:_SLIDE_ROWS]
        grid = slide.shapes.add_table(len(shown) + 1, len(cols), Inches(0.6), Inches(1.6), Inches(12.1), Inches(0.33) * (len(shown) + 1))
        cells = [list(cols)] + [[format_value(col, data.get(col)) for col in cols] for data in shown]
        for i, line in enumerate(cells):
            grid.table.rows[i].height = Inches(0.33)
            for j, text in enumerate(line):
                _write(grid.table.cell(i, j).text_frame.paragraphs[0], text, Pt(11))
        if len(rows) > _SLIDE_ROWS:
            note = slide.shapes.add_textbox(Inches(0.6), Inches(6.7), Inches(12.1), Inches(0.4))
            _write(note.text_frame.paragraphs[0], f"Showing first {_SLIDE_ROWS} of {len(rows)} rows.", Pt(11))

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()
