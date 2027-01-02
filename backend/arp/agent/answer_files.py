"""Excel and PowerPoint files of an agent turn (spec answer-export); the answer model is in `answer_export`."""
from __future__ import annotations

import io
import re
from collections.abc import Callable
from functools import partial
from typing import Any, Literal

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter

from arp.agent.answer_charts import add_to_sheet, add_to_slide, charts_of
from arp.agent.answer_export import (
    MAX_TABLES,
    answer_figures,
    answer_html,
    answer_tables,
    checked_scan,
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
    with_earlier_reads,
    xml_safe,
)
from arp.agent.answer_records import add_to_slides, add_to_workbook
from arp.agent.answer_words import Say, in_question_language, words_of
from arp.agent.assignment_tables import with_analysis_tables
from arp.agent.file_style import (
    LINE,
    DocumentTheme,
    column_shares,
    mark_png,
    number_columns,
    resolve_theme,
    rgb,
)
from arp.core.errors import NotConfigured
from arp.db.strata_dataset import shown_ids

_SHEET_MAX = 31
_SHEET_FORBIDDEN = re.compile(r"[\[\]:*?/\\]")
_COLUMN_MAX = 70
_SLIDE_ROWS = 12
_SLIDE_COLS = 6
_SLIDE_TEXT_LINES = 12
_HAIRLINE = Border(bottom=Side(style="thin", color=rgb(LINE)))
_NON_SUMMABLE_COL = re.compile(r"(?:^|_|\s)(?:id|year|jahr|pct|percent|quote|ratio|rate|score|rank|intensity|waci)(?:$|_|\s|%)", re.IGNORECASE)
_PPTX_MISSING = "PowerPoint export needs the reporting extra: pip install 'arp[reporting]'"


def _sheet_name(title: str, taken: set[str]) -> str:
    base = _SHEET_FORBIDDEN.sub("_", title)[:_SHEET_MAX]
    name, n = base, 1
    while name in taken:
        n += 1
        suffix = f" ({n})"
        name = base[: _SHEET_MAX - len(suffix)] + suffix
    return name


def set_cell(ws, row: int, col: int, value: Any) -> None:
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


def _font(*, size: int = 10, bold: bool = False, color: str | None = None, theme: DocumentTheme | None = None) -> Font:
    active = theme or resolve_theme()
    return Font(name=active.office_font, size=size, bold=bold, color=rgb(color or active.ink))


def _hairline(theme: DocumentTheme | None = None) -> Border:
    active = theme or resolve_theme()
    return Border(bottom=Side(style="thin", color=rgb(active.line)))


def _write(
    paragraph,
    text: str,
    size,
    *,
    bold: bool = False,
    color: str | None = None,
    theme: DocumentTheme | None = None,
) -> None:
    """The text in one run with its own font (a paragraph-level font is ignored by PowerPoint)."""
    from pptx.dml.color import RGBColor

    active = theme or resolve_theme()
    run = paragraph.add_run()
    run.text = xml_safe(text)
    run.font.size, run.font.bold, run.font.name = size, bold, active.office_font
    run.font.color.rgb = RGBColor.from_string(rgb(color or active.ink))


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


def _under_charts(payload: dict[str, Any], charts: dict[str, Any]) -> dict[str, str]:
    """What the narrative says below the table of a chart, by the heading of its section."""
    said: dict[str, str] = {}
    for part in re.split(r"^#+ ", narrative_text(payload), flags=re.M)[1:]:
        heading, _, body = part.partition("\n")
        _, table, after = body.rpartition("|\n")
        if table and after.strip() and heading.strip() in charts:
            said[heading.strip()] = " ".join(plain_lines(after))
    return said


def _headings(payload: dict[str, Any]) -> set[str]:
    """The narrative's headings as `plain_lines` writes them."""
    return {line for raw in narrative_text(payload).splitlines() if raw.startswith("#") for line in plain_lines(raw)}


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


def _fit_page(ws) -> None:
    """Printed, the sheet is as wide as one page."""
    ws.page_setup.orientation, ws.page_setup.paperSize, ws.page_setup.fitToHeight = "landscape", 9, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def _append_formula_totals(ws, header: list[str], rows: list[list[Any]], theme: DocumentTheme) -> None:
    """Append a bold Total row using real live Excel `=SUM(...)` formulas on summable numeric columns."""
    if len(rows) < 2 or len(header) < 2:
        return
    summable_cols: list[int] = []
    for j in range(2, len(header) + 1):
        col_name = str(header[j - 1] or "")
        if _NON_SUMMABLE_COL.search(col_name):
            continue
        col_vals = [r[j - 1] for r in rows if j - 1 < len(r) and r[j - 1] is not None]
        if col_vals and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in col_vals):
            summable_cols.append(j)
    if not summable_cols:
        return
    total_row = len(rows) + 2
    border = Border(top=Side(style="thin", color=rgb(theme.ink_2)), bottom=Side(style="double", color=rgb(theme.ink)))
    lbl = ws.cell(row=total_row, column=1, value="Total")
    lbl.font, lbl.border = _font(bold=True, theme=theme), border
    for j in range(2, len(header) + 1):
        cell = ws.cell(row=total_row, column=j)
        if j in summable_cols:
            col_let = get_column_letter(j)
            cell.value = f"=SUM({col_let}2:{col_let}{len(rows) + 1})"
            cell.alignment = Alignment(horizontal="right", vertical="top")
            if any(isinstance(r[j - 1], float) for r in rows if j - 1 < len(r)):
                cell.number_format = "#,##0.00"
        cell.font, cell.border = _font(bold=True, theme=theme), border


def add_sheet(
    wb: Workbook,
    title: str,
    header: list[str],
    rows: list[list[Any]],
    *,
    theme: DocumentTheme | None = None,
    add_totals: bool = False,
):
    active = theme or resolve_theme()
    line_border = _hairline(active)
    ws = wb.create_sheet(_sheet_name(title, set(wb.sheetnames)))
    for i, row in enumerate([header, *rows], 1):
        for j, value in enumerate(row, 1):
            set_cell(ws, i, j, value)
    ws.sheet_view.showGridLines = False
    for j, values in enumerate(zip(header, *rows, strict=True), 1):
        longest = max((len(str(v)) for v in values if v is not None), default=1)
        ws.column_dimensions[get_column_letter(j)].width = min(longest * 1.1 + 3, _COLUMN_MAX)
        right = j > 1 and any(isinstance(v, (int, float)) for v in values)
        for cell in ws[get_column_letter(j)]:
            cell.font, cell.border = _font(bold=cell.row == 1, theme=active), line_border
            cell.alignment = Alignment(horizontal="right" if right else None, vertical="top", wrap_text=longest > _COLUMN_MAX)
    if add_totals:
        _append_formula_totals(ws, header, rows, active)
    ws.freeze_panes = "A2"
    _fit_page(ws)
    return ws


def render_turn_xlsx(payload: dict[str, Any]) -> bytes:
    """Sheet `Answer` (question, date, figures, narrative), charts, formula-backed data tables, and `Sources & Audit`."""
    theme = resolve_theme(payload)
    line_border = _hairline(theme)
    result, say = payload.get("result"), words_of(payload)
    charts = charts_of(result)
    wb = Workbook()
    ws = wb.active
    ws.title = say("Answer")
    set_cell(ws, 1, 1, clean_question(payload)[0])
    set_cell(ws, 2, 1, f"{say('Exported')} {today()}")
    row = 4
    for _, label, value in answer_figures(result):
        set_cell(ws, row, 1, say(label))
        set_cell(ws, row, 2, value)
        row += 1
    row += 1
    for line in _text_beside_charts(payload, charts):
        set_cell(ws, row, 1, line)
        row += 1
    ws.column_dimensions["A"].width = 100
    ws.column_dimensions["B"].width = 16
    _fit_page(ws)
    ws.sheet_view.showGridLines = False
    heads = _headings(payload)
    first_text = 5 + len(answer_figures(result))
    for cell in ws["A"]:
        cell.font = _font(bold=cell.value in heads, theme=theme)
        cell.alignment = Alignment(vertical="top", wrap_text=True)
    for label, value in ws.iter_rows(min_row=4, max_row=first_text - 2, max_col=2):
        label.font, value.font = _font(color=theme.ink_2, theme=theme), _font(bold=True, theme=theme)
        label.border = value.border = line_border
    ws["A1"].font, ws["A2"].font = _font(size=16, bold=True, theme=theme), _font(color=theme.ink_2, theme=theme)
    for heading, chart in charts.items():
        add_to_sheet(add_sheet(wb, heading, chart["columns"], chart["rows"], theme=theme), chart)
    for title, header, rows in _excel_tables(result, say):
        add_sheet(wb, title, header, rows, theme=theme, add_totals=True)
    add_to_workbook(payload, partial(add_sheet, wb, theme=theme))
    if payload.get("include_audit_sheet") or payload.get("document_theme") or payload.get("brand_tokens"):
        audit_rows = [
            ["Exported", today()],
            ["Document theme", theme.name],
            ["Output format", str(payload.get("output_format") or (payload.get("output_proposal") or {}).get("selected_format") or "executive_brief")],
            ["Route / Capability", f"{payload.get('route') or 'read'} / {payload.get('capability') or '—'}"],
            ["Skill", str(payload.get("skill") or "Auto")],
            ["Unverified figures", str(len(payload.get("narrative_unverified") or []))],
        ]
        add_sheet(wb, "Sources & Audit", ["Field", "Value"], audit_rows, theme=theme)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _plain_grid(grid, *, theme: DocumentTheme | None = None) -> None:
    """A PowerPoint table as the app draws one: no fill, a hairline under every row."""
    from pptx.oxml import parse_xml
    from pptx.oxml.ns import nsdecls

    active = theme or resolve_theme()
    grid.table.first_row = grid.table.horz_banding = False
    grid._element.graphic.graphicData.tbl.tblPr.find("{*}tableStyleId").text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"  # "No Style, No Grid"
    for row in grid.table.rows:
        for cell in row.cells:
            cell.margin_left = 0
            cell._tc.get_or_add_tcPr().append(parse_xml(
                f'<a:lnB {nsdecls("a")} w="9525"><a:solidFill><a:srgbClr val="{rgb(active.line)}"/></a:solidFill></a:lnB>'))


def _add_text_slides(
    payload: dict[str, Any],
    figure_lines: list[str],
    narrative: list[str],
    new_slide: Callable[[str], Any],
    *,
    theme: DocumentTheme | None = None,
) -> None:
    """The key figures and the narrative, on as many slides as they need."""
    from pptx.util import Inches, Pt

    say = words_of(payload)
    heads = _headings(payload)
    pages = [narrative[i:i + _SLIDE_TEXT_LINES] for i in range(0, len(narrative), _SLIDE_TEXT_LINES)] or [[]]
    for n, page in enumerate(pages, 1):
        lines = (figure_lines if n == 1 else []) + page
        if not lines:
            continue
        slide = new_slide(say("Key figures") + ("" if n == 1 else f" ({n})"))
        box = slide.shapes.add_textbox(Inches(0.6), Inches(1.6), Inches(12.1), Inches(5.4))
        box.text_frame.word_wrap = True
        box.text_frame.margin_left = 0
        size = Pt(14 if len(lines) <= 10 else 11)
        for i, line in enumerate(lines):
            paragraph = box.text_frame.paragraphs[0] if i == 0 else box.text_frame.add_paragraph()
            if line in heads:
                paragraph.space_before = Pt(10)
            _write(paragraph, line, size, bold=line in heads, theme=theme)


def render_turn_pptx(payload: dict[str, Any], *, template_path: str | None = None) -> bytes:
    """16:9 deck using variable brand tokens (or a corporate `.pptx` template): title, key figures, charts, and tables."""
    try:
        from pptx import Presentation
        from pptx.dml.color import RGBColor
        from pptx.enum.shapes import MSO_CONNECTOR
        from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
        from pptx.util import Emu, Inches, Pt
    except ImportError as exc:
        raise NotConfigured(_PPTX_MISSING) from exc

    theme = resolve_theme(payload)
    result, say = payload.get("result"), words_of(payload)
    charts = charts_of(result)
    figures = answer_figures(result)
    under_charts = _under_charts(payload, charts)
    narrative = [line for line in _text_beside_charts(payload, charts) if line not in under_charts.values()]
    tables = paper_tables(result, company_names(result), say)[:MAX_TABLES]

    prs = Presentation(template_path) if template_path else Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)  # 16:9, 13.333 x 7.5 in
    # The default template is 4:3 with centred titles: every title is placed and written again.
    def title_of(slide, text: str, top: float, size: int, height: float) -> None:
        shape, frame = slide.shapes.title, slide.shapes.title.text_frame
        shape.left, shape.top, shape.width, shape.height = Inches(0.6), Inches(top), Inches(12.1), Inches(height)
        frame.word_wrap, frame.vertical_anchor = True, MSO_ANCHOR.BOTTOM
        frame.margin_left = 0
        frame.paragraphs[0].alignment = PP_ALIGN.LEFT
        _write(frame.paragraphs[0], text, Pt(size), bold=True, theme=theme)

    title_slide = prs.slides.add_slide(prs.slide_layouts[0])
    title_of(title_slide, clean_question(payload)[0], 1.6, 32, 2.4)
    under = title_slide.placeholders[1]
    under.left, under.top, under.width, under.height = Inches(0.6), Inches(4.2), Inches(12.1), Inches(0.6)
    under.text_frame.margin_left = 0
    under.text_frame.paragraphs[0].alignment = PP_ALIGN.LEFT
    subtitle = say("ARP answer") if theme.name == "arp_house" else say(theme.brand_label)
    _write(under.text_frame.paragraphs[0], f"{subtitle} · {today()}", Pt(14), color=theme.ink_2, theme=theme)
    title_slide.shapes.add_picture(io.BytesIO(mark_png()), Inches(0.6), Inches(0.6), height=Inches(0.5))

    def table_only_slide(title: str):
        slide = prs.slides.add_slide(prs.slide_layouts[5])
        title_of(slide, title, 0.4, 22, 0.8)
        rule = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(0.6), Inches(1.3), Inches(12.7), Inches(1.3))
        rule.shadow.inherit = False  # the template gives every line one
        rule.line.color.rgb, rule.line.width = RGBColor.from_string(rgb(theme.line)), Pt(0.75)
        return slide

    def note_under(slide, text: str) -> None:
        note = slide.shapes.add_textbox(Inches(0.6), Inches(6.7), Inches(12.1), Inches(0.4))
        note.text_frame.word_wrap, note.text_frame.margin_left = True, 0
        _write(note.text_frame.paragraphs[0], text, Pt(11), color=theme.ink_2, theme=theme)

    figure_lines = [f"{say(label)}: {format_value(key, value)}" for key, label, value in figures]
    _add_text_slides(payload, figure_lines, narrative, table_only_slide, theme=theme)

    for heading, chart in charts.items():
        slide, said = table_only_slide(heading), under_charts.get(heading)
        add_to_slide(slide, chart, (Inches(0.6), Inches(1.5), Inches(12.1), Inches(5.1 if said else 5.6)))
        if said:
            note_under(slide, said)

    for title, rows in tables:
        slide = table_only_slide(title)
        cols = list(rows[0])[:_SLIDE_COLS]
        shown = rows[:_SLIDE_ROWS]
        grid = slide.shapes.add_table(len(shown) + 1, len(cols), Inches(0.6), Inches(1.6), Inches(12.1), Inches(0.33) * (len(shown) + 1))
        cells = [[c if say(pretty(c)) == pretty(c) and not vote_reason(result) else say(pretty(c)) for c in cols]] + [[format_value(col, data.get(col)) for col in cols] for data in shown]
        _plain_grid(grid, theme=theme)
        numbers = number_columns(cells[1:])
        for column, share in zip(grid.table.columns, column_shares(cells), strict=True):
            column.width = int(Inches(12.1) * share)
        for i, line in enumerate(cells):
            grid.table.rows[i].height = Inches(0.33)
            for j, text in enumerate(line):
                place = grid.table.cell(i, j).text_frame.paragraphs[0]
                if numbers[j]:
                    place.alignment = PP_ALIGN.RIGHT
                _write(place, text, Pt(11), bold=i == 0)
        if len(rows) > _SLIDE_ROWS:
            note_under(slide, shown_of(_SLIDE_ROWS, len(rows), say))

    from arp.agent.deliverables import decode_chart_images

    for chart_title, chart_type, png_bytes in decode_chart_images(payload):
        slide = table_only_slide(f"{chart_title} ({chart_type})")
        slide.shapes.add_picture(io.BytesIO(png_bytes), Inches(0.8), Inches(1.5), width=Inches(11.7))

    add_to_slides(payload, table_only_slide, _write)
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


# --- any format ------------------------------------------------------------------------------------------------

FileFormat = Literal["docx", "xlsx", "pptx", "pdf", "md", "html", "csv", "json"]
MEDIA: dict[str, str] = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "pdf": "application/pdf",
    "md": "text/markdown; charset=utf-8",
    "html": "text/html; charset=utf-8",
    "csv": "text/csv; charset=utf-8",
    "json": "application/json; charset=utf-8",
}


def render_answer(fmt: FileFormat, payload: dict[str, Any], *, allow_blocked: bool = False) -> bytes:
    """What an agent made, as one file: `question` is the title, then come `narrative` and the tables of `result`. Raises
    `DisclosureBlockedError` before any file is built."""
    scan = checked_scan(payload, allow_blocked=allow_blocked)
    payload = with_analysis_tables(payload, passages=fmt == "xlsx") if payload.get("assignment") else in_question_language(with_earlier_reads(payload))
    if fmt in ("md", "html", "csv", "json"):
        from arp.agent import deliverables

        if fmt == "md":
            return deliverables.render_turn_md(payload)
        if fmt == "html":
            return deliverables.render_turn_html(payload, scan)
        if fmt == "csv":
            return deliverables.render_turn_csv(payload)
        return deliverables.render_turn_json(payload)
    if fmt == "docx":
        from arp.agent.export_docx import render_turn_docx

        return render_turn_docx(payload, allow_blocked=allow_blocked)
    if fmt == "xlsx":
        return render_turn_xlsx(payload)
    if fmt == "pptx":
        return render_turn_pptx(payload)
    from arp.agent.deliverables import inject_chart_images_html
    from arp.reporting import browser  # reporting extra, imported when a PDF is asked for

    return browser.print_a4_pdf(inject_chart_images_html(answer_html(payload, company_names(payload.get("result")), scan), payload))
