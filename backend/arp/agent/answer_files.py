"""Excel and PowerPoint files of an agent turn (spec answer-export); the answer model is in `answer_export`."""
from __future__ import annotations

import io
import re
from typing import Any

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from arp.agent.answer_charts import add_to_sheet, add_to_slide, charts_of
from arp.agent.answer_export import (
    MAX_TABLES,
    answer_figures,
    answer_tables,
    clean_question,
    company_names,
    format_value,
    narrative_text,
    paper_tables,
    plain_lines,
    pretty,
    shown_of,
    today,
    vote_reason,
    vote_rows,
    xml_safe,
)
from arp.agent.answer_words import Say, words_of
from arp.core.errors import NotConfigured
from arp.db.strata_dataset import shown_ids

_SHEET_MAX = 31
_SHEET_FORBIDDEN = re.compile(r"[\[\]:*?/\\]")
_COLUMN_MAX = 70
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


def _text_beside_charts(payload: dict[str, Any], charts: dict[str, Any]) -> list[str]:
    """The narrative without the sections that have a chart: Excel and PowerPoint show those with their table on their own."""
    lines, kept, inside = narrative_text(payload).splitlines(), [], False
    for line in lines:
        if line.startswith("#"):
            inside = line.lstrip("# ").strip() in charts
        elif inside and line.strip() and not line.startswith("|"):
            inside = False  # a line after the table is no part of it
        if not inside:
            kept.append(line)
    return plain_lines("\n".join(kept))


def _excel_tables(result: Any, say: Say) -> list[tuple[str, list[str], list[list[Any]]]]:
    """`(title, header, rows)` of every sheet after the first. A column without a German name keeps its field name."""
    if vote_reason(result):
        columns = ("meeting_date", "issuer_name", "description", "management_recommendation", "vote", "rationale")
        [(title, _)] = paper_tables(result, {}, say)
        return [(title, [say(pretty(c)) for c in columns], [[format_value(c, r[c]) for c in columns] for r in vote_rows(result, columns, say)])]
    tables = []
    for title, rows in answer_tables(result, company_names(result)):
        cols = list(rows[0])
        tables.append((say(title), [c if say(pretty(c)) == pretty(c) else say(pretty(c)) for c in cols], [[row.get(c) for c in cols] for row in rows]))
    return tables


def _add_sheet(wb: Workbook, title: str, header: list[str], rows: list[list[Any]]):
    ws = wb.create_sheet(_sheet_name(title, set(wb.sheetnames)))
    for i, row in enumerate([header, *rows], 1):
        for j, value in enumerate(row, 1):
            _set_cell(ws, i, j, value)
    for j, values in enumerate(zip(header, *rows, strict=True), 1):
        ws.cell(row=1, column=j).font = Font(bold=True)
        longest = max(len(str(v)) for v in values if v is not None)
        ws.column_dimensions[get_column_letter(j)].width = min(longest + 2, _COLUMN_MAX)
        for cell in ws[get_column_letter(j)]:
            cell.alignment = Alignment(vertical="top", wrap_text=longest > _COLUMN_MAX)
    ws.freeze_panes = "A2"
    return ws


def render_turn_xlsx(payload: dict[str, Any]) -> bytes:
    """Sheet `Answer` (question, date, figures, narrative), one per chart with its table, then one per table with every row."""
    result, say = payload.get("result"), words_of(payload)
    charts = charts_of(result)
    wb = Workbook()
    ws = wb.active
    ws.title = say("Answer")
    _set_cell(ws, 1, 1, clean_question(payload)[0])
    _set_cell(ws, 2, 1, f"{say('Exported')} {today()}")
    row = 4
    for _, label, value in answer_figures(result):
        _set_cell(ws, row, 1, say(label))
        _set_cell(ws, row, 2, value)
        row += 1
    row += 1
    for line in _text_beside_charts(payload, charts):
        _set_cell(ws, row, 1, line)
        row += 1
    ws.column_dimensions["A"].width = 100
    for cell in ws["A"]:
        cell.alignment = Alignment(vertical="top", wrap_text=True)
    for heading, chart in charts.items():
        add_to_sheet(_add_sheet(wb, heading, chart["columns"], chart["rows"]), chart)
    for title, header, rows in _excel_tables(result, say):
        _add_sheet(wb, title, header, rows)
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

    result, say = payload.get("result"), words_of(payload)
    charts = charts_of(result)
    figures = answer_figures(result)
    narrative = _text_beside_charts(payload, charts)
    tables = paper_tables(result, company_names(result), say)[:MAX_TABLES]

    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)  # 16:9, 13.333 x 7.5 in
    # The default template is 4:3: each placeholder is placed again for the wide slide.
    wide = (Inches(0.6), Inches(0.4), Inches(12.1), Inches(1.0))

    def place(shape, left, top, width, height) -> None:
        shape.left, shape.top, shape.width, shape.height = left, top, width, height

    title_slide = prs.slides.add_slide(prs.slide_layouts[0])
    title_slide.shapes.title.text = clean_question(payload)[0]
    title_slide.placeholders[1].text = f"{say('ARP answer')} · {today()}"
    place(title_slide.shapes.title, Inches(0.8), Inches(2.2), Inches(11.7), Inches(1.6))
    place(title_slide.placeholders[1], Inches(0.8), Inches(4.0), Inches(11.7), Inches(0.8))

    def table_only_slide(title: str):
        slide = prs.slides.add_slide(prs.slide_layouts[5])
        slide.shapes.title.text = title
        place(slide.shapes.title, *wide)
        return slide

    figure_lines = [f"{say(label)}: {format_value(key, value)}" for key, label, value in figures]
    pages = [narrative[i:i + _SLIDE_TEXT_LINES] for i in range(0, len(narrative), _SLIDE_TEXT_LINES)] or [[]]
    for n, page in enumerate(pages, 1):
        lines = (figure_lines if n == 1 else []) + page
        if not lines:
            continue
        slide = table_only_slide(say("Key figures") + ("" if n == 1 else f" ({n})"))
        box = slide.shapes.add_textbox(Inches(0.6), Inches(1.6), Inches(12.1), Inches(5.4))
        box.text_frame.word_wrap = True
        size = Pt(14 if len(lines) <= 10 else 11)
        for i, line in enumerate(lines):
            paragraph = box.text_frame.paragraphs[0] if i == 0 else box.text_frame.add_paragraph()
            _write(paragraph, line, size)

    for heading, chart in charts.items():
        add_to_slide(table_only_slide(heading), chart, (Inches(0.6), Inches(1.5), Inches(12.1), Inches(5.6)))

    for title, rows in tables:
        slide = table_only_slide(title)
        cols = list(rows[0])[:_SLIDE_COLS]
        shown = rows[:_SLIDE_ROWS]
        grid = slide.shapes.add_table(len(shown) + 1, len(cols), Inches(0.6), Inches(1.6), Inches(12.1), Inches(0.33) * (len(shown) + 1))
        cells = [[c if say(pretty(c)) == pretty(c) and not vote_reason(result) else say(pretty(c)) for c in cols]] + [[format_value(col, data.get(col)) for col in cols] for data in shown]
        for i, line in enumerate(cells):
            grid.table.rows[i].height = Inches(0.33)
            for j, text in enumerate(line):
                _write(grid.table.cell(i, j).text_frame.paragraphs[0], text, Pt(11))
        if len(rows) > _SLIDE_ROWS:
            note = slide.shapes.add_textbox(Inches(0.6), Inches(6.7), Inches(12.1), Inches(0.4))
            _write(note.text_frame.paragraphs[0], shown_of(_SLIDE_ROWS, len(rows), say), Pt(11))

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()
