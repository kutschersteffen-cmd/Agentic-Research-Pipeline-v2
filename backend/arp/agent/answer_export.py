"""The answer model shared by the Word, PowerPoint, Excel and PDF exports of an agent turn (spec answer-export).

Pure functions turn a turn's payload into figures, tables and display strings; `company_names` is the only one
that reads the database. The file builders (`export_docx`, `answer_files`, the PDF page below) only lay these out."""
from __future__ import annotations

import base64
import html
import re
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from arp.agent.answer_charts import charts_of, legend, picture
from arp.agent.answer_records import as_html
from arp.agent.answer_words import Say, is_german, vote_word, words_of
from arp.agent.file_style import font_file, mark_png, number_columns
from arp.compliance.disclosure_guard import DisclosureScanResult, extract_turn_texts, scan_texts
from arp.db.strata_dataset import shown_ids

MAX_FIGURES = 8
MAX_TABLES = 5
MAX_COLS = 8
MAX_ROWS = 100

_FORMAT_RE = re.compile(r"\s*\[Output format:\s*([^\]]+)\]\s*$")
_MARKERS_RE = re.compile(r"\*\*|`")
_INLINE_RE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`)")
_HEADING_RE = re.compile(r"^#{1,6}\s+")
_BULLET_RE = re.compile(r"^[-*]\s+")
_TABLE_RULE_RE = re.compile(r"^\|[\s|:-]+\|?$")  # the `|---|---|` line under a Markdown table header
_MIDNIGHT_RE = re.compile(r"^(\d{4}-\d\d-\d\d)T00:00:00(?:\.0+)?(?:Z|[+-]00:00)?$")  # a stored date, not a time of day
_ASKED_FOR_RE = re.compile(r"^(?:please\s+|bitte\s+)?(?:write|create|draft|erstelle|schreibe)\s+(?:me\s+|mir\s+)?(?:an|eine)\s+(?=executive summary)", re.I)
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")  # not allowed in Word or PowerPoint XML


VOTES_TITLE = "Votes naming this reason"


class DisclosureBlockedError(ValueError):
    """Raised when an AgentTurn export contains BLOCK-level public-disclosure wording."""

    def __init__(self, scan: DisclosureScanResult) -> None:
        self.scan = scan
        phrases = ", ".join(f"'{f.matched_text}' ({f.category})" for f in scan.blocked)
        super().__init__(f"Public disclosure language guard blocked export: {phrases}")


def checked_scan(payload: dict[str, Any], *, allow_blocked: bool = False) -> DisclosureScanResult:
    scan = scan_texts(extract_turn_texts(payload))
    if scan.has_block and not allow_blocked:
        raise DisclosureBlockedError(scan)
    return scan


def xml_safe(text: str) -> str:
    """Text a Word or PowerPoint file can hold, with its field ids as a user reads them."""
    return shown_ids(_CONTROL_RE.sub("", text))


def pretty(key: str) -> str:
    """A field name as a heading; "Revenue, USD million" is one already."""
    if " " in key and "_" not in key and key != key.lower():
        return xml_safe(key)
    return xml_safe(key.replace("_", " ").title())


def is_scalar(v: Any) -> bool:
    return v is None or isinstance(v, (str, int, float, bool))


def format_value(key: str, value: Any) -> str:
    """The text a reader sees for one cell or figure; `_pct` keys get a ` %` suffix."""
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, str):
        return xml_safe(_MIDNIGHT_RE.sub(r"\1", value))
    if isinstance(value, int):
        text = str(value) if abs(value) < 10000 else f"{value:,}"
    elif isinstance(value, float):
        text = _float_text(value)
    elif isinstance(value, list) and all(is_scalar(v) for v in value):
        return ", ".join(format_value("", v) for v in value) or "—"
    else:
        return "…"
    return f"{text} %" if key.endswith("_pct") else text


def _float_text(v: float) -> str:
    if v == 0:
        return "0"
    if abs(v) >= 1000:
        return f"{v:,.0f}"
    if abs(v) >= 1:
        return f"{v:.2f}"
    return f"{v:.4g}"


def clean_question(payload: dict[str, Any]) -> tuple[str, str | None]:
    """The question without its `[Output format: …]` tail, and that format label."""
    raw = xml_safe(str(payload.get("question") or "ARP Research Brief")).strip()
    match = _FORMAT_RE.search(raw)
    asked = _ASKED_FOR_RE.sub("", _FORMAT_RE.sub("", raw).strip()) or raw
    return asked.replace("executive summary", "Executive summary", 1) if asked.startswith("executive summary") else asked, (match.group(1).strip() if match else None)


def today() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def _scalars(value: Any) -> dict[str, Any]:
    return {k: v for k, v in value.items() if is_scalar(v)} if isinstance(value, dict) else {}


def _own_scalars(result: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in _scalars(result).items() if k != "answer_text" and not k.endswith("_id")}


def vote_reason(result: Any) -> dict[str, Any] | None:
    """The counts of a votes answer that was asked for one reason (`query_votes` with `reason`)."""
    summary = result.get("summary") if isinstance(result, dict) else None
    reason = summary.get("reason") if isinstance(summary, dict) else None
    return reason if isinstance(reason, dict) else None


def answer_figures(result: Any) -> list[tuple[str, str, Any]]:
    """`(key, label, raw value)`: the scalars of `summary` (else `portfolio_coverage`), those of `figures`, then the result's own."""
    if not isinstance(result, dict):
        return []
    if reason := vote_reason(result):  # the summary counts only the votes that name the reason
        shown = {"votes": "votes", "against_management": "against_management", "with_published_reason": "with_a_reason", "items": "naming_this_reason"}
        return [(new, pretty(new), reason[key]) for key, new in shown.items() if key in reason]
    summary = result.get("summary") if isinstance(result.get("summary"), dict) else result.get("portfolio_coverage")
    scalars = {**_scalars(summary), **_scalars(result.get("figures"))}
    return [(k, pretty(k), v) for k, v in {**scalars, **_own_scalars(result)}.items() if v is not None][:MAX_FIGURES]


def _list_tables(result: Any) -> list[tuple[str, list[dict]]]:
    def rows_of(v: Any) -> bool:
        return isinstance(v, list) and bool(v) and all(isinstance(r, dict) for r in v)

    if rows_of(result):
        return [("Result", result)]
    if isinstance(result, dict) and rows_of(result.get("columns")) and rows_of(result.get("rows")):  # query_companies
        if rows_of(result.get("groups")):
            return [(f"Companies by {result.get('grouped_by') or 'group'}", result["groups"])]
        keys = [c["key"] for c in result["columns"] if "key" in c]
        return [("Companies", [{"company": r.get("company"), **{k: r.get(k) for k in keys}, "fiscal_year_to": r.get("period_end")}
                               for r in result["rows"]])]
    if isinstance(result, dict):
        return [(VOTES_TITLE if k == "rows" and vote_reason(result) else pretty(k), v) for k, v in result.items() if rows_of(v)]
    return []


def _column_names(columns: list[str]) -> dict[str, str | None]:
    """Old column -> shown column; a company id column is shown as the company (None = dropped, a name is there)."""
    shown: dict[str, str | None] = {}
    for col in columns:
        if col == "company_id":
            target = "company"
            drop = "name" in columns or "company_name" in columns or target in columns
        elif col.endswith("_company_id"):
            target = col.removesuffix("_id")
            drop = target in columns
        else:
            shown[col] = col
            continue
        shown[col] = None if drop else target
    return shown


def _is_company_column(col: str) -> bool:
    return col == "company_id" or col.endswith("_company_id")


# A Word table or a slide shows the first columns only, so a table with a date leads with when, who, what and the value (a vote:
# issuer, description, vote, recommendation) and ends with ids and citations. The rest keeps the result's order, which
# a reopened chat has changed (JSONB). `provenance` is raw JSON: never shown.
_LEAD = ("meeting_date", "period_end", "date", "issuer_name", "field_id", "description", "vote", "management_recommendation",
         "against_management", "company", "value", "unit")
_NEVER = {"provenance"}


def _ordered(columns: list[str]) -> list[str]:
    lead = [c for c in _LEAD if c in columns] if any(c in columns for c in _LEAD[:3]) else []  # only tables with a date
    trail = [c for c in columns if (c == "id" or c.endswith("_id") or c == "citations") and c not in lead]
    return [*lead, *(c for c in columns if c not in lead and c not in trail), *trail]


def answer_tables(result: Any, names: dict[str, str]) -> list[tuple[str, list[dict]]]:
    """`(title, rows)` for every table of the answer; company ids become names (an unknown id stays as it is)."""
    out = []
    for title, rows in _list_tables(result):
        shown = _column_names([c for c in rows[0] if c not in _NEVER])
        source = {new: col for col, new in shown.items() if new is not None}
        out.append((title, [{new: _company_name(names, source[new], row.get(source[new])) for new in _ordered(list(source))}
                            for row in rows]))
    return out


def paper_tables(result: Any, names: dict[str, str], say: Say = str) -> list[tuple[str, list[dict]]]:
    """`answer_tables` for Word and PDF. The votes that name a reason are all against management, so who, when and how is
    enough there, company by company; Excel has every column."""
    if vote_reason(result):
        return [(say(VOTES_TITLE), vote_rows(result, ("meeting_date", "issuer_name", "description", "vote"), say))]
    return [(say(title), rows) for title, rows in answer_tables(result, names)]


def vote_rows(result: dict[str, Any], columns: tuple[str, ...], say: Say) -> list[dict]:
    """The votes that name a reason, company by company, with their votes in words."""
    german = say("Vote") != "Vote"
    rows = sorted(result.get("rows") or [], key=lambda row: (str(row.get("issuer_name")), str(row.get("meeting_date"))))
    return [{c: vote_word(row.get(c), german) if c in ("vote", "management_recommendation") else row.get(c) for c in columns} for row in rows]


def _company_name(names: dict[str, str], col: str, value: Any) -> Any:
    return names.get(value, value) if _is_company_column(col) and isinstance(value, str) else value


def with_earlier_reads(payload: dict[str, Any]) -> dict[str, Any]:
    """The payload with `result` holding the tables of every read of the turn, each titled by its capability (spec
    one-ask-loop), and the last read's own figures. The `figures` of a read (a transition plan) become a row of its
    capability's figures table, so a comparison exports every company. A turn with no earlier reads is returned as it is."""
    earlier = payload.get("earlier_reads") or []
    if not earlier:
        return payload
    last = payload.get("result")
    tables: dict[str, Any] = {}
    for read in [*earlier, {"capability": payload.get("capability") or "result", "result": last}]:
        for title, rows in _list_tables(read["result"]):
            key = f"{read['capability']} {title}"
            while key in tables:
                key += " 2"
            tables[key] = rows
        if isinstance(read["result"], dict) and (row := _scalars(read["result"].get("figures"))):
            tables.setdefault(f"{read['capability']} Figures", []).append({**_own_scalars(read["result"]), **row})
    figures = _scalars(last)
    if isinstance(last, dict) and isinstance(last.get("summary"), dict):
        figures["summary"] = last["summary"]
    return {**payload, "result": {**figures, **tables}}


def company_names(result: Any) -> dict[str, str]:
    """`companies.name` for every UUID in a company id column of the answer's tables, in one query."""
    from sqlalchemy import select

    from arp.db.models import Company
    from arp.db.session import transaction

    ids: dict[uuid.UUID, list[str]] = {}
    for _, rows in _list_tables(result):
        for col in (c for c in rows[0] if _is_company_column(c)):
            for row in rows:
                if isinstance(row.get(col), str) and (key := _uuid_or_none(row[col])):
                    ids.setdefault(key, []).append(row[col])
    if not ids:
        return {}
    with transaction() as session:
        found = dict(session.execute(select(Company.id, Company.name).where(Company.id.in_(list(ids)))).all())
    return {raw: found[key] for key, raws in ids.items() if key in found for raw in raws}


def _uuid_or_none(text: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(text)
    except ValueError:
        return None


def approval_line(payload: dict[str, Any]) -> str | None:
    """What stands above a company analysis: nobody may take a draft for an approved one."""
    work = payload.get("assignment")
    if not work:
        return None
    if is_german(payload):
        return f"Freigegeben von {work['decided_by']} am {work['decided_at'][:10]}." if work["state"] == "approved" else "Entwurf, nicht freigegeben."
    return f"Approved by {work['decided_by']} on {work['decided_at'][:10]}." if work["state"] == "approved" else "Draft, not approved."


def narrative_text(payload: dict[str, Any]) -> str:
    """The model's narrative, else the result's `answer_text`, else nothing."""
    narrative = payload.get("narrative")
    if isinstance(narrative, str) and narrative.strip():
        return xml_safe("\n\n".join(filter(None, [approval_line(payload), narrative])))
    result = payload.get("result")
    text = result.get("answer_text") if isinstance(result, dict) else None
    return xml_safe(text) if isinstance(text, str) and text.strip() else ""


def markdown_tables(text: str) -> list[str | list[list[str]]]:
    """The non-empty lines of a text; the lines of one Markdown table together, as rows of cells, the header first."""
    out: list[str | list[list[str]]] = []
    for line in filter(None, (raw.strip() for raw in text.splitlines())):
        if not line.startswith("|"):
            out.append(line)
        elif not _TABLE_RULE_RE.match(line):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if out and isinstance(out[-1], list):
                out[-1].append((cells + [""] * len(out[-1][0]))[:len(out[-1][0])])
            else:
                out.append([cells])
    return out


def plain_lines(text: str) -> list[str]:
    """Non-empty lines as plain text: bold and code markers, heading hashes and table pipes removed, bullets as `•`."""
    out = []
    for raw in text.splitlines():
        line = _MARKERS_RE.sub("", raw).strip()
        if _TABLE_RULE_RE.match(line):
            continue
        if line.startswith("|"):
            line = "  ·  ".join(cell.strip() for cell in line.strip("|").split("|"))
        line = _BULLET_RE.sub("• ", _HEADING_RE.sub("", line))
        if line:
            out.append(line)
    return out


def _figures(values: list[float], german: bool) -> str:
    """Single figures in a row, without a separator for thousands: "7, 17540" can only be read as two."""
    return "; ".join(f"{v:.12g}".replace(".", ",") for v in values) if german else ", ".join(f"{v:.12g}" for v in values)


def badges(payload: dict[str, Any]) -> list[str]:
    out, say = [], words_of(payload)
    if payload.get("narrative") and payload.get("checked", True):
        unverified = payload.get("narrative_unverified") or []
        look = "Figures left out" if payload.get("assignment") else "Check Figures"  # an analysis never holds the sentences with them
        out.append(say("Numbers Verified") if not unverified else f"{say(look)}: {_figures(unverified, is_german(payload))}")
    result = payload.get("result")
    if isinstance(result, dict) and result.get("audience") == "external":
        out.append("External-Safe (audience=external)")
    return out


def footer_lines(payload: dict[str, Any], scan: DisclosureScanResult | None = None) -> list[str]:
    say = words_of(payload)
    meta = [f"{say('Route')}: {payload.get('route') or 'read'}"]
    if payload.get("capability"):
        meta.append(f"{say('Capability')}: {payload['capability']}")
    if payload.get("reason"):
        meta.append(f"{say('Reason')}: {say(payload['reason'])}")
    lines = [" · ".join(meta)] if payload.get("route") != "run" else []  # a run's file names the run itself
    result = payload.get("result")
    if isinstance(result, dict):
        notes = []
        if isinstance(result.get("excluded_dialogues_count"), int):
            notes.append(f"{result['excluded_dialogues_count']} informational dialogues excluded")
        if isinstance(result.get("masked_l3_count"), int):
            notes.append(f"{result['masked_l3_count']} unvalidated L3+ claims withheld")
        if notes:
            lines.append("VOICE Compliance Footnote: " + "; ".join(notes) + ".")
    if scan and scan.findings:
        flagged = "; ".join(f"[{f.severity}] '{f.matched_text}'" for f in scan.findings)
        lines.append(f"Disclosure Language Review Notice: {flagged}.")
    return [xml_safe(line) for line in lines]


_CSS = """
@page { size: A4 portrait; margin: 18mm 16mm; }
body { font-family: Geist, "Segoe UI", Helvetica, Arial, sans-serif; color: #071426; font-size: 10pt; line-height: 1.45; font-variant-numeric: tabular-nums; }
.eyebrow { color: #455b6e; font-size: 8.5pt; margin: 0 0 4pt; display: flex; align-items: center; gap: 6pt; }
.eyebrow img { height: 12pt; }
h1 { font-size: 18pt; font-weight: 600; line-height: 1.2; letter-spacing: -0.02em; margin: 0 0 4pt; }
h2 { font-size: 12pt; font-weight: 600; letter-spacing: -0.015em; margin: 14pt 0 4pt; padding-top: 8pt; border-top: 0.75pt solid #e9e8ea; break-after: avoid; }
strong { font-weight: 600; }
.badges { color: #455b6e; font-size: 9pt; margin: 0 0 8pt; }
.badges i { display: inline-block; width: 6pt; height: 6pt; margin-right: 4pt; background: #1a7a2f; }
.badges i.look { background: #9a5218; }
.badges span { margin-right: 12pt; }
.figures { border-collapse: collapse; width: 100%; margin: 6pt 0 10pt; border-block: 0.75pt solid #e9e8ea; }
.figures td { padding: 5pt 12pt 0 0; vertical-align: top; }
.figures .label { color: #455b6e; font-size: 9pt; }
.figures .value { font-weight: 600; font-size: 15pt; padding: 0 12pt 5pt 0; }
table.data { border-collapse: collapse; width: 100%; font-size: 9pt; margin: 4pt 0; border-bottom: 0.75pt solid #e9e8ea; }
table.data th { font-weight: 600; text-align: left; padding: 5pt 6pt 5pt 0; vertical-align: bottom; }
table.data td { padding: 4pt 6pt 4pt 0; border-top: 0.75pt solid #e9e8ea; vertical-align: top; }
table.data .n { text-align: right; }
table.data tr { break-inside: avoid; }
img.chart { width: 100%; }
h2.company { break-before: page; font-size: 14pt; border-top: 0; }
h3 { font-size: 10.5pt; font-weight: 600; margin: 8pt 0 0; }
div > img, section > img { max-width: 100%; max-height: 190mm; }
.pair { display: flex; gap: 8mm; break-inside: avoid; }
.pair section { flex: 1 1 0; min-width: 0; }
.note, .foot { color: #455b6e; font-size: 8.5pt; margin: 2pt 0; }
.end { margin-top: 14pt; padding-top: 6pt; border-top: 0.75pt solid #e9e8ea; }
code, pre { font-family: Consolas, monospace; }
pre { font-size: 8pt; white-space: pre-wrap; background: #f6f6f7; padding: 6pt; }
"""


def _inline_html(text: str) -> str:
    parts = []
    for part in _INLINE_RE.split(text):
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            parts.append(f"<strong>{html.escape(part[2:-2])}</strong>")
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            parts.append(f"<code>{html.escape(part[1:-1])}</code>")
        else:
            parts.append(html.escape(part))
    return "".join(parts)


def cells_html(rows: list[list[str]], text: Callable[[str], str] = _inline_html) -> str:
    """A table with its header row first; numbers stand at the right."""
    side = [' class="n"' if n else "" for n in (number_columns(rows[1:]) if len(rows) > 1 else [False] * len(rows[0]))]
    head, *body = ["".join(f"<{tag}{c}>{text(cell)}</{tag}>" for cell, c in zip(row, side, strict=True))
                   for tag, row in zip(["th"] + ["td"] * len(rows), rows, strict=False)]
    return f'<table class="data"><thead><tr>{head}</tr></thead>{"".join(f"<tr>{row}</tr>" for row in body)}</table>'


def _chart_html(chart: dict[str, Any]) -> str:
    if (png := picture(chart)) is None:
        return ""
    names = " &nbsp; ".join(f'<span style="color:{color}">■</span> {html.escape(name)}' for name, color in legend(chart))
    return f'<img class="chart" src="data:image/png;base64,{base64.b64encode(png).decode()}"><p class="note">{names}</p>'


def _markdown_html(text: str, charts: dict[str, dict[str, Any]] | None = None) -> str:
    out, in_list = [], False
    for line in markdown_tables(text):
        if isinstance(line, list):
            out.append(("</ul>" if in_list else "") + cells_html(line))
            in_list = False
            continue
        heading = re.match(r"^#{1,3}\s+(.+)$", line)
        bullet = re.match(r"^(?:[-*]|\d+\.)\s+(.+)$", line)
        if in_list and not bullet:
            out.append("</ul>")
            in_list = False
        if heading:
            out.append(f"<h2>{_inline_html(heading.group(1))}</h2>")
            if chart := (charts or {}).get(heading.group(1)):
                out.append(_chart_html(chart))
        elif bullet:
            out.append("" if in_list else "<ul>")
            out.append(f"<li>{_inline_html(bullet.group(1))}</li>")
            in_list = True
        else:
            out.append(f"<p>{_inline_html(line)}</p>")
    return "".join(out) + ("</ul>" if in_list else "")


def _figures_html(figures: list[tuple[str, str, Any]], say: Say) -> str:
    cells = "".join(f'<td><div class="label">{html.escape(say(label))}</div></td>' for _, label, _ in figures)
    values = "".join(f'<td class="value">{html.escape(format_value(key, v))}</td>' for key, _, v in figures)
    return f'<table class="figures"><tr>{cells}</tr><tr>{values}</tr></table>'


def shown_of(n: int, total: int, say: Say) -> str:
    return say("Showing first {n} of {all} rows.").format(n=n, all=total)


def _table_html(title: str, rows: list[dict], say: Say) -> str:
    cols = list(rows[0])[:MAX_COLS]
    table = cells_html([[say(pretty(c)) for c in cols], *([format_value(c, row.get(c)) for c in cols] for row in rows[:MAX_ROWS])], html.escape)
    note = f'<p class="note">{shown_of(MAX_ROWS, len(rows), say)}</p>' if len(rows) > MAX_ROWS else ""
    return f'<h2>{html.escape(title)}</h2>{table}{note}'


def _font_faces() -> str:
    return "".join(f"@font-face {{ font-family: Geist; font-weight: {w}; src: url(data:font/ttf;base64,{base64.b64encode(font_file(w)).decode()}); }}"
                   for w in (400, 600))


def page_html(body: str) -> str:
    """An A4 page in the look of ARP."""
    return f"<!doctype html><html><head><meta charset=\"utf-8\"><style>{_font_faces()}{_CSS}</style></head><body>{body}</body></html>"


def answer_html(payload: dict[str, Any], names: dict[str, str], scan: DisclosureScanResult | None = None) -> str:
    """The PDF page: what the Word file holds (title, date, figures, narrative, tables, footer), as one HTML document."""
    question, fmt_label = clean_question(payload)
    result, say = payload.get("result"), words_of(payload)
    eyebrow = [say("ARP v2 Research & Stewardship Brief"), today()] + ([fmt_label] if fmt_label else [])
    if payload.get("skill"):
        eyebrow.append(f"Skill: {payload['skill']}")
    figures = answer_figures(result)
    parts = [
        f'<p class="eyebrow"><img src="data:image/png;base64,{base64.b64encode(mark_png()).decode()}" alt="ARP">{html.escape("  ·  ".join(eyebrow))}</p>',
        f"<h1>{html.escape(question)}</h1>",
    ]
    if badges(payload):
        look = bool(payload.get("narrative_unverified"))
        parts.append('<p class="badges">' + "".join(
            f'<span><i{" class=look" if look and i == 0 else ""}></i>{html.escape(b)}</span>' for i, b in enumerate(badges(payload))) + "</p>")
    if figures:
        parts.append(_figures_html(figures, say))
    parts.append(_markdown_html(narrative_text(payload), charts_of(result)))
    parts += [_table_html(title, rows, say) for title, rows in paper_tables(result, names, say)[:MAX_TABLES]]
    parts.append(as_html(payload, cells_html))
    parts.append('<div class="end">' + "".join(f'<p class="foot">{html.escape(line)}</p>' for line in footer_lines(payload, scan)) + "</div>")
    return page_html("".join(parts))
