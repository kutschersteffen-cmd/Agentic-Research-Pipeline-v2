"""Executive Word (.docx) exporter for ARP Agent turns (`POST /api/agent/turns/export-docx`).

Produces a cleanly laid-out, shareable brief with title, metadata strip, KPI summary cards,
formatted narrative (headings, bullets, bold runs), styled data table, and provenance / VOICE
compliance footer. Zero LLM calls."""
from __future__ import annotations

import io
import re
from datetime import UTC, datetime
from typing import Any

from docx import Document
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor

from arp.compliance.disclosure_guard import DisclosureScanResult, extract_turn_texts, scan_texts

_FORMAT_RE = re.compile(r"\s*\[Output format:\s*([^\]]+)\]\s*$")
_INLINE_RE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`)")
_NAVY = RGBColor(0x0F, 0x2B, 0x46)
_SLATE = RGBColor(0x47, 0x55, 0x69)
_INK = RGBColor(0x1E, 0x29, 0x3B)
_MAX_ROWS = 100
_MAX_COLS = 8


def _is_scalar(v: Any) -> bool:
    return v is None or isinstance(v, (str, int, float, bool))


def _cell_str(v: Any) -> str:
    if v is None:
        return "—"
    return str(v) if _is_scalar(v) else "…"


def _pretty(key: str) -> str:
    return key.replace("_", " ").title()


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


def _add_markdown_body(doc: Document, text: str) -> None:
    for raw in text.strip().splitlines():
        line = raw.strip()
        if not line:
            continue
        heading = re.match(r"^#{1,3}\s+(.+)$", line)
        if heading:
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(10)
            p.paragraph_format.space_after = Pt(3)
            run = p.add_run(heading.group(1))
            run.bold = True
            run.font.size = Pt(12)
            run.font.color.rgb = _NAVY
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


def _extract_kpis(result: Any) -> list[tuple[str, str]]:
    if not isinstance(result, dict):
        return []
    src = result.get("summary") if isinstance(result.get("summary"), dict) else result.get("portfolio_coverage")
    if not isinstance(src, dict):
        return []
    return [(_pretty(k), _cell_str(v)) for k, v in src.items() if _is_scalar(v) and v is not None][:6]


def _extract_rows(result: Any) -> list[dict[str, Any]]:
    if isinstance(result, list) and result and all(isinstance(r, dict) for r in result):
        return result
    if isinstance(result, dict):
        for val in result.values():
            if isinstance(val, list) and val and all(isinstance(r, dict) for r in val):
                return val
    return []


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


def _add_data_table(doc: Document, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    cols = list(rows[0].keys())[:_MAX_COLS]
    shown = rows[:_MAX_ROWS]
    table = doc.add_table(rows=len(shown) + 1, cols=len(cols))
    _set_table_borders(table)
    for j, col in enumerate(cols):
        cell = table.rows[0].cells[j]
        _shade_cell(cell, "0F2B46")
        run = cell.paragraphs[0].add_run(_pretty(col))
        run.bold = True
        run.font.size = Pt(8.5)
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    for i, row in enumerate(shown):
        tr = table.rows[i + 1]
        for j, col in enumerate(cols):
            cell = tr.cells[j]
            if i % 2 == 1:
                _shade_cell(cell, "F8FAFC")
            run = cell.paragraphs[0].add_run(_cell_str(row.get(col)))
            run.font.size = Pt(8.5)
            run.font.color.rgb = _INK
    if len(rows) > _MAX_ROWS:
        p = doc.add_paragraph()
        r = p.add_run(f"Showing first {_MAX_ROWS} of {len(rows)} rows.")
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


class DisclosureBlockedError(ValueError):
    """Raised when an AgentTurn export contains BLOCK-level public-disclosure wording."""

    def __init__(self, scan: DisclosureScanResult) -> None:
        self.scan = scan
        phrases = ", ".join(f"'{f.matched_text}' ({f.category})" for f in scan.blocked)
        super().__init__(f"Public disclosure language guard blocked export: {phrases}")


def _add_footer(
    doc: Document,
    payload: dict[str, Any],
    result: Any,
    scan: DisclosureScanResult | None = None,
) -> None:
    _add_divider(doc)
    meta = [f"Route: {payload.get('route') or 'read'}"]
    if payload.get("capability"):
        meta.append(f"Capability: {payload['capability']}")
    if payload.get("reason"):
        meta.append(f"Reason: {payload['reason']}")
    foot_lines = [" · ".join(meta)]
    if isinstance(result, dict):
        notes = []
        if isinstance(result.get("excluded_dialogues_count"), int):
            notes.append(f"{result['excluded_dialogues_count']} informational dialogues excluded")
        if isinstance(result.get("masked_l3_count"), int):
            notes.append(f"{result['masked_l3_count']} unvalidated L3+ claims withheld")
        if notes:
            foot_lines.append("VOICE Compliance Footnote: " + "; ".join(notes) + ".")
    if scan and scan.findings:
        flagged = "; ".join(f"[{f.severity}] '{f.matched_text}'" for f in scan.findings)
        foot_lines.append(f"Disclosure Language Review Notice: {flagged}.")
    for line in foot_lines:
        fp = doc.add_paragraph()
        fp.paragraph_format.space_after = Pt(2)
        rf = fp.add_run(line)
        rf.font.size = Pt(8)
        rf.font.color.rgb = _SLATE


def render_turn_docx(payload: dict[str, Any], *, allow_blocked: bool = False) -> bytes:
    """Build a cleanly formatted executive Word (.docx) document from an AgentTurn payload."""
    scan = scan_texts(extract_turn_texts(payload))
    if scan.has_block and not allow_blocked:
        raise DisclosureBlockedError(scan)

    doc = Document()
    for sec in doc.sections:
        sec.top_margin = Inches(0.75)
        sec.bottom_margin = Inches(0.75)
        sec.left_margin = Inches(0.8)
        sec.right_margin = Inches(0.8)
    doc.styles["Normal"].font.name = "Calibri"

    raw_q = str(payload.get("question") or "ARP Research Brief").strip()
    fmt_match = _FORMAT_RE.search(raw_q)
    fmt_label = fmt_match.group(1).strip() if fmt_match else None
    clean_q = _FORMAT_RE.sub("", raw_q).strip() or raw_q

    eyebrow = doc.add_paragraph()
    eyebrow.paragraph_format.space_after = Pt(2)
    tags = ["ARP v2 Research & Stewardship Brief", datetime.now(UTC).strftime("%Y-%m-%d")]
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

    badges: list[str] = []
    unverified = payload.get("narrative_unverified") or []
    if payload.get("narrative"):
        badges.append("Numbers Verified" if not unverified else f"Check Figures: {', '.join(str(x) for x in unverified)}")
    result = payload.get("result")
    if isinstance(result, dict) and result.get("audience") == "external":
        badges.append("External-Safe (audience=external)")
    if badges:
        bp = doc.add_paragraph()
        bp.paragraph_format.space_after = Pt(4)
        rb = bp.add_run("  |  ".join(badges))
        rb.bold = True
        rb.font.size = Pt(9)
        rb.font.color.rgb = _NAVY

    _add_divider(doc)
    _add_kpi_strip(doc, _extract_kpis(result))
    narrative = payload.get("narrative")
    if isinstance(narrative, str) and narrative.strip():
        _add_markdown_body(doc, narrative)
    elif isinstance(result, dict) and isinstance(result.get("answer_text"), str) and result["answer_text"].strip():
        _add_markdown_body(doc, result["answer_text"])
    _add_data_table(doc, _extract_rows(result))
    _add_footer(doc, payload, result, scan)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
