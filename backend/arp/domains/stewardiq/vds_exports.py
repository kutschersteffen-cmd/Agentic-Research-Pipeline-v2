"""Client-ready institutional Excel (.xlsx), PowerPoint (.pptx), Word (.docx), and PDF (.pdf)
exporters for StewardIQ Voting Analytics dashboards (spec stewardiq-voting-studio).

Typography: Calibri everywhere (native Calibri in Excel/PPTX/Word; metric-compatible
Carlito TrueType registered as Calibri in ReportLab PDF with clean Helvetica fallback).
Palette: ARPv2 Marine / Schneeweiss (#071426 Deep Navy, #1C5E63 Petrol Teal, #A9D8E2 Ice,
#F4F7FA Band, #D5DFE6 Hairline, #B42318 Dissent Crimson, #157347 Support Forest).
"""

from __future__ import annotations

import io
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from arp.domains.stewardiq.vds_analytics import (
    VotingFilter,
    get_overview,
    query_company_peer_benchmark,
    query_company_timeline,
    query_proposals,
    query_repeat_offenders,
    query_split_votes,
    query_widget,
)

FONT_NAME = "Calibri"
NAVY_HEX = "0B1F3A"
TEAL_HEX = "2E9AA6"
VIOLET_HEX = "6D4C9E"
MID_BLUE_HEX = "3B7DD8"
DARK_GREEN_HEX = "1E6B4B"
ICE_HEX = "A9D8E2"
BAND_HEX = "F4F7FA"
BORDER_HEX = "D5DFE6"
INK_HEX = "1B2A3A"
MUTED_HEX = "526577"
RED_HEX = "B8434A"
GREEN_HEX = "1E6B4B"
ROSE_BG = "FCEEEF"
MINT_BG = "ECFDF3"
AMBER_BG = "FEF6EB"

CHART_PALETTE: tuple[str, ...] = (
    NAVY_HEX,
    TEAL_HEX,
    VIOLET_HEX,
    MID_BLUE_HEX,
    DARK_GREEN_HEX,
    "C98A2E",
    RED_HEX,
    "5E748C",
)

_CARLITO_DIR = Path("/usr/share/fonts/truetype/crosextra")


def _safe_cell(value: Any) -> Any:
    """Guard spreadsheet strings against CSV/Excel formula injection."""
    if not isinstance(value, str):
        return value
    return f"'{value}" if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def _safe_sheet_name(title: str, used: set[str]) -> str:
    clean = re.sub(r"[\[\]:*?/\\]", " ", title).strip()[:28] or "Widget"
    cand = clean
    idx = 2
    while cand.lower() in used:
        cand = f"{clean[:25]} {idx}"
        idx += 1
    used.add(cand.lower())
    return cand


def _fmt_metric_value(val: Any, key: str) -> str:
    if isinstance(val, str):
        return val
    if key in ("dissent_rate", "share_pct", "for_rate"):
        return f"{float(val):.1f}%"
    if isinstance(val, int):
        return f"{val:,}"
    return f"{float(val):,.1f}"


def _filter_summary(flt: VotingFilter) -> str:
    parts: list[str] = ["Years: " + (", ".join(str(y) for y in flt.years) if flt.years else "All (2023–2026)")]
    if flt.countries:
        parts.append("Markets: " + ", ".join(flt.countries[:6]) + ("…" if len(flt.countries) > 6 else ""))
    if flt.meeting_types:
        parts.append("Meeting Types: " + ", ".join(flt.meeting_types))
    if flt.fund_families:
        parts.append("Legal Entity: " + ", ".join(flt.fund_families))
    if flt.fund_ids:
        parts.append(f"Selected Funds: {len(flt.fund_ids)} fund(s)")
    if flt.esg_pillars:
        parts.append("ESG Pillars: " + ", ".join(flt.esg_pillars))
    if flt.sponsors:
        parts.append("Sponsor: " + ", ".join(flt.sponsors))
    if flt.proposal_categories:
        parts.append("Categories: " + ", ".join(flt.proposal_categories[:3]))
    if flt.against_only:
        parts.append("Scope: Votes Against Management Only")
    if flt.search:
        parts.append(f"Search: {flt.search}")
    return "  |  ".join(parts)


def _executive_highlights(overview: dict[str, Any], widgets: list[dict[str, Any]]) -> list[str]:
    ov = overview
    lines = [
        f"Executed {ov['fund_meetings']:,} fund-level ballots across {ov['unique_meetings']:,} unique shareholder meetings in {ov['countries']} markets ({ov['active_funds']:,} active DWS funds).",
        f"Evaluated {ov['proposals']:,} resolutions ({ov['votable_proposals']:,} votable), voting against management on {ov['dissent_count']:,} items ({ov['dissent_rate_pct']:.1f}% dissent rate).",
        f"Disclosed structured DWS Corporate Governance & Proxy Voting Policy rationales on {ov['with_rationale']:,} items.",
    ]
    for w in widgets:
        if w["data"]["dimension"] == "proposal_category" and w["data"]["points"]:
            top = w["data"]["points"][0]
            lines.append(f"Largest resolution category: {top['label']} ({top['value']:,} proposals, {top['share_pct']:.1f}% share).")
            break
    return lines


def _append_company_export_widgets(
    session: Session, flt: VotingFilter, resolved_widgets: list[dict[str, Any]],
) -> None:
    tl = query_company_timeline(session, flt)
    ent_holdings = tl.get("legal_entity_holdings") or []
    if ent_holdings:
        pts = [
            {
                "label": e["legal_entity"],
                "value": e["fund_count"],
                "secondary": e["meetings_voted"],
                "share_pct": 0.0,
                "values": {"fund_count": e["fund_count"], "meetings_voted": e["meetings_voted"]},
            }
            for e in ent_holdings
        ]
        resolved_widgets.append({
            "spec": {"widget_id": "exp-co-holdings", "title": "DWS Legal Entities Holding Equity Positions", "subtitle": f"Legal entities & funds voting at {tl.get('company_name') or 'Company'}", "chart_type": "table"},
            "data": {"dimension": "legal_entity", "metric": "fund_count", "metrics": ["fund_count", "meetings_voted"], "columns": [{"key": "fund_count", "label": "Funds Holding Equity"}, {"key": "meetings_voted", "label": "Meetings Voted"}], "total": len(pts), "points": pts},
        })
    events = tl.get("events") or []
    if events:
        latest = events[-1]
        ag_pts = [
            {
                "label": f"#{it.get('item_number') or i + 1} {(it.get('proposal_text') or '')[:55]}",
                "value": 1 if it.get("voted_against_mgmt") else 0,
                "secondary": 0,
                "share_pct": 0.0,
                "values": {"dws_vote": (it.get("dws_vote") or "—").upper(), "guideline": f"§{it['policy_clause']}" if it.get("policy_clause") else "—"},
            }
            for i, it in enumerate((latest.get("agenda") or [])[:25])
        ]
        if ag_pts:
            resolved_widgets.append({
                "spec": {"widget_id": "exp-co-agenda", "title": f"Most Recent Meeting Agenda ({latest.get('meeting_date')})", "subtitle": f"DWS vote decisions & triggered guidelines for {tl.get('company_name') or 'Company'}", "chart_type": "table"},
                "data": {"dimension": "agenda_item", "metric": "dws_vote", "metrics": ["dws_vote", "guideline"], "columns": [{"key": "dws_vote", "label": "DWS Vote"}, {"key": "guideline", "label": "DWS Guideline"}], "total": len(ag_pts), "points": ag_pts},
            })
    peers = query_company_peer_benchmark(session, flt, company_name=tl.get("company_name") or None)
    worst = peers.get("worst_performers") or []
    if worst:
        p_pts = [
            {
                "label": r["company_name"],
                "value": r["dissent_rate_pct"],
                "secondary": r["dissent_count"],
                "share_pct": 0.0,
                "values": {"dissent_rate": r["dissent_rate_pct"], "dissent_count": r["dissent_count"], "vs_peer_pp": r["vs_peer_pp"]},
            }
            for r in worst[:10]
        ]
        resolved_widgets.append({
            "spec": {"widget_id": "exp-co-peers", "title": f"Company Peer Benchmark — {peers.get('peer_group_label')}", "subtitle": f"Peer Avg {peers.get('peer_avg_dissent_pct')}% · Median {peers.get('peer_median_dissent_pct')}%", "chart_type": "table"},
            "data": {"dimension": "company_name", "metric": "dissent_rate", "metrics": ["dissent_rate", "dissent_count", "vs_peer_pp"], "columns": [{"key": "dissent_rate", "label": "Against %"}, {"key": "dissent_count", "label": "Dissents"}, {"key": "vs_peer_pp", "label": "vs. Peer (pp)"}], "total": len(p_pts), "points": p_pts},
        })


def _append_exec_export_widgets(
    session: Session, flt: VotingFilter, resolved_widgets: list[dict[str, Any]],
) -> None:
    rep = query_repeat_offenders(session, flt, limit=12)
    rep_items = rep.get("items") or []
    if rep_items:
        pts = [
            {
                "label": f"{r['company_name']} (§{r['policy_clause']})",
                "value": r["streak_years"],
                "secondary": r["latest_year"],
                "share_pct": 0.0,
                "values": {"streak_years": r["streak_years"], "latest_year": r["latest_year"]},
            }
            for r in rep_items
        ]
        resolved_widgets.append({
            "spec": {"widget_id": "exp-repeat-offenders", "title": "Portfolio Repeat Offenders & Remediation Rate", "subtitle": f"Remediation Rate: {rep.get('remediation_rate_pct')}% ({rep.get('remediated_count')}/{rep.get('evaluated_transitions')} transitions)", "chart_type": "table"},
            "data": {"dimension": "company_guideline", "metric": "streak_years", "metrics": ["streak_years", "latest_year"], "columns": [{"key": "streak_years", "label": "Consecutive Yrs"}, {"key": "latest_year", "label": "Latest Year"}], "total": len(pts), "points": pts},
        })
    splits = query_split_votes(session, flt, limit=12)
    split_items = splits.get("items") or []
    if split_items:
        s_pts = [
            {
                "label": f"{r['company_name']} #{r['item_number']} ({r['meeting_date']})",
                "value": len(r.get("votes_by_entity") or {}),
                "secondary": 0,
                "share_pct": 0.0,
                "values": {"entities": ", ".join(f"{k}: {v}" for k, v in (r.get("votes_by_entity") or {}).items())},
            }
            for r in split_items
        ]
        resolved_widgets.append({
            "spec": {"widget_id": "exp-split-votes", "title": "Cross-Entity Split-Vote Summary", "subtitle": f"Cross-entity alignment: {splits.get('alignment_pct')}% ({splits.get('split_count')} split resolutions)", "chart_type": "table"},
            "data": {"dimension": "resolution", "metric": "entities", "metrics": ["entities"], "columns": [{"key": "entities", "label": "Entity Votes"}], "total": len(s_pts), "points": s_pts},
        })


def collect_export_bundle(
    session: Session,
    dashboard: dict[str, Any],
    flt: VotingFilter,
    *,
    proposal_limit: int = 500,
) -> dict[str, Any]:
    """Resolve KPIs, all widget series, specialized dossier sections, highlights, and sample proposals for export."""
    overview = get_overview(session, flt)
    resolved_widgets: list[dict[str, Any]] = []
    for w in dashboard.get("widgets") or []:
        data = query_widget(
            session,
            flt,
            dimension=w["dimension"],
            metric=w["metric"],
            metrics=w.get("metrics") or None,
            limit=int(w.get("limit") or 12),
            sort_dir=w.get("sort_dir") or "desc",
        )
        resolved_widgets.append({"spec": w, "data": data})

    dash_id = dashboard.get("dashboard_id") or ""
    if dash_id == "preset-company-analytics" or flt.companies:
        _append_company_export_widgets(session, flt, resolved_widgets)
    elif dash_id == "preset-executive-overview":
        _append_exec_export_widgets(session, flt, resolved_widgets)

    proposals = query_proposals(session, flt, limit=proposal_limit, offset=0)
    return {
        "title": dashboard.get("name") or "DWS Investment GmbH Voting Report",
        "description": dashboard.get("description") or "",
        "generated_at": datetime.now(UTC).strftime("%d %b %Y, %H:%M UTC"),
        "filter_summary": _filter_summary(flt),
        "overview": overview,
        "highlights": _executive_highlights(overview, resolved_widgets),
        "widgets": resolved_widgets,
        "proposals": proposals["items"],
        "proposals_total": proposals["total"],
    }


# ---------------------------------------------------------------------------
# 1. EXCEL (.xlsx) — Client-Ready Institutional Workbook (Calibri everywhere)
# ---------------------------------------------------------------------------

def _xlsx_styles() -> dict[str, Any]:
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    thin = Side(style="thin", color=BORDER_HEX)
    teal_med = Side(style="medium", color=TEAL_HEX)
    return {
        "navy_fill": PatternFill("solid", fgColor=NAVY_HEX),
        "teal_fill": PatternFill("solid", fgColor=TEAL_HEX),
        "band_fill": PatternFill("solid", fgColor=BAND_HEX),
        "mint_fill": PatternFill("solid", fgColor=MINT_BG),
        "rose_fill": PatternFill("solid", fgColor=ROSE_BG),
        "amber_fill": PatternFill("solid", fgColor=AMBER_BG),
        "banner_font": Font(name=FONT_NAME, size=16, bold=True, color="FFFFFF"),
        "sub_banner_font": Font(name=FONT_NAME, size=10, color=ICE_HEX),
        "section_font": Font(name=FONT_NAME, size=11, bold=True, color=NAVY_HEX),
        "hdr_font": Font(name=FONT_NAME, size=10, bold=True, color="FFFFFF"),
        "body_font": Font(name=FONT_NAME, size=10, color=INK_HEX),
        "bold_font": Font(name=FONT_NAME, size=10, bold=True, color=NAVY_HEX),
        "muted_font": Font(name=FONT_NAME, size=9, italic=True, color=MUTED_HEX),
        "for_font": Font(name=FONT_NAME, size=10, bold=True, color=GREEN_HEX),
        "against_font": Font(name=FONT_NAME, size=10, bold=True, color=RED_HEX),
        "left": Alignment(horizontal="left", vertical="center", wrap_text=True),
        "right": Alignment(horizontal="right", vertical="center"),
        "top_left": Alignment(horizontal="left", vertical="top", wrap_text=True),
        "row_border": Border(bottom=thin),
        "hdr_border": Border(bottom=teal_med),
    }


def _xlsx_banner(ws: Any, title: str, subtitle: str, ncols: int, st: dict[str, Any]) -> None:
    span = max(ncols, 4)
    ws.views.sheetView[0].showGridLines = False
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=span)
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=span)
    ws.row_dimensions[1].height = 30
    ws.row_dimensions[2].height = 20
    for c in range(1, span + 1):
        ws.cell(row=1, column=c).fill = st["navy_fill"]
        ws.cell(row=2, column=c).fill = st["navy_fill"]
        ws.cell(row=2, column=c).border = st["hdr_border"]
    c1 = ws.cell(row=1, column=1, value=_safe_cell(title))
    c1.font = st["banner_font"]
    c1.alignment = st["left"]
    c2 = ws.cell(row=2, column=1, value=_safe_cell(subtitle))
    c2.font = st["sub_banner_font"]
    c2.alignment = st["left"]


def _xlsx_header_row(ws: Any, row_idx: int, headers: list[str], st: dict[str, Any], right_from: int = 2) -> None:
    ws.row_dimensions[row_idx].height = 24
    for col, text in enumerate(headers, start=1):
        c = ws.cell(row=row_idx, column=col, value=_safe_cell(text))
        c.fill = st["navy_fill"]
        c.font = st["hdr_font"]
        c.border = st["hdr_border"]
        c.alignment = st["right"] if col >= right_from else st["left"]


def _autofit_xlsx(ws: Any, max_width: int = 46) -> None:
    from openpyxl.utils import get_column_letter

    for col in ws.columns:
        col_idx = col[0].column
        width = max((len(str(c.value or "")) for c in col if c.row > 2), default=12)
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(width + 4, 13), max_width)


def _xlsx_exec_sheet(wb: Any, bundle: dict[str, Any], used: set[str], st: dict[str, Any]) -> None:
    ws = wb.active
    ws.title = _safe_sheet_name("Executive Summary", used)
    _xlsx_banner(ws, bundle["title"], f"DWS Investment GmbH (ISS VDS)  ·  {bundle['filter_summary']}  ·  {bundle['generated_at']}", 4, st)

    ws.cell(row=4, column=1, value="Key Stewardship Metrics").font = st["section_font"]
    _xlsx_header_row(ws, 5, ["Metric", "Value", "Context"], st, right_from=2)
    ov = bundle["overview"]
    kpi_rows = [
        ("Unique Shareholder Meetings", ov["unique_meetings"], f"Across {ov['countries']} global markets"),
        ("Fund × Meeting Ballots", ov["fund_meetings"], f"{ov['active_funds']} active DWS funds"),
        ("Proposals Analysed", ov["proposals"], f"{ov['votable_proposals']:,} votable resolutions"),
        ("Votes Against Management", ov["dissent_count"], "Against, Abstain, and Withhold"),
        ("Dissent Rate (%)", ov["dissent_rate_pct"], "Share of votable resolutions"),
        ("Policy Rationales Disclosed", ov["with_rationale"], "Citing DWS Proxy Voting Guidelines"),
    ]
    for idx, (label, val, note) in enumerate(kpi_rows, start=6):
        ws.row_dimensions[idx].height = 20
        c1 = ws.cell(row=idx, column=1, value=_safe_cell(label))
        c2 = ws.cell(row=idx, column=2, value=val)
        c3 = ws.cell(row=idx, column=3, value=_safe_cell(note))
        c1.font, c2.font, c3.font = st["body_font"], st["bold_font"], st["muted_font"]
        c1.alignment, c2.alignment, c3.alignment = st["left"], st["right"], st["left"]
        c2.number_format = '0.0"%"' if isinstance(val, float) else "#,##0"
        for c in (c1, c2, c3):
            c.border = st["row_border"]
            if idx % 2 == 0:
                c.fill = st["band_fill"]

    h_row = 14
    ws.cell(row=h_row, column=1, value="Executive Highlights").font = st["section_font"]
    for offset, line in enumerate(bundle["highlights"], start=1):
        r = h_row + offset
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4)
        cell = ws.cell(row=r, column=1, value=_safe_cell(f"•  {line}"))
        cell.font = st["body_font"]
        cell.alignment = st["left"]
        ws.row_dimensions[r].height = 20
    ws.freeze_panes = "A6"
    _autofit_xlsx(ws)


def _xlsx_widget_sheet(wb: Any, w: dict[str, Any], used: set[str], st: dict[str, Any]) -> None:
    from openpyxl.chart import BarChart, Reference
    from openpyxl.utils import get_column_letter

    spec, data = w["spec"], w["data"]
    cols = data.get("columns") or [{"key": data["metric"], "label": data["metric"].replace("_", " ").title()}]
    ncols = 1 + len(cols)
    ws = wb.create_sheet(title=_safe_sheet_name(spec["title"], used))
    _xlsx_banner(ws, spec["title"], spec.get("subtitle") or "DWS Investment GmbH · ISS VDS Analytics", max(ncols, 5), st)
    _xlsx_header_row(ws, 4, [data["dimension"].replace("_", " ").title(), *[c["label"] for c in cols]], st, right_from=2)

    for idx, pt in enumerate(data["points"], start=5):
        ws.row_dimensions[idx].height = 19
        c0 = ws.cell(row=idx, column=1, value=_safe_cell(pt["label"]))
        c0.font, c0.alignment, c0.border = st["body_font"], st["left"], st["row_border"]
        if idx % 2 == 0:
            c0.fill = st["band_fill"]
        vals_map = pt.get("values") or {data["metric"]: pt["value"]}
        for ci, col in enumerate(cols, start=2):
            v = vals_map.get(col["key"], 0)
            cell = ws.cell(row=idx, column=ci, value=v)
            cell.font, cell.alignment, cell.border = st["body_font"], st["right"], st["row_border"]
            cell.number_format = '0.0"%"' if col["key"] in ("dissent_rate", "share_pct", "for_rate") else "#,##0"
            if idx % 2 == 0:
                cell.fill = st["band_fill"]

    if data["points"]:
        chart = BarChart()
        chart.type = "bar" if spec.get("chart_type") == "hbar" else "col"
        chart.title = spec["title"]
        chart.style = 10
        chart.legend = None if len(cols) == 1 else chart.legend
        max_chart_col = min(ncols, 3)
        data_ref = Reference(ws, min_col=2, max_col=max_chart_col, min_row=4, max_row=4 + len(data["points"]))
        cats_ref = Reference(ws, min_col=1, min_row=5, max_row=4 + len(data["points"]))
        chart.add_data(data_ref, titles_from_data=True)
        chart.set_categories(cats_ref)
        for s_idx, series in enumerate(chart.series):
            series.graphicalProperties.solidFill = CHART_PALETTE[s_idx % len(CHART_PALETTE)]
        chart.width = 18
        chart.height = 10.5
        ws.add_chart(chart, f"{get_column_letter(ncols + 2)}4")

    ws.freeze_panes = "A5"
    _autofit_xlsx(ws)


def _xlsx_proposals_sheet(wb: Any, bundle: dict[str, Any], used: set[str], st: dict[str, Any]) -> None:
    ws = wb.create_sheet(title=_safe_sheet_name("Proposals & Rationales", used))
    headers = [
        "Year", "Date", "Company", "Country", "ESG", "Sponsor", "Category",
        "Item", "Proposal", "Mgmt Rec", "DWS Vote", "Clause", "DWS Policy Rationale",
    ]
    _xlsx_banner(ws, "Filtered Proposals & DWS Policy Rationales", f"Showing {len(bundle['proposals'])} of {bundle['proposals_total']:,} matching resolutions", len(headers), st)
    _xlsx_header_row(ws, 4, headers, st, right_from=99)

    for idx, r in enumerate(bundle["proposals"], start=5):
        vals = [
            r["year"], _safe_cell(r["meeting_date"]), _safe_cell(r["company_name"]), _safe_cell(r["country"]),
            _safe_cell(r.get("esg_pillar", "G")), _safe_cell(r.get("sponsor", "Management")),
            _safe_cell(r.get("proposal_category", "")), _safe_cell(r["item_number"]), _safe_cell(r["proposal_text"]),
            _safe_cell(r["mgmt_rec"]), _safe_cell(r["dws_vote"]),
            _safe_cell(f"§{r['policy_clause']}" if r["policy_clause"] else "—"), _safe_cell(r["rationale"]),
        ]
        for ci, v in enumerate(vals, start=1):
            c = ws.cell(row=idx, column=ci, value=v)
            c.font = st["body_font"]
            c.alignment = st["top_left"]
            c.border = st["row_border"]
            if idx % 2 == 0:
                c.fill = st["band_fill"]
        vote_cell = ws.cell(row=idx, column=11)
        v_low = str(r["dws_vote"]).lower()
        if v_low == "for":
            vote_cell.fill, vote_cell.font = st["mint_fill"], st["for_font"]
        elif v_low in ("against", "withhold"):
            vote_cell.fill, vote_cell.font = st["rose_fill"], st["against_font"]
        elif v_low == "abstain":
            vote_cell.fill = st["amber_fill"]
    ws.freeze_panes = "A5"
    _autofit_xlsx(ws, max_width=48)


def build_excel(bundle: dict[str, Any]) -> bytes:
    """Build a client-ready multi-sheet institutional Excel (.xlsx) workbook in Calibri."""
    import openpyxl

    wb = openpyxl.Workbook()
    used: set[str] = set()
    st = _xlsx_styles()
    _xlsx_exec_sheet(wb, bundle, used, st)
    for w in bundle["widgets"]:
        _xlsx_widget_sheet(wb, w, used, st)
    _xlsx_proposals_sheet(wb, bundle, used, st)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 2. POWERPOINT (.pptx) — Executive 16:9 Client Deck (Calibri everywhere)
# ---------------------------------------------------------------------------

def _pptx_style_run(run: Any, size_pt: int, color: Any, *, bold: bool = False, italic: bool = False) -> None:
    from pptx.util import Pt

    run.font.name = FONT_NAME
    run.font.size = Pt(size_pt)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = color


def _pptx_add_chrome(slide: Any, title: str, subtitle: str, slide_num: int, total_slides: int) -> None:
    from pptx.dml.color import RGBColor
    from pptx.util import Inches

    navy = RGBColor(0x07, 0x14, 0x26)
    teal = RGBColor(0x1C, 0x5E, 0x63)
    muted = RGBColor(0x52, 0x65, 0x77)
    line_col = RGBColor(0xD5, 0xDF, 0xE6)

    # Top Teal accent bar
    bar = slide.shapes.add_shape(1, Inches(0), Inches(0), Inches(13.333), Inches(0.08))
    bar.fill.solid()
    bar.fill.fore_color.rgb = teal
    bar.line.fill.background()

    # Title + Subtitle
    tb = slide.shapes.add_textbox(Inches(0.65), Inches(0.28), Inches(12.0), Inches(0.92))
    tf = tb.text_frame
    tf.word_wrap = True
    p0 = tf.paragraphs[0]
    p0.text = title
    _pptx_style_run(p0.runs[0], 22, navy, bold=True)
    if subtitle:
        p1 = tf.add_paragraph()
        p1.text = subtitle
        _pptx_style_run(p1.runs[0], 11, muted)

    # Bottom hairline + footer
    foot_line = slide.shapes.add_shape(1, Inches(0.65), Inches(7.05), Inches(12.03), Inches(0.015))
    foot_line.fill.solid()
    foot_line.fill.fore_color.rgb = line_col
    foot_line.line.fill.background()

    ft = slide.shapes.add_textbox(Inches(0.65), Inches(7.10), Inches(10.0), Inches(0.3))
    fp = ft.text_frame.paragraphs[0]
    fp.text = "DWS Investment GmbH  ·  StewardIQ ProxyDesk Institutional Voting Report  ·  Source: ISS VDS (customerID 4585)"
    _pptx_style_run(fp.runs[0], 9, muted)

    pg = slide.shapes.add_textbox(Inches(11.3), Inches(7.10), Inches(1.4), Inches(0.3))
    pp = pg.text_frame.paragraphs[0]
    pp.text = f"Slide {slide_num} of {total_slides}"
    _pptx_style_run(pp.runs[0], 9, muted)


def _pptx_cover_slide(prs: Any, bundle: dict[str, Any]) -> None:
    from pptx.dml.color import RGBColor
    from pptx.util import Inches

    navy = RGBColor(0x07, 0x14, 0x26)
    teal = RGBColor(0x1C, 0x5E, 0x63)
    ice = RGBColor(0xA9, 0xD8, 0xE2)
    white = RGBColor(0xFF, 0xFF, 0xFF)
    slate = RGBColor(0xA8, 0xB0, 0xBD)

    sl = prs.slides.add_slide(prs.slide_layouts[6])
    sl.background.fill.solid()
    sl.background.fill.fore_color.rgb = navy

    # Left vertical Petrol Teal stripe
    stripe = sl.shapes.add_shape(1, Inches(0), Inches(0), Inches(0.35), Inches(7.5))
    stripe.fill.solid()
    stripe.fill.fore_color.rgb = teal
    stripe.line.fill.background()

    tb = sl.shapes.add_textbox(Inches(1.0), Inches(1.75), Inches(11.2), Inches(3.8))
    tf = tb.text_frame
    tf.word_wrap = True
    p0 = tf.paragraphs[0]
    p0.text = "STEWARDIQ  ·  DWS INVESTMENT GMBH PROXY VOTING"
    _pptx_style_run(p0.runs[0], 12, ice, bold=True)

    p1 = tf.add_paragraph()
    p1.text = bundle["title"]
    _pptx_style_run(p1.runs[0], 38, white, bold=True)

    p2 = tf.add_paragraph()
    p2.text = bundle["filter_summary"]
    _pptx_style_run(p2.runs[0], 13, slate)

    ft = sl.shapes.add_textbox(Inches(1.0), Inches(6.5), Inches(11.2), Inches(0.5))
    fp = ft.text_frame.paragraphs[0]
    fp.text = f"Client-Ready Stewardship Report  ·  Source: ISS Vote Disclosure Service  ·  Generated {bundle['generated_at']}"
    _pptx_style_run(fp.runs[0], 10, slate)


def _pptx_scorecard_slide(prs: Any, bundle: dict[str, Any], slide_num: int, total_slides: int) -> None:
    from pptx.dml.color import RGBColor
    from pptx.util import Inches

    navy = RGBColor(0x07, 0x14, 0x26)
    teal = RGBColor(0x1C, 0x5E, 0x63)
    ink = RGBColor(0x1B, 0x2A, 0x3A)
    muted = RGBColor(0x52, 0x65, 0x77)
    band = RGBColor(0xF4, 0xF7, 0xFA)
    edge = RGBColor(0xD5, 0xDF, 0xE6)

    sl = prs.slides.add_slide(prs.slide_layouts[6])
    _pptx_add_chrome(sl, "Executive Stewardship Scorecard", bundle["filter_summary"], slide_num, total_slides)

    ov = bundle["overview"]
    kpis = [
        ("Unique Meetings", f"{ov['unique_meetings']:,}", f"{ov['countries']} global markets"),
        ("Fund × Meetings", f"{ov['fund_meetings']:,}", f"{ov['active_funds']} active DWS funds"),
        ("Proposals Analysed", f"{ov['proposals']:,}", f"{ov['votable_proposals']:,} votable items"),
        ("Votes Against Mgmt", f"{ov['dissent_rate_pct']:.1f}%", f"{ov['dissent_count']:,} dissents · {ov['with_rationale']:,} rationales"),
    ]
    for idx, (lbl, val, sub) in enumerate(kpis):
        left = Inches(0.65 + idx * 3.06)
        card = sl.shapes.add_shape(1, left, Inches(1.45), Inches(2.86), Inches(1.85))
        card.fill.solid()
        card.fill.fore_color.rgb = band
        card.line.color.rgb = edge
        accent = sl.shapes.add_shape(1, left, Inches(1.45), Inches(2.86), Inches(0.08))
        accent.fill.solid()
        accent.fill.fore_color.rgb = teal if idx < 3 else RGBColor(0xB4, 0x23, 0x18)
        accent.line.fill.background()

        tb = sl.shapes.add_textbox(left + Inches(0.18), Inches(1.68), Inches(2.5), Inches(1.5))
        tf = tb.text_frame
        tf.word_wrap = True
        p0 = tf.paragraphs[0]
        p0.text = lbl.upper()
        _pptx_style_run(p0.runs[0], 9, muted, bold=True)
        p1 = tf.add_paragraph()
        p1.text = val
        _pptx_style_run(p1.runs[0], 28, navy, bold=True)
        p2 = tf.add_paragraph()
        p2.text = sub
        _pptx_style_run(p2.runs[0], 10, teal)

    # Executive Highlights Callout Box
    box = sl.shapes.add_shape(1, Inches(0.65), Inches(3.65), Inches(12.03), Inches(3.05))
    box.fill.solid()
    box.fill.fore_color.rgb = band
    box.line.color.rgb = edge
    htb = sl.shapes.add_textbox(Inches(0.9), Inches(3.85), Inches(11.5), Inches(2.7))
    htf = htb.text_frame
    htf.word_wrap = True
    h0 = htf.paragraphs[0]
    h0.text = "KEY STEWARDSHIP HIGHLIGHTS"
    _pptx_style_run(h0.runs[0], 11, teal, bold=True)
    for line in bundle["highlights"]:
        hp = htf.add_paragraph()
        hp.text = f"•  {line}"
        _pptx_style_run(hp.runs[0], 13, ink)


def _pptx_widget_slide(prs: Any, w: dict[str, Any], slide_num: int, total_slides: int) -> None:
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches, Pt

    navy = RGBColor(0x0B, 0x1F, 0x3A)
    ink = RGBColor(0x1B, 0x2A, 0x3A)
    white = RGBColor(0xFF, 0xFF, 0xFF)
    band = RGBColor(0xF4, 0xF7, 0xFA)

    spec, data = w["spec"], w["data"]
    pts = data["points"][:10]
    cols = data.get("columns") or [{"key": data["metric"], "label": data["metric"].replace("_", " ").title()}]

    sl = prs.slides.add_slide(prs.slide_layouts[6])
    _pptx_add_chrome(sl, spec["title"], spec.get("subtitle") or "", slide_num, total_slides)

    # Left: native editable chart
    chart_data = CategoryChartData()
    chart_data.categories = [str(pt["label"])[:32] for pt in pts]
    primary_col = cols[0]
    chart_data.add_series(
        primary_col["label"],
        [float((pt.get("values") or {}).get(primary_col["key"], pt["value"])) for pt in pts],
    )
    ctype_map = {
        "hbar": XL_CHART_TYPE.BAR_CLUSTERED,
        "line": XL_CHART_TYPE.LINE_MARKERS,
        "bar": XL_CHART_TYPE.COLUMN_CLUSTERED,
        "donut": XL_CHART_TYPE.DOUGHNUT,
        "stacked": XL_CHART_TYPE.BAR_CLUSTERED,
        "table": XL_CHART_TYPE.BAR_CLUSTERED,
    }
    xl_type = ctype_map.get(spec.get("chart_type", "bar"), XL_CHART_TYPE.COLUMN_CLUSTERED)
    chart = sl.shapes.add_chart(xl_type, Inches(0.65), Inches(1.35), Inches(7.55), Inches(5.4), chart_data).chart
    chart.has_legend = xl_type == XL_CHART_TYPE.DOUGHNUT
    chart.font.name = FONT_NAME
    chart.font.size = Pt(10)
    if chart.series:
        series = chart.series[0]
        if xl_type == XL_CHART_TYPE.DOUGHNUT:
            for p_idx, point in enumerate(series.points):
                hx = CHART_PALETTE[p_idx % len(CHART_PALETTE)]
                point.format.fill.solid()
                point.format.fill.fore_color.rgb = RGBColor(int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16))
        else:
            hx = CHART_PALETTE[(slide_num - 2) % 5]
            series.format.fill.solid()
            series.format.fill.fore_color.rgb = RGBColor(int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16))

    # Right: compact multi-column executive table (top 8 rows, up to 3 metrics)
    t_cols = cols[:2]
    top_rows = pts[:8]
    tbl = sl.shapes.add_table(len(top_rows) + 1, 1 + len(t_cols), Inches(8.4), Inches(1.4), Inches(4.28), Inches(5.2)).table
    hdrs = [data["dimension"].replace("_", " ").title(), *[c["label"][:14] for c in t_cols]]
    for ci, h_txt in enumerate(hdrs):
        cell = tbl.cell(0, ci)
        cell.text = h_txt
        cell.fill.solid()
        cell.fill.fore_color.rgb = navy
        _pptx_style_run(cell.text_frame.paragraphs[0].runs[0], 9, white, bold=True)
    for ri, pt in enumerate(top_rows, start=1):
        vals_map = pt.get("values") or {data["metric"]: pt["value"]}
        row_vals = [str(pt["label"])[:26], *[_fmt_metric_value(vals_map.get(c["key"], 0), c["key"]) for c in t_cols]]
        for ci, v_txt in enumerate(row_vals):
            cell = tbl.cell(ri, ci)
            cell.text = v_txt
            if ri % 2 == 0:
                cell.fill.solid()
                cell.fill.fore_color.rgb = band
            _pptx_style_run(cell.text_frame.paragraphs[0].runs[0], 9, ink, bold=(ci == 1))


def _pptx_dissents_slide(prs: Any, dissents: list[dict[str, Any]], slide_num: int, total_slides: int) -> None:
    from pptx.dml.color import RGBColor
    from pptx.util import Inches

    navy = RGBColor(0x07, 0x14, 0x26)
    ink = RGBColor(0x1B, 0x2A, 0x3A)
    red = RGBColor(0xB4, 0x23, 0x18)
    white = RGBColor(0xFF, 0xFF, 0xFF)
    band = RGBColor(0xF4, 0xF7, 0xFA)

    sl = prs.slides.add_slide(prs.slide_layouts[6])
    _pptx_add_chrome(sl, "Selected Votes Against Management & Policy Rationales", "Representative 2026 dissents citing DWS Corporate Governance & Proxy Voting Guidelines", slide_num, total_slides)

    rows = dissents[:8]
    tbl = sl.shapes.add_table(len(rows) + 1, 6, Inches(0.65), Inches(1.35), Inches(12.03), Inches(5.45)).table
    for ci, name in enumerate(["ESG / Sponsor", "Issuer", "Date", "Vote", "Clause", "Proposal & DWS Policy Rationale"]):
        cell = tbl.cell(0, ci)
        cell.text = name
        cell.fill.solid()
        cell.fill.fore_color.rgb = navy
        _pptx_style_run(cell.text_frame.paragraphs[0].runs[0], 9, white, bold=True)
    for ri, item in enumerate(rows, start=1):
        vals = [
            f"{item.get('esg_pillar', 'G')} · {item.get('sponsor', 'Mgmt')[:4]}",
            f"{item['company_name']} ({item['country']})",
            item["meeting_date"],
            item["dws_vote"],
            f"§{item['policy_clause']}" if item["policy_clause"] else "—",
            f"{item['proposal_text'][:70]} — {item['rationale'][:105]}",
        ]
        for ci, v in enumerate(vals):
            cell = tbl.cell(ri, ci)
            cell.text = v
            if ri % 2 == 0:
                cell.fill.solid()
                cell.fill.fore_color.rgb = band
            _pptx_style_run(cell.text_frame.paragraphs[0].runs[0], 9, red if ci == 3 else ink, bold=(ci in (3, 4)))


def build_pptx(bundle: dict[str, Any]) -> bytes:
    """Build a client-ready 16:9 PowerPoint (.pptx) deck in Calibri with native charts and summary cards."""
    try:
        from pptx import Presentation
        from pptx.util import Inches
    except ImportError as exc:
        raise RuntimeError("PowerPoint export requires the optional 'reporting' extra (python-pptx).") from exc

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    active_widgets = [w for w in bundle["widgets"] if w["data"]["points"]]
    dissents = [p for p in bundle["proposals"] if p["voted_against_mgmt"]][:8]
    total_slides = 2 + len(active_widgets) + (1 if dissents else 0)

    _pptx_cover_slide(prs, bundle)
    _pptx_scorecard_slide(prs, bundle, 2, total_slides)
    for idx, w in enumerate(active_widgets, start=3):
        _pptx_widget_slide(prs, w, idx, total_slides)
    if dissents:
        _pptx_dissents_slide(prs, dissents, total_slides, total_slides)

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 3. WORD (.docx) — Board & Client Stewardship Report (Calibri everywhere)
# ---------------------------------------------------------------------------

def _docx_shade_cell(cell: Any, fill_hex: str) -> None:
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls

    cell._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))


def _docx_cell_text(cell: Any, text: str, *, size_pt: int = 9, bold: bool = False, color_rgb: Any = None, right: bool = False) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    cell.text = ""
    p = cell.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT if right else WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(2)
    run = p.add_run(text)
    run.font.name = FONT_NAME
    run.font.size = Pt(size_pt)
    run.bold = bold
    if color_rgb is not None:
        run.font.color.rgb = color_rgb


def _docx_table_borders(table: Any) -> None:
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls

    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="4" w:space="0" w:color="{NAVY_HEX}"/>'
        f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="{NAVY_HEX}"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{BORDER_HEX}"/>'
        '<w:left w:val="none"/><w:right w:val="none"/><w:insideV w:val="none"/>'
        "</w:tblBorders>"
    )
    table._tbl.tblPr.append(borders)


def _docx_widget_tables(doc: Any, widgets: list[dict[str, Any]], colors_map: dict[str, Any]) -> None:
    from docx.shared import Pt

    for w in widgets:
        spec, data = w["spec"], w["data"]
        cols = data.get("columns") or [{"key": data["metric"], "label": data["metric"].replace("_", " ").title()}]
        wh = doc.add_heading(spec["title"], level=2)
        for r in wh.runs:
            r.font.name, r.font.color.rgb = FONT_NAME, colors_map["teal"]
        if spec.get("subtitle"):
            sp = doc.add_paragraph(spec["subtitle"])
            sp.runs[0].font.name, sp.runs[0].font.size, sp.runs[0].font.color.rgb = FONT_NAME, Pt(9), colors_map["muted"]

        tbl = doc.add_table(rows=1, cols=1 + len(cols))
        _docx_table_borders(tbl)
        _docx_shade_cell(tbl.rows[0].cells[0], NAVY_HEX)
        _docx_cell_text(tbl.rows[0].cells[0], data["dimension"].replace("_", " ").title(), size_pt=9, bold=True, color_rgb=colors_map["white"])
        for ci, col in enumerate(cols, start=1):
            _docx_shade_cell(tbl.rows[0].cells[ci], NAVY_HEX)
            _docx_cell_text(tbl.rows[0].cells[ci], col["label"], size_pt=9, bold=True, color_rgb=colors_map["white"], right=True)
        for r_idx, pt in enumerate(data["points"][:15]):
            row = tbl.add_row().cells
            if r_idx % 2 == 1:
                for c in row:
                    _docx_shade_cell(c, BAND_HEX)
            _docx_cell_text(row[0], str(pt["label"]), size_pt=9, color_rgb=colors_map["ink"])
            vals_map = pt.get("values") or {data["metric"]: pt["value"]}
            for ci, col in enumerate(cols, start=1):
                v = vals_map.get(col["key"], 0)
                _docx_cell_text(row[ci], _fmt_metric_value(v, col["key"]), size_pt=9, color_rgb=colors_map["ink"], right=True)


def _docx_dissents_section(doc: Any, dissents: list[dict[str, Any]], colors_map: dict[str, Any]) -> None:
    if not dissents:
        return
    h3 = doc.add_heading("3. Selected Votes Against Management & DWS Policy Rationales", level=1)
    for r in h3.runs:
        r.font.name, r.font.color.rgb = FONT_NAME, colors_map["navy"]
    dtbl = doc.add_table(rows=1, cols=6)
    _docx_table_borders(dtbl)
    for ci, title in enumerate(["ESG / Sponsor", "Issuer", "Date", "Vote", "Clause", "Proposal & Rationale"]):
        _docx_shade_cell(dtbl.rows[0].cells[ci], NAVY_HEX)
        _docx_cell_text(dtbl.rows[0].cells[ci], title, size_pt=8.5, bold=True, color_rgb=colors_map["white"])
    for r_idx, item in enumerate(dissents):
        row = dtbl.add_row().cells
        if r_idx % 2 == 1:
            for c in row:
                _docx_shade_cell(c, BAND_HEX)
        _docx_cell_text(row[0], f"{item.get('esg_pillar', 'G')} · {item.get('sponsor', 'Mgmt')}", size_pt=8.5, color_rgb=colors_map["muted"])
        _docx_cell_text(row[1], f"{item['company_name']} ({item['country']})", size_pt=8.5, bold=True, color_rgb=colors_map["navy"])
        _docx_cell_text(row[2], item["meeting_date"], size_pt=8.5, color_rgb=colors_map["muted"])
        _docx_cell_text(row[3], item["dws_vote"], size_pt=8.5, bold=True, color_rgb=colors_map["red"])
        _docx_cell_text(row[4], f"§{item['policy_clause']}" if item["policy_clause"] else "—", size_pt=8.5, bold=True, color_rgb=colors_map["teal"])
        _docx_cell_text(row[5], f"{item['proposal_text']}\n{item['rationale'][:200]}", size_pt=8.5, color_rgb=colors_map["ink"])


def build_docx(bundle: dict[str, Any]) -> bytes:
    """Build a client-ready Word (.docx) stewardship voting report styled in Calibri."""
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor

    doc = Document()
    colors_map = {
        "navy": RGBColor(0x07, 0x14, 0x26),
        "teal": RGBColor(0x1C, 0x5E, 0x63),
        "ink": RGBColor(0x1B, 0x2A, 0x3A),
        "muted": RGBColor(0x52, 0x65, 0x77),
        "white": RGBColor(0xFF, 0xFF, 0xFF),
        "red": RGBColor(0xB4, 0x23, 0x18),
    }

    for sec in doc.sections:
        sec.top_margin = Inches(0.75)
        sec.bottom_margin = Inches(0.75)
        sec.left_margin = Inches(0.75)
        sec.right_margin = Inches(0.75)
        hr = sec.header.paragraphs[0].add_run("DWS Investment GmbH  ·  StewardIQ ProxyDesk Voting & Stewardship Report")
        hr.font.name, hr.font.size, hr.font.color.rgb = FONT_NAME, Pt(8.5), colors_map["muted"]
        fr = sec.footer.paragraphs[0].add_run(f"Confidential  ·  Source: ISS VDS (customerID 4585)  ·  Generated {bundle['generated_at']}")
        fr.font.name, fr.font.size, fr.font.color.rgb = FONT_NAME, Pt(8.5), colors_map["muted"]

    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size, normal.font.color.rgb = FONT_NAME, Pt(10), colors_map["ink"]

    banner = doc.add_table(rows=1, cols=1)
    bcell = banner.rows[0].cells[0]
    _docx_shade_cell(bcell, NAVY_HEX)
    bp0 = bcell.paragraphs[0]
    bp0.paragraph_format.space_before, bp0.paragraph_format.space_after = Pt(8), Pt(8)
    r_eye = bp0.add_run("STEWARDIQ  ·  DWS INVESTMENT GMBH PROXY VOTING\n")
    r_eye.font.name, r_eye.font.size, r_eye.bold, r_eye.font.color.rgb = FONT_NAME, Pt(9), True, RGBColor(0xA9, 0xD8, 0xE2)
    r_title = bp0.add_run(f"{bundle['title']}\n")
    r_title.font.name, r_title.font.size, r_title.bold, r_title.font.color.rgb = FONT_NAME, Pt(20), True, colors_map["white"]
    r_sub = bp0.add_run(f"{bundle['filter_summary']}  ·  Generated {bundle['generated_at']}")
    r_sub.font.name, r_sub.font.size, r_sub.font.color.rgb = FONT_NAME, Pt(9), RGBColor(0xC8, 0xD2, 0xDC)

    h1 = doc.add_heading("1. Executive Summary", level=1)
    for r in h1.runs:
        r.font.name, r.font.color.rgb = FONT_NAME, colors_map["navy"]

    ov = bundle["overview"]
    kpi_tbl = doc.add_table(rows=2, cols=4)
    _docx_table_borders(kpi_tbl)
    for ci, (lbl, val) in enumerate([
        ("UNIQUE MEETINGS", f"{ov['unique_meetings']:,}"),
        ("FUND × BALLOTS", f"{ov['fund_meetings']:,}"),
        ("PROPOSALS ANALYSED", f"{ov['proposals']:,}"),
        ("AGAINST MANAGEMENT", f"{ov['dissent_rate_pct']:.1f}%"),
    ]):
        _docx_shade_cell(kpi_tbl.rows[0].cells[ci], NAVY_HEX)
        _docx_cell_text(kpi_tbl.rows[0].cells[ci], lbl, size_pt=8, bold=True, color_rgb=colors_map["white"])
        _docx_shade_cell(kpi_tbl.rows[1].cells[ci], BAND_HEX)
        _docx_cell_text(kpi_tbl.rows[1].cells[ci], val, size_pt=14, bold=True, color_rgb=(colors_map["red"] if ci == 3 else colors_map["navy"]))

    for line in bundle["highlights"]:
        run = doc.add_paragraph(style="List Bullet").add_run(line)
        run.font.name, run.font.size = FONT_NAME, Pt(10)

    h2 = doc.add_heading("2. Dashboard Analytics Breakdown", level=1)
    for r in h2.runs:
        r.font.name, r.font.color.rgb = FONT_NAME, colors_map["navy"]
    _docx_widget_tables(doc, bundle["widgets"], colors_map)
    _docx_dissents_section(doc, [p for p in bundle["proposals"] if p["voted_against_mgmt"]][:20], colors_map)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 4. PDF (.pdf) — Publication-Grade ReportLab PDF (Embedded Calibri/Carlito)
# ---------------------------------------------------------------------------

def _register_pdf_calibri() -> tuple[str, str, str]:
    """Register Carlito TrueType as Calibri for exact Calibri typography in ReportLab PDFs."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    reg_path = _CARLITO_DIR / "Carlito-Regular.ttf"
    bold_path = _CARLITO_DIR / "Carlito-Bold.ttf"
    ital_path = _CARLITO_DIR / "Carlito-Italic.ttf"
    if reg_path.exists() and bold_path.exists() and ital_path.exists():
        registered = set(pdfmetrics.getRegisteredFontNames())
        if "Calibri" not in registered:
            pdfmetrics.registerFont(TTFont("Calibri", str(reg_path)))
            pdfmetrics.registerFont(TTFont("Calibri-Bold", str(bold_path)))
            pdfmetrics.registerFont(TTFont("Calibri-Italic", str(ital_path)))
            pdfmetrics.registerFontFamily("Calibri", normal="Calibri", bold="Calibri-Bold", italic="Calibri-Italic")
        return "Calibri", "Calibri-Bold", "Calibri-Italic"
    return "Helvetica", "Helvetica-Bold", "Helvetica-Oblique"


def _pdf_vector_bars(pts: list[dict[str, Any]], col: dict[str, str], f_reg: str, f_bold: str) -> Any:
    from reportlab.graphics.shapes import Drawing, Line, Rect, String
    from reportlab.lib import colors

    navy = colors.HexColor(f"#{NAVY_HEX}")
    border = colors.HexColor(f"#{BORDER_HEX}")
    muted = colors.HexColor(f"#{MUTED_HEX}")
    palette = [colors.HexColor(f"#{hx}") for hx in CHART_PALETTE]

    key = col["key"]
    shown = pts[:10]
    max_v = max((float((p.get("values") or {}).get(key, p["value"])) for p in shown), default=1.0) or 1.0
    row_h = 15
    height = len(shown) * row_h + 12
    d = Drawing(500, height)
    d.add(Line(182, 4, 182, height - 4, strokeColor=border, strokeWidth=0.6))
    for idx, pt in enumerate(shown):
        y = height - (idx + 1) * row_h
        val = (pt.get("values") or {}).get(key, pt["value"])
        lbl = str(pt["label"])[:34]
        bw = max(2.0, (float(val) / max_v) * 238.0)
        bar_fill = palette[idx % len(palette)]
        d.add(String(0, y + 4, lbl, fontName=f_reg, fontSize=8.5, fillColor=navy))
        d.add(Rect(186, y + 3, bw, 9.5, fillColor=bar_fill, strokeWidth=0, rx=1.5, ry=1.5))
        d.add(String(432, y + 4, _fmt_metric_value(val, key), fontName=f_bold, fontSize=8.5, fillColor=muted))
    return d


def build_pdf(bundle: dict[str, Any]) -> bytes:
    """Build a client-ready A4 PDF report using embedded Calibri (Carlito) typography and vector charts."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError as exc:
        raise RuntimeError("PDF export requires the optional 'reporting' extra (reportlab).") from exc

    f_reg, f_bold, f_ital = _register_pdf_calibri()
    navy = colors.HexColor(f"#{NAVY_HEX}")
    teal = colors.HexColor(f"#{TEAL_HEX}")
    ice = colors.HexColor(f"#{ICE_HEX}")
    band = colors.HexColor(f"#{BAND_HEX}")
    border = colors.HexColor(f"#{BORDER_HEX}")
    muted = colors.HexColor(f"#{MUTED_HEX}")
    red = colors.HexColor(f"#{RED_HEX}")

    def _draw_chrome(canvas: Any, doc_obj: Any) -> None:
        w, h = A4
        canvas.saveState()
        if doc_obj.page == 1:
            canvas.setFillColor(navy)
            canvas.rect(0, h - 34 * mm, w, 34 * mm, stroke=0, fill=1)
            canvas.setFillColor(teal)
            canvas.rect(0, h - 35.5 * mm, w, 1.5 * mm, stroke=0, fill=1)
            canvas.setFillColor(ice)
            canvas.setFont(f_bold, 8.5)
            canvas.drawString(16 * mm, h - 11 * mm, "STEWARDIQ  ·  DWS INVESTMENT GMBH PROXY VOTING")
            canvas.setFillColor(colors.white)
            canvas.setFont(f_bold, 18)
            canvas.drawString(16 * mm, h - 20 * mm, bundle["title"][:65])
            canvas.setFillColor(colors.HexColor("#C8D2DC"))
            canvas.setFont(f_reg, 8.5)
            canvas.drawString(16 * mm, h - 28 * mm, f"{bundle['filter_summary'][:105]}  ·  {bundle['generated_at']}")
        else:
            canvas.setStrokeColor(teal)
            canvas.setLineWidth(1.0)
            canvas.line(16 * mm, h - 12 * mm, w - 16 * mm, h - 12 * mm)
            canvas.setFillColor(muted)
            canvas.setFont(f_reg, 8)
            canvas.drawString(16 * mm, h - 10 * mm, f"DWS Investment GmbH  ·  {bundle['title']}")
        canvas.setStrokeColor(border)
        canvas.setLineWidth(0.5)
        canvas.line(16 * mm, 13 * mm, w - 16 * mm, 13 * mm)
        canvas.setFillColor(muted)
        canvas.setFont(f_reg, 8)
        canvas.drawString(16 * mm, 8.5 * mm, "Confidential  ·  Source: ISS Vote Disclosure Service (customerID 4585)")
        canvas.drawRightString(w - 16 * mm, 8.5 * mm, f"Page {doc_obj.page}")
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=20 * mm, bottomMargin=18 * mm)
    styles = getSampleStyleSheet()
    h2 = ParagraphStyle("H2", parent=styles["Heading2"], fontName=f_bold, textColor=navy, fontSize=11.5, spaceBefore=8, spaceAfter=2)
    sub_s = ParagraphStyle("Sub", parent=styles["Normal"], fontName=f_ital, textColor=muted, fontSize=8.5, spaceAfter=5)
    body = ParagraphStyle("Body", parent=styles["Normal"], fontName=f_reg, fontSize=8.5, leading=11.5, textColor=colors.HexColor(f"#{INK_HEX}"))

    story: list[Any] = [Spacer(1, 20 * mm)]

    # 4-Column KPI Strip
    ov = bundle["overview"]
    kpi_tbl = Table(
        [
            ["UNIQUE MEETINGS", "FUND × BALLOTS", "PROPOSALS ANALYSED", "VOTES AGAINST MGMT"],
            [f"{ov['unique_meetings']:,}", f"{ov['fund_meetings']:,}", f"{ov['proposals']:,}", f"{ov['dissent_rate_pct']:.1f}%"],
            [f"{ov['countries']} markets", f"{ov['active_funds']} active funds", f"{ov['votable_proposals']:,} votable", f"{ov['dissent_count']:,} dissents"],
        ],
        colWidths=[44.5 * mm] * 4,
    )
    kpi_tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), navy),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), f_bold),
            ("FONTSIZE", (0, 0), (-1, 0), 7.5),
            ("BACKGROUND", (0, 1), (-1, 2), band),
            ("FONTNAME", (0, 1), (-1, 1), f_bold),
            ("FONTSIZE", (0, 1), (-1, 1), 13.5),
            ("TEXTCOLOR", (0, 1), (2, 1), navy),
            ("TEXTCOLOR", (3, 1), (3, 1), red),
            ("FONTNAME", (0, 2), (-1, 2), f_reg),
            ("FONTSIZE", (0, 2), (-1, 2), 8),
            ("TEXTCOLOR", (0, 2), (-1, 2), teal),
            ("BOX", (0, 0), (-1, -1), 0.5, border),
            ("LINEBEFORE", (1, 0), (-1, -1), 0.5, border),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ])
    )
    story.extend([kpi_tbl, Spacer(1, 4 * mm)])

    # Executive Highlights
    for line in bundle["highlights"]:
        story.append(Paragraph(f"•  {line}", body))
    story.append(Spacer(1, 3 * mm))

    # Widgets (Vector Bar Charts + KeepTogether)
    for w in bundle["widgets"]:
        spec, data = w["spec"], w["data"]
        if not data["points"]:
            continue
        cols = data.get("columns") or [{"key": data["metric"], "label": data["metric"].replace("_", " ").title()}]
        block = [
            Paragraph(spec["title"], h2),
            Paragraph(spec.get("subtitle") or "", sub_s),
            _pdf_vector_bars(data["points"], cols[0], f_reg, f_bold),
            Spacer(1, 3 * mm),
        ]
        story.append(KeepTogether(block))

    # Selected Dissents Table
    dissents = [p for p in bundle["proposals"] if p["voted_against_mgmt"]][:15]
    if dissents:
        rows = [["ESG", "Issuer", "Date", "Vote", "Clause", "Proposal & DWS Policy Rationale"]]
        for item in dissents:
            rows.append([
                f"{item.get('esg_pillar', 'G')}\n{item.get('sponsor', 'Mgmt')[:4]}",
                Paragraph(f"<b>{item['company_name']}</b><br/>{item['country']}", body),
                item["meeting_date"],
                item["dws_vote"],
                f"§{item['policy_clause']}" if item["policy_clause"] else "—",
                Paragraph(f"{item['proposal_text'][:78]} — <i>{item['rationale'][:125]}</i>", body),
            ])
        dtbl = Table(rows, colWidths=[13 * mm, 33 * mm, 19 * mm, 14 * mm, 14 * mm, 85 * mm], repeatRows=1)
        dtbl.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), navy),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), f_bold),
                ("FONTSIZE", (0, 0), (-1, 0), 8),
                ("FONTNAME", (0, 1), (-1, -1), f_reg),
                ("FONTSIZE", (0, 1), (-1, -1), 8),
                ("TEXTCOLOR", (3, 1), (3, -1), red),
                ("FONTNAME", (3, 1), (4, -1), f_bold),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, band]),
                ("LINEBELOW", (0, 0), (-1, -1), 0.4, border),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
            ])
        )
        story.extend([Paragraph("Selected Votes Against Management & DWS Policy Rationales", h2), dtbl])

    doc.build(story, onFirstPage=_draw_chrome, onLaterPages=_draw_chrome)
    return buf.getvalue()
