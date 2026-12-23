"""Our own votes of one company against its open topics (spec `company-360`, decisions 7 to 10): which topic a vote belongs to,
and which vote does not fit what we asked for. Reads only; acknowledging a gap is `desk/vote_gaps.py`."""

from __future__ import annotations

import uuid
from datetime import date
from typing import NamedTuple

from sqlalchemy.orm import Session

from arp.domains.stewardiq.company_stewardship import _day, _is_active
from arp.domains.stewardiq.desk.engagements import Topic
from arp.domains.stewardiq.desk.escalation import STAGE_LABELS, STAGES
from arp.domains.stewardiq.war_room import OWN_VOTES, _house_vote, _isins, _item_order, _rows, _stw_companies
from arp.stewardship import voting

GAPS_SINCE = "2024-01-01"
KEPT = ("verified", "Fulfilled")
# The desk themes whose topics a vote of this kind belongs to (decision 7).
KINDS_OF_THEME = {
    "transition": ("shareholder_proposal_environmental",), "nature": ("shareholder_proposal_environmental",),
    "ai": ("shareholder_proposal_social",), "supply_chain_human_rights": ("shareholder_proposal_social",),
    "corporate_governance": ("say_on_pay", "shareholder_proposal_governance"),
}


class Facts(NamedTuple):
    """What decisions 7 and 8 need to know of one open engagement."""

    engagement_id: str
    started: str | None
    theme_id: str
    has_objective: bool
    log: list[dict]
    promises: list[dict]  # `commitment_id`, `due`, `kept`
    targets: list[str]  # of the active objectives
    delivered: bool


def facts_of(topic: Topic) -> Facts:
    found = topic.found
    active = [o for o in found["objectives"] if _is_active(o)]
    return Facts(
        engagement_id=topic.row["engagement_id"],
        started=_day(topic.row["started_at"]),
        theme_id=topic.shown.theme_id,
        has_objective=bool(active),
        log=found["escalation"],
        promises=[{"due": _day(p["target_date"]), "kept": p["status"] in KEPT} for p in found["promises"]],
        targets=[d for o in active if (d := _day(o["target_date"]))],
        delivered=topic.shown.step == "Delivered",
    )


def kind_of(description: str | None, categories: list[str], proponent: str | None) -> str:
    """`voting.classify`, except that a shareholder proposal on `OTHER SOCIAL ISSUES` is social here."""
    kind, _ = voting.classify(description, categories, proponent)
    if kind == "shareholder_proposal_governance" and "other social issues" in [c.strip().lower() for c in categories]:
        return "shareholder_proposal_social"
    return kind


def linked(topics: list[Facts], kind: str, day: str, by_link: set[str]) -> list[str]:
    """The ids of the topics a vote or a coming item belongs to, oldest first: those with an objective beside it, and those with
    an objective that started by `day` and a theme that fits its kind."""
    return [
        t.engagement_id for t in topics
        if t.engagement_id in by_link or (t.has_objective and (t.started or "") <= day and kind in KINDS_OF_THEME.get(t.theme_id, ()))]


def _reason(t: Facts, day: str) -> tuple[int, str] | None:
    """Why a vote on `day` does not fit this topic, as (rank, words); the lowest rank is shown first."""
    stages = [e for e in t.log if e["at"] and e["at"][:10] <= day and STAGES.index(e["step"]) >= STAGES.index("vote_against_management")]
    if stages:
        top = max(stages, key=lambda e: (STAGES.index(e["step"]), e["at"]))
        return 0, f"Escalated to {STAGE_LABELS[top['step']]} on {long_day(top['at'][:10])}"
    overdue = sorted(p["due"] for p in t.promises if p["due"] and p["due"] < day and not p["kept"])
    if overdue:
        return 1, f"Promise overdue since {long_day(overdue[0])}"
    missed = sorted(d for d in t.targets if d < day)
    if missed and not t.delivered:
        return 2, f"Target date missed on {long_day(missed[0])}"
    return None


def long_day(iso: str) -> str:
    """`2026-04-01` as `1 Apr 2026`."""
    d = date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%b %Y')}"


def gap_of(topics: list[Facts], ids: list[str], day: str) -> tuple[str | None, list[str]]:
    """(reason, ids of the topics that have one): the first reason in the order of decision 8, of several topics the oldest's."""
    if day < GAPS_SINCE:
        return None, []
    found = [(r, t.engagement_id) for t in topics if t.engagement_id in ids and (r := _reason(t, day))]
    return (min(found, key=lambda f: f[0][0])[0][1], [i for _, i in found]) if found else (None, [])


class Vote(NamedTuple):
    item_id: str
    meeting_id: str
    date: str
    meeting_type: str | None
    item_number: str | None
    description: str | None
    kind: str
    vote: str
    against_management: bool
    rationale: str | None
    links: list[dict]  # rows of `stw_objective_vote_links` beside this vote or its filed twin, with `engagement_id`


def own_votes(session: Session, cuuid: uuid.UUID, today: str) -> list[Vote]:
    """One vote per item over all funds, at the meetings of our own votes dated up to `today`, newest first, then by item number.
    Items nobody decided are left out."""
    isins = _isins(session, cuuid)
    meetings = [m for m in _rows(session, """
        SELECT meeting_id, meeting_date, meeting_type, isin FROM vote_meetings
        WHERE source = :own AND (company_uuid = :u OR company_id IN :stw OR isin IN :isins)
        ORDER BY meeting_date DESC NULLS LAST, meeting_id""", own=OWN_VOTES, u=cuuid, stw=_stw_companies(session, cuuid, isins) or [""], isins=isins or [""])
        if m["meeting_date"] and m["meeting_date"][:10] <= today]
    if not meetings:
        return []
    items = _rows(session, """
        SELECT item_id, meeting_id, item_number, description, categories, proponent FROM vote_items
        WHERE meeting_id IN :m ORDER BY item_id""", m=[m["meeting_id"] for m in meetings])
    decisions: dict[str, list[dict]] = {}
    for d in _rows(session, """
            SELECT vd.item_id, vd.vote, vd.against_management, vd.rationale FROM vote_decisions vd JOIN vote_items vi ON vi.item_id = vd.item_id
            WHERE vi.meeting_id IN :m ORDER BY vd.decision_id""", m=[m["meeting_id"] for m in meetings]):
        decisions.setdefault(d["item_id"], []).append(d)
    twins = _filed_twins(session, meetings, [i["item_id"] for i in items])
    links = links_of(session, [*(i["item_id"] for i in items), *(f for filed in twins.values() for f in filed)])
    out = []
    for m in meetings:
        for item in sorted((i for i in items if i["meeting_id"] == m["meeting_id"]), key=_item_order):
            if not (house := _house_vote(decisions.get(item["item_id"], [])))["vote"]:
                continue
            filed = twins.get(item["item_id"], [])
            out.append(Vote(
                item["item_id"], m["meeting_id"], m["meeting_date"][:10], m["meeting_type"], item["item_number"], item["description"],
                kind_of(item["description"], item["categories"] or [], item["proponent"]), house["vote"], bool(house["against_management"]),
                house["rationale"], [x for i in (item["item_id"], *filed) for x in links.get(i, [])]))
    return out


def _filed_twins(session: Session, meetings: list[dict], own_items: list[str]) -> dict[str, list[str]]:
    """For an item of our own votes the items of the same number at a filed meeting of the same ISIN and day."""
    isins = sorted({m["isin"] for m in meetings if m["isin"]})
    if not isins:
        return {}
    filed = _rows(session, "SELECT meeting_id, isin, meeting_date FROM vote_meetings WHERE source <> :own AND isin IN :isins", own=OWN_VOTES, isins=isins)
    rows = _rows(session, "SELECT item_id, meeting_id, item_number FROM vote_items WHERE meeting_id IN :m", m=[f["meeting_id"] for f in filed] or [""])
    own = _rows(session, "SELECT item_id, meeting_id, item_number FROM vote_items WHERE item_id IN :i", i=own_items)
    out: dict[str, list[str]] = {}
    for m in meetings:
        twin_meetings = {f["meeting_id"] for f in filed if f["isin"] == m["isin"] and f["meeting_date"] and f["meeting_date"][:10] == m["meeting_date"][:10]}
        for o in (o for o in own if o["meeting_id"] == m["meeting_id"] and (o["item_number"] or "").strip()):
            number = o["item_number"].strip().lower()
            out[o["item_id"]] = [r["item_id"] for r in rows if r["meeting_id"] in twin_meetings and (r["item_number"] or "").strip().lower() == number]
    return out


def links_of(session: Session, item_ids: list[str]) -> dict[str, list[dict]]:
    """The rows of `stw_objective_vote_links` per item, with the engagement of their objective."""
    out: dict[str, list[dict]] = {}
    for row in _rows(session, """
            SELECT l.vote_item_id, l.link_type, l.link_note, l.created_at, o.engagement_id
            FROM stw_objective_vote_links l JOIN stw_objectives o ON o.objective_id = l.objective_id
            WHERE l.vote_item_id IN :i ORDER BY l.created_at, l.objective_id""", i=item_ids or [""]):
        out.setdefault(row["vote_item_id"], []).append(row)
    return out


def reviewed(links: list[dict]) -> dict | None:
    """A vote with a `historical_context` row was reviewed; the newest row says why and when."""
    rows = [x for x in links if x["link_type"] == "historical_context"]
    return {"reason": rows[-1]["link_note"] or "", "on": rows[-1]["created_at"][:10]} if rows else None


def vote_lines(votes: list[Vote], topics: list[Facts]) -> list[dict]:
    """The answer's `votes` (decisions 7 and 8)."""
    out = []
    open_ids = {t.engagement_id for t in topics}
    for v in votes:
        by_link = {x["engagement_id"] for x in v.links if x["engagement_id"] in open_ids}
        ids = linked(topics, v.kind, v.date, by_link)
        done = reviewed(v.links)
        reason, gap_ids = (None, []) if v.against_management or done else gap_of(topics, ids, v.date)
        out.append({
            "item_id": v.item_id, "meeting_id": v.meeting_id, "date": v.date, "meeting_type": v.meeting_type, "item_number": v.item_number,
            "description": v.description, "vote": v.vote, "against_management": v.against_management, "rationale": v.rationale,
            "link": "gap" if reason else "aligned" if ids else "standalone", "engagement_ids": ids, "gap_engagement_ids": gap_ids,
            "gap_reason": reason, "reviewed": done})
    return out
