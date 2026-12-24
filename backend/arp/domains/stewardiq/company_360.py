"""Company 360 (spec `company-360`, slice 2): what the Stewardship tab of a company needs beyond its engagements, the next
shareholder meeting with the vote we expect on each item, our own votes against the open topics, and what is planned.
Reads only. ARP recommends a vote, it never casts one."""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence
from datetime import UTC, date

from sqlalchemy.orm import Session

from arp.domains.data_hub.public import HeldOn
from arp.domains.stewardiq import company_360_votes as votes
from arp.domains.stewardiq.desk.engagements import Topic, today, topics_of
from arp.domains.stewardiq.project_meetings import Line, Research, next_meeting
from arp.domains.stewardiq.tracker.by_company import tracker_view
from arp.domains.stewardiq.tracker.meetings import Judged
from arp.domains.stewardiq.war_room import _company, _isins

ESCALATION_RULE = "stewardship.engagement_escalation"


def company_360(session: Session, dsn: str, cuuid: uuid.UUID, held: HeldOn | None, policy_version: int, meetings: Sequence[Judged] = ()) -> dict:
    """`held` is None for a user who may not see holdings; `meetings` are those of the tracker with this company."""
    _company(session, cuuid)  # 404 for an unknown company
    now = today()
    topics = topics_of(session, str(cuuid))
    facts = [votes.facts_of(t) for t in topics]
    coming = next_meeting(session, dsn, str(cuuid), now, policy_version)
    return {
        "isin": min(_isins(session, cuuid), default=None),
        "holding": held and _holding(held, str(cuuid)),
        "next_meeting": coming and _next(session, coming, topics, facts),
        "votes": votes.vote_lines(votes.own_votes(session, cuuid, now.isoformat()), facts),
        "planned": _planned(topics, now),
        "tracker": tracker_view(list(meetings), list(dict.fromkeys(t.shown.goal or t.shown.theme for t in topics))),
    }


def _holding(held: HeldOn, company: str) -> dict:
    total = sum(h.financed_t for h in held.companies.values() if h.financed_t is not None)
    mine = held.companies.get(company)
    financed = mine.financed_t if mine else None
    return {"financed_t": financed, "financed_share_pct": round(100 * financed / total, 1) if financed is not None and total else None}


def _planned(topics: list[Topic], now: date) -> list[dict]:
    """The stored `planned_meeting_date` of open engagements from today on, by date."""
    plans = [(t.row["planned_meeting_date"][:10], t) for t in topics if t.row["planned_meeting_date"] and t.row["planned_meeting_date"][:10] >= now.isoformat()]
    return [{"engagement_id": t.row["engagement_id"], "date": day, "text": t.shown.goal or t.shown.theme, "with_whom": None} for day, t in sorted(plans, key=lambda p: p[0])]


def _in_number_order(number: str | None) -> list[tuple[int, int, str]]:
    """`3.1` before `4.5` before `4.20`: numbers by value, text by letters."""
    return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.findall(r"\d+|\D+", number or "")]


def _next(session: Session, research: Research, topics: list[Topic], facts: list[votes.Facts]) -> dict:
    meeting = research.meeting
    day = meeting.meeting_date.astimezone(UTC).date().isoformat()
    item_ids = [line.item.item_id for line in research.lines]
    by_link = votes.links_of(session, item_ids)
    open_ids = {t.row["engagement_id"] for t in topics}
    named = _named(topics)
    items = []
    for line in sorted(research.lines, key=lambda x: _in_number_order(x.item.item_number)):
        item = line.item
        kind = votes.kind_of(item.description, list(item.categories or []), item.proponent)
        marks = {x["engagement_id"] for x in by_link.get(item.item_id, []) if x["engagement_id"] in open_ids}
        ids = votes.linked(facts, kind, day, marks | {e for e, _ in named.get(item.item_id, [])})
        items.append({
            "item_id": item.item_id, "item_number": item.item_number, "description": item.description, "proponent": item.proponent,
            **_expected(line, named.get(item.item_id)), "recommendation": line.direction, "engagement_ids": ids})
    return {
        "meeting_id": meeting.meeting_id, "date": day, "meeting_type": meeting.meeting_type,
        "cutoff": meeting.cutoff_at.astimezone(UTC).date().isoformat() if meeting.cutoff_at else None, "items": items}


def _named(topics: list[Topic]) -> dict[str, list[tuple[str, str]]]:
    """For each item an escalation of an open topic names: (engagement id, reason), the newest entry first."""
    entries = [(e.get("at") or "", t.row["engagement_id"], e) for t in topics for e in (t.row["more"] or {}).get("escalation") or [] if e.get("against_item_ids")]
    out: dict[str, list[tuple[str, str]]] = {}
    for _, engagement_id, e in sorted(entries, key=lambda x: x[0], reverse=True):
        for item_id in e["against_item_ids"]:
            out.setdefault(item_id, []).append((engagement_id, e.get("reason") or ""))
    return out


def _expected(line: Line, escalated: list[tuple[str, str]] | None) -> dict:
    """The vote we expect on an item and why: an escalation, else the guidelines (decision 6)."""
    if escalated:
        return {"expected": "against", "because": "escalation", "reason": escalated[0][1], "rule": ESCALATION_RULE}
    rec = line.recommendation
    if rec is None:
        return {"expected": None, "because": None, "reason": None, "rule": None}
    if rec["final_direction"] != rec["policy_direction"]:
        return {"expected": line.direction, "because": "guidelines", "reason": rec["override_reason"], "rule": None}
    fired = next((t for t in rec["trace"] if t.get("outcome") == "fired"), None)
    return {"expected": line.direction, "because": "guidelines", "reason": fired and fired.get("reason"), "rule": fired and fired.get("issue_id")}
