"""The Excel votes report (spec voting-dashboards, slice C): one Excel file per scope with a summary per proposal category and
one line per ballot item. Scope is all funds, a legal entity, a fund or a fund group, set by the same filters as the
analytics screen, so the lines match `/votes` and `/votes/export`."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from itertools import chain
from typing import Any

from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from arp.core.csv_safe import csv_text
from arp.core.xlsx_rows import Bold, Sheet, workbook
from arp.db.postgres_models import VoteFundModel, VoteMeetingFundModel
from arp.domains.stewardiq import vote_stats
from arp.domains.stewardiq.vote_stats import VoteFilter

SUMMARY_HEADER = (
    "Category", "Items", "For", "Against", "Abstain", "Withhold or other", "No vote", "Against management", "Against %",
)  # fmt: skip
VOTES_HEADER = (
    "Company", "Country", "Meeting date", "Item", "Agenda item", "Category", "Management recommendation", "Vote",
    "Against management", "Rationale", "Funds",
)  # fmt: skip
_COLUMN_OF_VOTE = {"for": 1, "against": 2, "abstain": 3}  # index in a summary row: items, for, against, abstain, other, no vote, against management
_OTHER, _NONE = 4, 5


def _text(value: object) -> str:
    """A text cell: no formula can start in it and no character Excel files refuse."""
    return ILLEGAL_CHARACTERS_RE.sub("", csv_text(value))


def scope_of(session: Session, flt: VoteFilter, group: str | None = None) -> tuple[str, str]:
    """(the text for cell B1, the file name part)."""
    if group:
        return f"Fund group: {group}", f"group-{group}"
    names = []
    if flt.fund:
        names = list(session.scalars(select(VoteFundModel.name).where(VoteFundModel.fund_id.in_(flt.fund)).order_by(VoteFundModel.name)))
        names = list(dict.fromkeys(names))
    parts = []
    if flt.legal_entity:
        parts.append(("Legal entity: " + ", ".join(flt.legal_entity), "legal-entity-" + "-".join(flt.legal_entity)))
    if names:
        parts.append(("Fund: " + ", ".join(names), "fund-" + "-".join(names)))
    if not parts:
        return "All funds", "all"
    return "; ".join(p[0] for p in parts), "-".join(p[1] for p in parts)


def file_name(part: str) -> str:
    return "votes-report-" + (re.sub(r"[^a-z0-9]+", "-", part.lower()).strip("-") or "all") + ".xlsx"


def _funds_by_meeting(session: Session, flt: VoteFilter) -> dict[str, str]:
    """The funds that held each meeting; with a fund or entity filter only the selected ones."""
    query = select(VoteMeetingFundModel.meeting_id, VoteFundModel.name).join(
        VoteFundModel, VoteFundModel.fund_id == VoteMeetingFundModel.fund_id
    )
    if flt.fund or flt.legal_entity:
        query = query.where(or_(VoteFundModel.fund_id.in_(flt.fund), VoteFundModel.family_name.in_(flt.legal_entity)))
    names: dict[str, set[str]] = {}
    for meeting_id, name in session.execute(query):
        names.setdefault(meeting_id, set()).add(name)
    return {m: ";".join(sorted(n)) for m, n in names.items()}


def _vote_text(vote: str | None) -> str:
    return vote.replace("_", " ").capitalize() if vote else ""


def _item_number(line: dict[str, Any]) -> tuple[int, int, str]:
    number = (line["item_number"] or "").strip()
    return (0, int(number), "") if number.isdigit() else (1, 0, number)


def _summary(lines: list[dict[str, Any]]) -> list[list[Any]]:
    """One row per category, an item in two categories counts in both, and the `Total` of distinct items."""
    cells: dict[str, list[int]] = {}

    def add(row: list[int], line: dict[str, Any]) -> None:
        row[0] += 1
        row[_COLUMN_OF_VOTE.get(line["vote"], _OTHER if line["vote"] else _NONE)] += 1
        row[6] += bool(line["against_management"])

    total = [0] * 7
    for line in lines:
        add(total, line)
        for category in line["categories"] or [vote_stats.UNKNOWN]:
            add(cells.setdefault(category, [0] * 7), line)
    ordered = sorted(cells.items(), key=lambda kv: (-kv[1][0], kv[0]))
    return [[name, *row, _pct(row)] for name, row in [*ordered, ("Total", total)]]


def _pct(row: list[int]) -> float:
    return round(100 * row[6] / row[0], 2) if row[0] else 0.0


def build(session: Session, flt: VoteFilter, group: str | None = None) -> tuple[bytes, str]:
    """The workbook and its file name."""
    lines = vote_stats.lines(session, flt)
    scope, part = scope_of(session, flt, group)
    funds = _funds_by_meeting(session, flt)
    lines.sort(key=lambda r: (r["company"].casefold(), r["meeting_date"] or datetime.max.date(), _item_number(r), r["item_id"]))
    years = sorted({r["meeting_date"].year for r in lines if r["meeting_date"]})
    facts = (
        ("Scope", scope), ("Years", f"{years[0]}-{years[-1]}" if len(years) > 1 else str(years[0]) if years else "none"),
        ("Source", ", ".join(flt.source) or ("Own votes" if flt.without_filing else "All")), ("Created", datetime.now(UTC).date().isoformat()),
    )  # fmt: skip
    summary = [
        *([Bold(key), _text(value)] for key, value in facts), [], [Bold(name) for name in SUMMARY_HEADER],
        *([_text(name), *counts] for name, *counts in _summary(lines)),
    ]  # fmt: skip
    votes = (
        [_text(r["company"]), _text(r["country"] or ""), r["meeting_date"], _text(r["item_number"] or ""), _text(r["description"] or ""),
         _text(";".join(r["categories"])), _text(r["management_recommendation"] or ""), _vote_text(r["vote"]),
         "Yes" if r["against_management"] else "No", _text(r["rationale"] or ""), _text(funds.get(r["meeting_id"], ""))]
        for r in lines
    )  # fmt: skip
    return workbook([
        Sheet("Summary", (34, 9, 9, 9, 9, 18, 9, 20, 11), summary, header_rows=6),
        Sheet("Votes", (34, 9, 13, 8, 60, 28, 22, 12, 19, 50, 30), chain([[Bold(name) for name in VOTES_HEADER]], votes)),
    ]), file_name(part)  # fmt: skip
