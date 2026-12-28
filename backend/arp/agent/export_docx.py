"""Executive Word (.docx) exporter for ARP Agent turns (`POST /api/agent/turns/export/docx`).

Produces a cleanly laid-out, shareable brief with title, metadata strip, KPI summary cards,
formatted narrative (headings, bullets, bold runs), styled data table, and provenance / VOICE
compliance footer. Zero LLM calls."""
from __future__ import annotations

import io
import re
from typing import Any

from docx import Document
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
from arp.agent.answer_words import Say, words_of
from arp.compliance.disclosure_guard import DisclosureScanResult

__all__ = ["DisclosureBlockedError", "render_turn_docx"]

_INLINE_RE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`)")
_NAVY = RGBColor(0x0F, 0x2B, 0x46)
_SLATE = RGBColor(0x47, 0x55, 0x69)
_INK = RGBColor(0x1E, 0x29, 0x3B)


def _shade_cell(cell, fill_hex: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_pr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))


def _set_table_borders(table) -> None:
    tbl_pr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '<w:top w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
        '<w:left w:val="none"/><w:right w:val="none"/><w:insideV w:val="none"/>'
        "</w:tblBorders>"
    )
    tbl_pr.append(borders)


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


def _add_cells(doc: Document, rows: list[list[str]]) -> None:
    """A table with a dark header row."""
    table = doc.add_table(rows=len(rows), cols=len(rows[0]))
    _set_table_borders(table)
    for i, row in enumerate(rows):
        table.rows[i]._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        for cell, text in zip(table.rows[i].cells, row, strict=True):
            if i == 0 or i % 2 == 0:
                _shade_cell(cell, "F8FAFC" if i else "0F2B46")
            cell.paragraphs[0].paragraph_format.space_after = Pt(2)
            cell.paragraphs[0].paragraph_format.keep_with_next = i == 0  # no header alone at the foot of a page
            run = cell.paragraphs[0].add_run(text)
            run.bold = i == 0
            run.font.size = Pt(8.5)
            run.font.color.rgb = _INK if i else RGBColor(0xFF, 0xFF, 0xFF)


def _add_chart(doc: Document, chart: dict[str, Any]) -> None:
    if (png := picture(chart)) is None:
        return
    place = doc.add_paragraph()
    place.paragraph_format.space_after = Pt(2)
    place.paragraph_format.keep_with_next = True
    place.add_run().add_picture(io.BytesIO(png), width=Inches(6.9))
    names = doc.add_paragraph()
    names.paragraph_format.space_after = Pt(6)
    names.paragraph_format.keep_with_next = True
    for name, color in legend(chart):
        for text, rgb in (("■ ", RGBColor.from_string(color.lstrip("#").upper())), (f"{name}    ", _SLATE)):
            run = names.add_run(text)
            run.font.size = Pt(8.5)
            run.font.color.rgb = rgb


def _add_markdown_body(doc: Document, text: str, charts: dict[str, dict[str, Any]]) -> None:
    for line in markdown_tables(text):
        if isinstance(line, list):
            _add_cells(doc, line)
            continue
        heading = re.match(r"^#{1,3}\s+(.+)$", line)
        if heading:
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(10)
            p.paragraph_format.space_after = Pt(3)
            p.paragraph_format.keep_with_next = True
            run = p.add_run(heading.group(1))
            run.bold = True
            run.font.size = Pt(12)
            run.font.color.rgb = _NAVY
            if chart := charts.get(heading.group(1)):
                _add_chart(doc, chart)
            continue
        bullet = re.match(r"^(?:[-*]|\d+\.)\s+(.+)$", line)
        if bullet:
            p = doc.add_paragraph(style="List Bullet")
            p.paragraph_format.space_after = Pt(2)
            _add_inline_runs(p, bullet.group(1))
            continue
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(4)
        _add_inline_runs(p, line)


def _add_kpi_strip(doc: Document, kpis: list[tuple[str, str]]) -> None:
    if not kpis:
        return
    table = doc.add_table(rows=2, cols=len(kpis))
    _set_table_borders(table)
    for idx, (label, value) in enumerate(kpis):
        c0, c1 = table.rows[0].cells[idx], table.rows[1].cells[idx]
        _shade_cell(c0, "F1F5F9")
        _shade_cell(c1, "F8FAFC")
        r0 = c0.paragraphs[0].add_run(label)
        r0.font.size = Pt(8)
        r0.font.color.rgb = _SLATE
        r1 = c1.paragraphs[0].add_run(value)
        r1.bold = True
        r1.font.size = Pt(12)
        r1.font.color.rgb = _NAVY
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def _add_data_table(doc: Document, title: str, rows: list[dict[str, Any]], say: Say) -> None:
    heading = doc.add_paragraph()
    heading.paragraph_format.space_before = Pt(8)
    heading.paragraph_format.space_after = Pt(3)
    heading.paragraph_format.keep_with_next = True
    rh = heading.add_run(title)
    rh.bold = True
    rh.font.size = Pt(10.5)
    rh.font.color.rgb = _NAVY
    cols = list(rows[0].keys())[:MAX_COLS]
    _add_cells(doc, [[say(pretty(c)) for c in cols], *([format_value(c, row.get(c)) for c in cols] for row in rows[:MAX_ROWS])])
    if len(rows) > MAX_ROWS:
        p = doc.add_paragraph()
        r = p.add_run(shown_of(MAX_ROWS, len(rows), say))
        r.italic = True
        r.font.size = Pt(8.5)
        r.font.color.rgb = _SLATE


def _add_divider(doc: Document) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(6)
    p_pr = p._p.get_or_add_pPr()
    p_bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), "CBD5E1")
    p_bdr.append(bottom)
    p_pr.append(p_bdr)


def _add_footer(doc: Document, payload: dict[str, Any], scan: DisclosureScanResult | None = None) -> None:
    _add_divider(doc)
    for line in footer_lines(payload, scan):
        fp = doc.add_paragraph()
        fp.paragraph_format.space_after = Pt(2)
        rf = fp.add_run(line)
        rf.font.size = Pt(8)
        rf.font.color.rgb = _SLATE


def render_turn_docx(payload: dict[str, Any], *, allow_blocked: bool = False) -> bytes:
    """Build a cleanly formatted executive Word (.docx) document from an AgentTurn payload."""
    scan = checked_scan(payload, allow_blocked=allow_blocked)
    result, say = payload.get("result"), words_of(payload)
    figures = [(say(label), format_value(key, value)) for key, label, value in answer_figures(result)]
    tables = paper_tables(result, company_names(result), say)[:MAX_TABLES]

    doc = Document()
    for sec in doc.sections:
        sec.top_margin = Inches(0.75)
        sec.bottom_margin = Inches(0.75)
        sec.left_margin = Inches(0.8)
        sec.right_margin = Inches(0.8)
    doc.styles["Normal"].font.name = "Calibri"

    clean_q, fmt_label = clean_question(payload)

    eyebrow = doc.add_paragraph()
    eyebrow.paragraph_format.space_after = Pt(2)
    tags = [say("ARP v2 Research & Stewardship Brief"), today()]
    if fmt_label:
        tags.append(fmt_label)
    if payload.get("skill"):
        tags.append(f"Skill: {payload['skill']}")
    r_eye = eyebrow.add_run("  ·  ".join(tags))
    r_eye.font.size = Pt(8.5)
    r_eye.font.color.rgb = _SLATE

    title_p = doc.add_paragraph()
    title_p.paragraph_format.space_after = Pt(4)
    r_title = title_p.add_run(clean_q)
    r_title.bold = True
    r_title.font.size = Pt(16)
    r_title.font.color.rgb = _NAVY

    if badges(payload):
        bp = doc.add_paragraph()
        bp.paragraph_format.space_after = Pt(4)
        rb = bp.add_run("  |  ".join(badges(payload)))
        rb.bold = True
        rb.font.size = Pt(9)
        rb.font.color.rgb = _NAVY

    _add_divider(doc)
    _add_kpi_strip(doc, figures)
    if narrative_text(payload):
        _add_markdown_body(doc, narrative_text(payload), charts_of(result))
    for title, rows in tables:
        _add_data_table(doc, title, rows, say)
    _add_footer(doc, payload, scan)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
