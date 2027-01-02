"""Executive Word (.docx) exporter for ARP Agent turns (`POST /api/agent/turns/export/docx`).

Produces a brief in the look of the app (`file_style`) with title, metadata strip, key figures,
formatted narrative (headings, bullets, bold runs), data tables, and provenance / VOICE
compliance footer. Zero LLM calls."""
from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor

from arp.agent.answer_charts import charts_of, legend, picture
from arp.agent.answer_export import (
    MAX_COLS,
    MAX_ROWS,
    MAX_TABLES,
    DisclosureBlockedError,
    answer_figures,
    badges,
    checked_scan,
    clean_question,
    company_names,
    footer_lines,
    format_value,
    markdown_tables,
    narrative_text,
    paper_tables,
    pretty,
    shown_of,
    today,
)
from arp.agent.answer_records import add_to_docx
from arp.agent.answer_words import Say, words_of
from arp.agent.file_style import (
    FONT,
    INK,
    INK_2,
    LINE,
    DocumentTheme,
    column_shares,
    embed_fonts,
    mark_png,
    number_columns,
    resolve_theme,
    rgb,
)
from arp.compliance.disclosure_guard import DisclosureScanResult

__all__ = ["DisclosureBlockedError", "add_cells", "add_heading", "add_review_note", "new_document", "render_turn_docx"]

_INLINE_RE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`)")
_INK = RGBColor.from_string(rgb(INK))
_INK_2 = RGBColor.from_string(rgb(INK_2))


def _theme_rgb(hex_color: str) -> RGBColor:
    return RGBColor.from_string(rgb(hex_color))


def _lines(table, *, inside: bool, line_color: str = LINE) -> None:
    """Hairlines above and below, and between the rows; no frame, no fill (DESIGN.md, Table and Key figures)."""
    line = f'w:val="single" w:sz="4" w:space="0" w:color="{rgb(line_color)}"'
    between = f"<w:insideH {line}/>" if inside else '<w:insideH w:val="none"/>'
    table._tbl.tblPr.append(parse_xml(
        f'<w:tblBorders {nsdecls("w")}><w:top {line}/><w:left w:val="none"/><w:bottom {line}/><w:right w:val="none"/>{between}<w:insideV w:val="none"/></w:tblBorders>'))


def _add_inline_runs(paragraph, text: str, *, base_size: int = 10, color: RGBColor = _INK) -> None:
    for part in _INLINE_RE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            run = paragraph.add_run(part[2:-2])
            run.bold = True
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            run = paragraph.add_run(part[1:-1])
            run.font.name = "Consolas"
        else:
            run = paragraph.add_run(part)
        run.font.size = Pt(base_size)
        run.font.color.rgb = color


def add_cells(doc: Document, rows: list[list[str]], inches: float = 6.9, *, theme: DocumentTheme | None = None) -> None:
    """A table of the app: a quiet header, hairlines, numbers at the right."""
    active = theme or resolve_theme()
    ink = _theme_rgb(active.ink)
    size = 9 if len(rows[0]) <= 8 else 7.5
    table = doc.add_table(rows=len(rows), cols=len(rows[0]))
    _lines(table, inside=True, line_color=active.line)
    numbers = number_columns(rows[1:]) if len(rows) > 1 else [False] * len(rows[0])
    for column, share in zip(table.columns, column_shares(rows, 95 * inches / 6.9 * 9 / size), strict=True):
        column.width = int(Inches(inches) * share)
    for i, row in enumerate(rows):
        row_pr = table.rows[i]._tr.get_or_add_trPr()
        row_pr.append(OxmlElement("w:cantSplit"))
        if i == 0:
            row_pr.append(OxmlElement("w:tblHeader"))  # again on every page
        for cell, column, text, number in zip(table.rows[i].cells, table.columns, row, numbers, strict=True):
            cell.width = column.width
            place = cell.paragraphs[0]
            place.paragraph_format.space_before = place.paragraph_format.space_after = Pt(3)
            place.paragraph_format.keep_with_next = i == 0  # no header alone at the foot of a page
            if number:
                place.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            run = place.add_run(text)
            run.bold = i == 0
            run.font.size = Pt(size)
            run.font.color.rgb = ink


def add_heading(doc: Document, text: str, *, theme: DocumentTheme | None = None):
    """A section title under a hairline."""
    active = theme or resolve_theme()
    p = doc.add_paragraph()
    p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(14), Pt(4)
    p.paragraph_format.keep_with_next = True
    _hairline(p, "top", line_color=active.line)
    run = p.add_run(text)
    run.bold = True
    run.font.size = Pt(12)
    run.font.color.rgb = _theme_rgb(active.ink)
    return p


def add_review_note(doc: Document, title: str, text: str, *, theme: DocumentTheme | None = None):
    """Left-accent Amber review callout for 4-eyes / Disclosure / Red-Team notes."""
    active = theme or resolve_theme()
    p = doc.add_paragraph()
    p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(6), Pt(8)
    p.paragraph_format.left_indent = Inches(0.14)
    p._p.get_or_add_pPr().append(
        parse_xml(f'<w:pBdr {nsdecls("w")}><w:left w:val="single" w:sz="12" w:space="8" w:color="{rgb(active.amber)}"/></w:pBdr>')
    )
    r_head = p.add_run(f"{title}: ")
    r_head.bold = True
    r_head.font.size = Pt(9.5)
    r_head.font.color.rgb = _theme_rgb(active.amber)
    r_body = p.add_run(text)
    r_body.font.size = Pt(9.5)
    r_body.font.color.rgb = _theme_rgb(active.ink_2)
    return p


def _hairline(p, side: str, *, line_color: str = LINE) -> None:
    p._p.get_or_add_pPr().append(parse_xml(f'<w:pBdr {nsdecls("w")}><w:{side} w:val="single" w:sz="4" w:space="6" w:color="{rgb(line_color)}"/></w:pBdr>'))


def _add_page_field(paragraph, field_name: str, color: RGBColor) -> None:
    run = paragraph.add_run()
    run.font.size = Pt(8)
    run.font.color.rgb = color
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {field_name} "
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_end)


def _add_running_header_footer(doc: Document, label: str, theme: DocumentTheme) -> None:
    ink2 = _theme_rgb(theme.ink_2)
    for sec in doc.sections:
        sec.different_first_page_header_footer = True
        hp = sec.header.paragraphs[0]
        hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        rh = hp.add_run(f"{label}  ·  {today()}")
        rh.font.size = Pt(8)
        rh.font.color.rgb = ink2
        fp = sec.footer.paragraphs[0]
        fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        r1 = fp.add_run("Page ")
        r1.font.size, r1.font.color.rgb = Pt(8), ink2
        _add_page_field(fp, "PAGE", ink2)
        r2 = fp.add_run(" / ")
        r2.font.size, r2.font.color.rgb = Pt(8), ink2
        _add_page_field(fp, "NUMPAGES", ink2)


def _add_chart(doc: Document, chart: dict[str, Any], theme: DocumentTheme) -> None:
    if (png := picture(chart)) is None:
        return
    ink2 = _theme_rgb(theme.ink_2)
    place = doc.add_paragraph()
    place.paragraph_format.space_after = Pt(2)
    place.paragraph_format.keep_with_next = True
    place.add_run().add_picture(io.BytesIO(png), width=Inches(6.9))
    names = doc.add_paragraph()
    names.paragraph_format.space_after = Pt(6)
    names.paragraph_format.keep_with_next = True
    for name, color in legend(chart):
        for text, tint in (("■ ", RGBColor.from_string(rgb(color))), (f"{name}    ", ink2)):
            run = names.add_run(text)
            run.font.size = Pt(8.5)
            run.font.color.rgb = tint


def _add_markdown_body(doc: Document, text: str, charts: dict[str, dict[str, Any]], theme: DocumentTheme) -> None:
    ink = _theme_rgb(theme.ink)
    for line in markdown_tables(text):
        if isinstance(line, list):
            add_cells(doc, line, theme=theme)
            continue
        heading = re.match(r"^#{1,3}\s+(.+)$", line)
        if heading:
            add_heading(doc, heading.group(1), theme=theme)
            if chart := charts.get(heading.group(1)):
                _add_chart(doc, chart, theme)
            continue
        bullet = re.match(r"^(?:[-*]|\d+\.)\s+(.+)$", line)
        if bullet:
            p = doc.add_paragraph(style="List Bullet")
            p.paragraph_format.space_after = Pt(2)
            _add_inline_runs(p, bullet.group(1), color=ink)
            continue
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(4)
        _add_inline_runs(p, line, color=ink)


def _add_kpi_strip(doc: Document, kpis: list[tuple[str, str]], theme: DocumentTheme) -> None:
    """The key figures in one row between two hairlines, each under its label."""
    if not kpis:
        return
    ink, ink2 = _theme_rgb(theme.ink), _theme_rgb(theme.ink_2)
    table = doc.add_table(rows=2, cols=len(kpis))
    _lines(table, inside=False, line_color=theme.line)
    for idx, (label, value) in enumerate(kpis):
        for row, text, size, color, bold in ((0, label, 9, ink2, False), (1, value, 15, ink, True)):
            place = table.rows[row].cells[idx].paragraphs[0]
            place.paragraph_format.space_before = Pt(0 if row else 4)
            place.paragraph_format.space_after = Pt(4 if row else 0)
            run = place.add_run(text)
            run.bold = bold
            run.font.size = Pt(size)
            run.font.color.rgb = color
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def _add_data_table(doc: Document, title: str, rows: list[dict[str, Any]], say: Say, theme: DocumentTheme) -> None:
    add_heading(doc, title, theme=theme)
    cols = list(rows[0].keys())[:MAX_COLS]
    add_cells(doc, [[say(pretty(c)) for c in cols], *([format_value(c, row.get(c)) for c in cols] for row in rows[:MAX_ROWS])], theme=theme)
    if len(rows) > MAX_ROWS:
        p = doc.add_paragraph()
        r = p.add_run(shown_of(MAX_ROWS, len(rows), say))
        r.italic = True
        r.font.size = Pt(8.5)
        r.font.color.rgb = _theme_rgb(theme.ink_2)


def _add_footer(doc: Document, payload: dict[str, Any], theme: DocumentTheme, scan: DisclosureScanResult | None = None) -> None:
    ink2 = _theme_rgb(theme.ink_2)
    for i, line in enumerate(footer_lines(payload, scan)):
        fp = doc.add_paragraph()
        if i == 0:
            fp.paragraph_format.space_before = Pt(14)
            _hairline(fp, "top", line_color=theme.line)
        fp.paragraph_format.space_after = Pt(2)
        rf = fp.add_run(line)
        rf.font.size = Pt(8)
        rf.font.color.rgb = ink2


def new_document(*, theme: DocumentTheme | None = None, template_path: str | Path | None = None):
    """An empty Word file (or corporate `.docx` reference template) styled with the active variable theme."""
    active = theme or resolve_theme()
    if template_path and Path(template_path).is_file():
        doc = Document(str(template_path))
    else:
        doc = Document()
        for sec in doc.sections:
            sec.top_margin = Inches(0.75)
            sec.bottom_margin = Inches(0.75)
            sec.left_margin = Inches(0.8)
            sec.right_margin = Inches(0.8)
    fonts = doc.styles["Normal"].element.get_or_add_rPr().get_or_add_rFonts()
    for script in ("ascii", "hAnsi", "cs", "eastAsia"):
        fonts.set(qn(f"w:{script}"), active.font)
    if active.font == FONT and not template_path:
        embed_fonts(doc)
    return doc


def render_turn_docx(
    payload: dict[str, Any],
    *,
    allow_blocked: bool = False,
    template_path: str | Path | None = None,
) -> bytes:
    """Build a cleanly formatted executive Word (.docx) document from an AgentTurn payload using variable brand tokens."""
    scan = checked_scan(payload, allow_blocked=allow_blocked)
    theme = resolve_theme(payload)
    ink, ink2 = _theme_rgb(theme.ink), _theme_rgb(theme.ink_2)
    result, say = payload.get("result"), words_of(payload)
    figures = [(say(label), format_value(key, value)) for key, label, value in answer_figures(result)]
    tables = paper_tables(result, company_names(result), say)[:MAX_TABLES]

    doc = new_document(theme=theme, template_path=template_path)
    clean_q, fmt_label = clean_question(payload)
    from arp.agent.deliverables import decode_chart_images, format_badge_label

    fmt_label = format_badge_label(payload) or fmt_label
    brand_label = say(theme.brand_label)
    _add_running_header_footer(doc, fmt_label or brand_label, theme)

    eyebrow = doc.add_paragraph()
    eyebrow.paragraph_format.space_after = Pt(2)
    tags = [brand_label, today()]
    if fmt_label:
        tags.append(fmt_label)
    if payload.get("skill"):
        tags.append(f"Skill: {payload['skill']}")
    eyebrow.add_run().add_picture(io.BytesIO(mark_png()), height=Pt(12))
    r_eye = eyebrow.add_run("  " + "  ·  ".join(tags))
    r_eye.font.size = Pt(8.5)
    r_eye.font.color.rgb = ink2

    title_p = doc.add_paragraph()
    title_p.paragraph_format.space_after = Pt(4)
    r_title = title_p.add_run(clean_q)
    r_title.bold = True
    r_title.font.size = Pt(18)
    r_title.font.color.rgb = ink

    if badges(payload):
        bp = doc.add_paragraph()
        bp.paragraph_format.space_after = Pt(4)
        for i, badge in enumerate(badges(payload)):
            checked = i > 0 or not payload.get("narrative_unverified")
            for text, color in (("■ ", theme.green if checked else theme.amber), (f"{badge}    ", theme.ink_2)):
                rb = bp.add_run(text)
                rb.font.size = Pt(9)
                rb.font.color.rgb = _theme_rgb(color)

    if scan and scan.findings:
        notes = "; ".join(f"{f.matched_text} ({f.suggestion})" for f in scan.findings[:4])
        add_review_note(doc, "Disclosure review", notes, theme=theme)
    for note in payload.get("review_notes") or []:
        if isinstance(note, str) and note.strip():
            add_review_note(doc, "Review note", note.strip(), theme=theme)

    _add_kpi_strip(doc, figures, theme)
    if narrative_text(payload):
        _add_markdown_body(doc, narrative_text(payload), charts_of(result), theme)
    for chart_title, chart_type, png_bytes in decode_chart_images(payload):
        add_heading(doc, f"{chart_title} ({chart_type})", theme=theme)
        pic_p = doc.add_paragraph()
        pic_p.paragraph_format.space_after = Pt(6)
        pic_p.add_run().add_picture(io.BytesIO(png_bytes), width=Inches(6.5))
    for title, rows in tables:
        _add_data_table(doc, title, rows, say, theme)
    add_to_docx(doc, payload, lambda text: add_heading(doc, text, theme=theme), lambda rows: add_cells(doc, rows, theme=theme))
    _add_footer(doc, payload, theme, scan)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
