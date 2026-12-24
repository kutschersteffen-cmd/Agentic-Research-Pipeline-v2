"""Our own votes of one company against its open topics (spec `company-360`, decisions 7 to 10): which topic a vote belongs to,
and which vote does not fit what we asked for. Reads only; acknowledging a gap is `desk/vote_gaps.py`."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from datetime import date
from types import MappingProxyType
from typing import NamedTuple

from sqlalchemy.orm import Session

from arp.domains.stewardiq.company_stewardship import _day, _is_active
from arp.domains.stewardiq.desk import goal_votes as goal
from arp.domains.stewardiq.desk.engagements import Topic
from arp.domains.stewardiq.desk.escalation import STAGE_LABELS, STAGES
from arp.domains.stewardiq.war_room import OWN_VOTES, _house_vote, _item_order, _rows
from arp.stewardship import voting

GAPS_SINCE = "2024-01-01"
NEW_REASON = "Voted with the board while the goal is open"  # decision 11, after the three reasons of decision 8
NOT_ABOUT = "Not about this goal"
KEPT = ("verified", "Fulfilled")
# The desk themes whose topics a vote of this kind belongs to (decision 7).
KINDS_OF_THEME = {
    "transition": ("shareholder_proposal_environmental",), "nature": ("shareholder_proposal_environmental",),
    "ai": ("shareholder_proposal_social",), "supply_chain_human_rights": ("shareholder_proposal_social",),
    "corporate_governance": ("say_on_pay", "shareholder_proposal_governance"),
}


_NONE: Mapping = MappingProxyType({})  # one empty mapping nobody can change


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
    notes: Mapping = _NONE  # meeting id: the note this engagement holds on that meeting's vote (`reason` or `other_topic`)
    topics: tuple = ()  # the topics of its goal
    checks: Mapping = _NONE  # meeting id: item ids of its past lines that wait for a person, by item number


def facts_for(session: Session, topics: list[Topic]) -> list[Facts]:
    """`facts_of` for each topic, with the lines of its goal's votes."""
    voted = goal.of_engagements(session, [t.row for t in topics])
    return [facts_of(t, voted.get(t.row["engagement_id"])) for t in topics]


def facts_of(topic: Topic, voted: goal.GoalVotes | None = None) -> Facts:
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
        notes=(topic.row["more"] or {}).get(goal.NOTES) or {},
        topics=tuple(voted.topics) if voted else (),
        checks={line.meeting_id: [i.item_id for i in line.items] for line in (voted.lines if voted else ()) if line.state == "to_check" and not line.ahead},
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
    return own_votes_many(session, [cuuid], today).get(str(cuuid), [])


def _isins_of(session: Session, cuuids: list[str]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {c: [] for c in cuuids}
    for r in _rows(session, "SELECT company_id, value FROM company_identifiers WHERE company_id IN :u AND scheme = 'ISIN' AND valid_to IS NULL", u=cuuids):
        found[str(r["company_id"])].append(r["value"])
    return found


def own_votes_many(session: Session, cuuids: list[uuid.UUID], today: str) -> dict[str, list[Vote]]:
    """`own_votes` of many companies with the same few queries; a company without a vote is left out."""
    if not cuuids:
        return {}
    us = [str(c) for c in cuuids]
    isins = _isins_of(session, us)
    keys: dict[str, set[str]] = {}
    for c, values in isins.items():
        for v in values:
            keys.setdefault(f"isin_{v}", set()).add(c)
    stw = {r["company_id"]: r["company_uuid"] for r in _rows(
        session, "SELECT company_id, company_uuid FROM stw_companies WHERE company_uuid IN :u OR company_id IN :keys", u=us, keys=list(keys) or [""])}
    owners = {sid: {str(cu) if cu else None, *keys.get(sid, ())} for sid, cu in stw.items()}  # the registry companies a stewardship company stands for
    by_isin: dict[str, set[str]] = {}
    for c, values in isins.items():
        for v in values:
            by_isin.setdefault(v, set()).add(c)
    meetings = [m for m in _rows(session, """
        SELECT meeting_id, meeting_date, meeting_type, isin, company_uuid, company_id FROM vote_meetings
        WHERE source = :own AND (company_uuid IN :u OR company_id IN :stw OR isin IN :isins)
        ORDER BY meeting_date DESC NULLS LAST, meeting_id""", own=OWN_VOTES, u=us, stw=list(stw) or [""], isins=list(by_isin) or [""])
        if m["meeting_date"] and m["meeting_date"][:10] <= today]
    if not meetings:
        return {}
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
    by_meeting: dict[str, list[dict]] = {}
    for item in items:
        by_meeting.setdefault(item["meeting_id"], []).append(item)
    ours = {c: [m for m in meetings if c in {str(m["company_uuid"]) if m["company_uuid"] else None, *owners.get(m["company_id"], ()), *by_isin.get(m["isin"], ())}] for c in us}
    return {c: votes for c, found in ours.items() if (votes := _votes_of(found, by_meeting, decisions, twins, links))}


def _votes_of(meetings: list[dict], items: dict[str, list[dict]], decisions: dict[str, list[dict]], twins: dict[str, list[str]], links: dict[str, list[dict]]) -> list[Vote]:
    out = []
    for m in meetings:
        for item in sorted(items.get(m["meeting_id"], ()), key=_item_order):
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


def _by_link(v: Vote, topics: list[Facts]) -> set[str]:
    open_ids = {t.engagement_id for t in topics}
    return {x["engagement_id"] for x in v.links if x["engagement_id"] in open_ids}


def _is_gap_by_rules(t: Facts, v: Vote, topics: list[Facts]) -> bool:
    """Decision 8 alone makes `v` a gap for `t`."""
    if v.against_management or reviewed(v.links) or v.date < GAPS_SINCE:
        return False
    return t.engagement_id in linked(topics, v.kind, v.date, _by_link(v, topics)) and _reason(t, v.date) is not None


def _chosen(votes: list[Vote], topics: list[Facts]) -> dict[tuple[str, str], str]:
    """Decision 11, (engagement, meeting) to the item that is a gap only because we voted with the board while the goal was open:
    the first of the line's own votes that is not against management, when no vote of the line is a gap by decision 8 or reviewed."""
    by_item, out = {v.item_id: v for v in votes}, {}
    for t in topics:
        for meeting_id, item_ids in t.checks.items():
            own = [by_item[i] for i in item_ids if i in by_item]
            if any(reviewed(v.links) or _is_gap_by_rules(t, v, topics) for v in own):
                continue
            if first := next((v for v in own if not v.against_management), None):
                out[t.engagement_id, meeting_id] = first.item_id
    return out


def _reasons(topics: list[Facts], v: Vote, base: list[str], picked: set[str]) -> list[tuple[int, str, str]]:
    """(rank, words, engagement id) of each topic the vote does not fit: decision 8 for the linked, decision 11 for the picked."""
    out = []
    for t in topics:
        found = _reason(t, v.date) if t.engagement_id in base and v.date >= GAPS_SINCE else None
        if found is None and t.engagement_id in picked:
            found = (3, NEW_REASON)
        if found:
            out.append((found[0], found[1], t.engagement_id))
    return out


def _newest(notes: dict[str, dict]) -> dict | None:
    if not notes:
        return None
    note = max(notes.values(), key=lambda n: n["at"])
    return {"reason": note["text"] or NOT_ABOUT, "on": note["at"][:10]}


def _line(v: Vote, topics: list[Facts], chosen: dict[tuple[str, str], str]) -> dict:
    base = linked(topics, v.kind, v.date, _by_link(v, topics))
    picked = {e for (e, meeting), item in chosen.items() if item == v.item_id and meeting == v.meeting_id}
    about = goal.TOPIC_OF_KIND.get(v.kind)
    noted = {t.engagement_id: t.notes[v.meeting_id] for t in topics if v.meeting_id in t.notes and (t.engagement_id in base or about in t.topics)}
    ids = [t.engagement_id for t in topics if t.engagement_id in {*base, *picked, *noted}]
    historical = reviewed(v.links)
    reasons = [] if v.against_management or historical else _reasons(topics, v, base, picked)
    left = [r for r in reasons if r[2] not in noted]  # a note reviews the vote for its engagement only
    first = min(left, key=lambda r: r[0], default=None)
    return {
        "item_id": v.item_id, "meeting_id": v.meeting_id, "date": v.date, "meeting_type": v.meeting_type, "item_number": v.item_number,
        "description": v.description, "vote": v.vote, "against_management": v.against_management, "rationale": v.rationale,
        "link": "gap" if first else "aligned" if ids else "standalone", "engagement_ids": ids, "gap_engagement_ids": [r[2] for r in left],
        "gap_reason": first and first[1], "reviewed": historical or (None if left else _newest(noted))}


def vote_lines(votes: list[Vote], topics: list[Facts]) -> list[dict]:
    """The answer's `votes` (decisions 7, 8 and 11)."""
    chosen = _chosen(votes, topics)
    return [_line(v, topics, chosen) for v in votes]
