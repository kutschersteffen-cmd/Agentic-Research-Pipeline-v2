"""The tables of a company analysis for its files (spec analyst-assignment), titled in the language of the analysis."""
from __future__ import annotations

from typing import Any

from arp.agent.answer_words import is_german, vote_word
from arp.agent.assignment import figure_label, in_german
from arp.agent.company_answer import shown_date, shown_number, shown_unit

Rows = list[dict[str, Any]]
_TITLES = {"query_companies": "Compared with peers", "list_filings": "Since the annual report", "read_annual_report": "Annual report", "query_votes": "Votes", "query_stewardship": "Engagements"}


def with_analysis_tables(payload: dict[str, Any], *, passages: bool) -> dict[str, Any]:
    """The payload with one table per read of the analysis as its `result`. `passages`: also the texts of the annual report that
    were read, and numbers a sheet can calculate with; a printed file has the passages it rests on under Sources."""
    german = is_german(payload)

    def say(text: str) -> str:
        return in_german(text) if german else text

    reads = [*(payload.get("earlier_reads") or []), {"capability": payload.get("capability"), "result": payload.get("result")}]
    tables: dict[str, Rows] = {}
    for read in reads:
        found = read["result"] if isinstance(read["result"], dict) else {}
        try:
            parts = _tables(read["capability"], found, german, say)
        except KeyError:  # rows another caller has already named for its readers
            parts = [(_TITLES[read["capability"]], found["rows"])]
        for title, rows in parts:
            if german and not passages:  # "32.494" beside the "32.494" of the text, never "32,494"
                rows = [{k: shown_number(v, german) if isinstance(v, int | float) else v for k, v in row.items()} for row in rows]
            if rows and (passages or title != "Annual report"):
                tables.setdefault(say(title), []).extend(rows)
    return {**payload, "result": tables, "earlier_reads": []}


def _tables(capability: str | None, found: dict[str, Any], german: bool, say: Any) -> list[tuple[str, Rows]]:
    rows = found.get("rows") or []
    if capability == "query_companies":
        columns = found.get("columns") or []
        if len(columns) == 1:  # one key figure of the company itself
            key = columns[0]["key"]
            return [("Key figures", [{"figure": say(key.split(",")[0]), "value": r.get(key), "unit": shown_unit(columns[0]["unit"] or "", german), "fiscal_year_to": shown_date(r["period_end"], german)} for r in rows])]
        return [("Compared with peers", [{"company": r["company"], **{f"{figure_label(c['key'], german)}, {shown_unit(c['unit'] or '', german)}": r.get(c["key"]) for c in columns}, "fiscal_year_to": shown_date(r["period_end"], german)} for r in rows])]
    if capability == "list_filings":
        return [("Since the annual report", [{"filed": shown_date(r["filed_at"][:10], german), "form": r["form"], "reports": ", ".join(map(say, r["about"].split(", "))) or None, "url": r["url"]} for r in rows])]
    if capability == "read_annual_report":
        return [("Annual report", [{"section": say(r["section"].replace("_", " ").capitalize()), "passage": r["text"], "form": r["form"], "filed": shown_date(r["filed_at"][:10], german), "url": r["url"]} for r in rows])]
    if capability == "query_votes":
        return [("Votes", [{"meeting_date": shown_date(r["meeting_date"][:10], german) if r.get("meeting_date") else None, **{k: r.get(k) for k in ("issuer_name", "description")},
                            **{k: vote_word(r.get(k), german) for k in ("vote", "management_recommendation")}, "rationale": r.get("rationale")} for r in rows])]
    if capability == "query_stewardship":
        return [("Engagements", [{"theme": r["theme"], "status": r["status"]} for r in rows])]
    return []
