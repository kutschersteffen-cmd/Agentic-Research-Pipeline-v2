"""How we vote on the topic of an engagement's goal (spec `engagement-votes-targets`): one line per shareholder meeting, whether
our votes fit the open goal, and what a person does about a line. ARP never votes; a change goes to the Proxy Desk as a request."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from datetime import date, timedelta
from typing import Annotated, Literal, NamedTuple

from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from arp.db.session import transaction
from arp.domains.stewardiq import vote_store
from arp.domains.stewardiq.company_stewardship import OPEN_ENGAGEMENT, _day
from arp.domains.stewardiq.desk.engagement_actions import Desk, Editing, OptionalText, Text
from arp.domains.stewardiq.desk.engagements import ENGAGEMENTS, OF_THESE, goal_of, today
from arp.domains.stewardiq.desk.lists import DeskError
from arp.domains.stewardiq.desk.theme_texts import current_names
from arp.domains.stewardiq.desk.themes import theme_of
from arp.domains.stewardiq.vote_workflow import MIN_REASON_CHARS, VoteRefused
from arp.domains.stewardiq.war_room import FILING_SOURCE, _rows
from arp.schemas.common import now_iso
from arp.stewardship.voting_kinds import classify

NOTES = "vote_notes"  # in the details of an engagement, by meeting
BACK = timedelta(days=365)

Topic = Literal["pay", "board", "audit", "climate", "people", "capital"]
State = Literal["not_recommended", "before_goal", "fits", "explained", "other_topic", "with_board", "to_check"]
Answer = Literal["reason", "other_topic"]

TOPIC_OF_KIND: dict[str, Topic] = {
    "say_on_pay": "pay", "remuneration_policy": "pay", "equity_plan": "pay", "director_election": "board", "auditor_ratification": "audit",
    "shareholder_proposal_environmental": "climate", "say_on_climate": "climate", "shareholder_proposal_social": "people",
    "share_issuance": "capital", "share_buyback": "capital", "capital_structure": "capital",
}
_TOPIC_OF_THEME: dict[str, Topic] = {
    "transition": "climate", "nature": "climate", "supply_chain_human_rights": "people", "norm_violations": "people", "financial_matters": "capital"}
_PAY = {"pay", "remuneration", "compensation", "incentive", "bonus"}
_GOVERNANCE_WORDS: dict[Topic, set[str]] = {"board": {"board", "director", "directors", "chair", "independence"}, "audit": {"auditor", "auditors"}}
_ORDER: tuple[Topic, ...] = ("pay", "board", "audit", "climate", "people", "capital")


class GoalVoteItem(BaseModel):
    item_id: str
    number: str | None
    text: str
    board: str
    vote: str | None  # ours; before a meeting the one recommended so far
    status: str | None  # of the recommendation
    against_board: bool


class GoalVoteNote(BaseModel):
    answer: Answer
    text: str | None
    by: str
    at: str


class GoalVoteLine(BaseModel):
    meeting_id: str
    day: str
    ahead: bool
    items: list[GoalVoteItem]
    state: State
    note: GoalVoteNote | None


class GoalVotes(BaseModel):
    topics: list[Topic]
    lines: list[GoalVoteLine]


class GoalVoteNoteIn(BaseModel):
    answer: Answer
    text: OptionalText = None

    @model_validator(mode="after")
    def _reason(self) -> GoalVoteNoteIn:
        if self.answer == "reason" and not self.text:
            raise ValueError("Write the reason.")
        return self


class AgainstBoardIn(BaseModel):
    item_ids: Annotated[list[str], Field(min_length=1)]
    reason: Annotated[Text, Field(min_length=MIN_REASON_CHARS)]


class _Goal(NamedTuple):
    """An engagement as far as votes concern it."""

    engagement_id: str
    company_uuid: str
    topics: list[Topic]
    since: str
    is_open: bool
    notes: dict[str, dict]


# --- rules


def topic_of_item(description: str | None, categories: list[str], proponent: str | None) -> Topic | None:
    kind = classify(description, categories, proponent)[0]
    if kind == "shareholder_proposal_governance" and "OTHER SOCIAL ISSUES" in categories:  # how our own votes name every social one
        return "people"
    return TOPIC_OF_KIND.get(kind)


def topics_of(theme_id: str, goal: str) -> list[Topic]:
    words = set(re.findall(r"\w+", goal.lower()))
    found: set[Topic | None] = {_TOPIC_OF_THEME.get(theme_id), "pay" if words & _PAY else None}
    if theme_id in ("corporate_governance", "individual"):
        found |= {topic for topic, named in _GOVERNANCE_WORDS.items() if words & named}
    return [t for t in _ORDER if t in found]


def _goes_against(vote: str | None, board: str | None) -> bool:
    """Without a stored recommendation the board is for its item; an `abstain` then does not count, as our sources store it
    for many elections of directors without calling it a vote against management."""
    return vote is not None and vote != (board or "for") and not (board is None and vote == "abstain")


def state_of(items: list[GoalVoteItem], day: str, ahead: bool, goal: _Goal, note: dict | None) -> State:
    counted = [i for i in items if i.vote]
    if ahead and not counted:
        return "not_recommended"
    if day < goal.since:
        return "before_goal"
    if any(i.against_board for i in counted):
        return "fits"
    if note:
        return "explained" if note["answer"] == "reason" else "other_topic"
    return "to_check" if goal.is_open else "with_board"


# --- reading


def _goals(session: Session, engagements: list[dict]) -> list[_Goal]:
    """Of the engagements for a change that have a goal with a topic."""
    if not engagements:
        return []
    names, objectives, out = current_names(session), defaultdict(list), []
    for row in _rows(session, OF_THESE["objectives"], ids=[e["engagement_id"] for e in engagements]):
        objectives[row["engagement_id"]].append(row)
    for e in engagements:
        more, is_open = e["more"] or {}, e["status"] in OPEN_ENGAGEMENT
        goal = goal_of(objectives[e["engagement_id"]], more.get("result"), is_open)
        if not goal or not goal["description"] or not e["company_uuid"] or more.get("purpose") == "information":
            continue
        if topics := topics_of(theme_of(more.get("theme_id"), e["theme"], e["fir_theme"], names), goal["description"]):
            since = _day(goal["started_at"]) or _day(e["started_at"]) or ""
            out.append(_Goal(e["engagement_id"], str(e["company_uuid"]), topics, since, is_open, more.get(NOTES) or {}))
    return out


_ITEMS = """
    SELECT m.company_uuid::text AS company_uuid, m.meeting_id, (m.meeting_date AT TIME ZONE 'UTC')::date AS day, i.item_id, i.item_number,
           i.description, i.categories, i.proponent, lower(i.management_recommendation) AS board, {vote}
    FROM vote_meetings m JOIN vote_items i USING (meeting_id) {join}
    WHERE m.company_uuid::text IN :companies AND m.source <> :filing AND {when}
    ORDER BY m.meeting_date, m.meeting_id, i.item_id"""
_PAST = _ITEMS.format(
    vote="d.vote, NULL AS status", join="JOIN vote_decisions d ON d.item_id = i.item_id AND d.vote <> 'do_not_vote'",
    when="m.meeting_date >= :first AND m.meeting_date < :today")
_AHEAD = _ITEMS.format(
    vote="NULLIF(r.final_direction, 'refer') AS vote, r.status", join="LEFT JOIN vote_recommendations r ON r.item_id = i.item_id",
    when="m.meeting_date >= :today")


def _lines(session: Session, goals: list[_Goal], on: date) -> dict[str, list[GoalVoteLine]]:
    """By engagement, the next meeting first, then the newest."""
    if not goals:
        return {}
    asked = {"companies": sorted({g.company_uuid for g in goals}), "filing": FILING_SOURCE, "today": f"{on}T00:00:00Z"}
    past = _by_topic(_rows(session, _PAST, first=f"{on - BACK}T00:00:00Z", **asked))
    ahead = _by_topic(_rows(session, _AHEAD, **asked))
    return {g.engagement_id: [*_of_goal(ahead, g, True)[:1], *reversed(_of_goal(past, g, False))] for g in goals}


def _by_topic(rows: Iterable[dict]) -> dict[str, list[tuple[Topic, dict]]]:
    """By company, the earliest meeting first."""
    found = defaultdict(list)
    for row in rows:
        if topic := topic_of_item(row["description"], row["categories"] or [], row["proponent"]):
            found[row["company_uuid"]].append((topic, row))
    return found


def _of_goal(rows: dict[str, list[tuple[Topic, dict]]], goal: _Goal, ahead: bool) -> list[GoalVoteLine]:
    meetings: dict[str, dict[tuple[str, str | None], GoalVoteItem]] = {}
    days: dict[str, str] = {}
    for topic, r in rows.get(goal.company_uuid, ()):
        if topic in goal.topics:
            days[r["meeting_id"]] = r["day"]
            meetings.setdefault(r["meeting_id"], {})[r["item_id"], r["vote"]] = GoalVoteItem(
                item_id=r["item_id"], number=r["item_number"], text=(r["description"] or "").strip(), board=r["board"] or "for", vote=r["vote"], status=r["status"],
                against_board=_goes_against(r["vote"], r["board"]))
    out = []
    for meeting_id, by_item in meetings.items():
        items, note = sorted(by_item.values(), key=lambda i: vote_store._item_sort({"item_number": i.number})), goal.notes.get(meeting_id)
        out.append(GoalVoteLine(meeting_id=meeting_id, day=days[meeting_id], ahead=ahead, items=items, note=note,
                            state=state_of(items, days[meeting_id], ahead, goal, note)))
    return out


def goal_votes(session: Session, engagement_id: str) -> GoalVotes:
    rows = _rows(session, f"{ENGAGEMENTS} WHERE e.engagement_id = :id", id=engagement_id)
    if not rows:
        raise DeskError(404, "Engagement not found")
    goals = _goals(session, rows)
    return GoalVotes(topics=goals[0].topics if goals else [], lines=_lines(session, goals, today()).get(engagement_id, []))


def of_engagements(session: Session, engagements: list[dict]) -> dict[str, GoalVotes]:
    """`goal_votes` of several engagements (rows of `ENGAGEMENTS`) at once; those without a goal with a topic are left out."""
    goals = _goals(session, engagements)
    lines = _lines(session, goals, today())
    return {g.engagement_id: GoalVotes(topics=g.topics, lines=lines.get(g.engagement_id, [])) for g in goals}


def votes_to_check(dsn: str) -> list[str]:
    """The open engagements with a vote that waits for a person."""
    with transaction(dsn) as session:
        goals = _goals(session, _rows(session, f"{ENGAGEMENTS} WHERE e.status IN :open", open=OPEN_ENGAGEMENT))
        lines = _lines(session, goals, today())
    return sorted(e for e, found in lines.items() if any(line.state == "to_check" for line in found))


# --- what a person does


def _line(e: Editing, meeting_id: str) -> GoalVoteLine:
    line = next((v for v in goal_votes(e.session, e.row.engagement_id).lines if v.meeting_id == meeting_id), None)
    if line is None:
        raise DeskError(404, "This meeting has no vote on the goal.")
    return line


def store_note(e: Editing, meeting_id: str, note: GoalVoteNote) -> None:
    """The note of a line, in the open `Editing`; the caller writes the line of the log."""
    e.set_details(**{NOTES: {**(e.details.get(NOTES) or {}), meeting_id: note.model_dump()}})


def keep_note(desk: Desk, engagement_id: str, meeting_id: str, body: GoalVoteNoteIn) -> None:
    with desk.editing(engagement_id) as e:
        line = _line(e, meeting_id)
        if line.state in ("fits", "before_goal", "not_recommended"):
            raise DeskError(409, "This vote needs no reason. Reload the page.")
        note = GoalVoteNote(answer=body.answer, text=body.text, by=desk.by, at=now_iso())
        store_note(e, meeting_id, note)
        title = "Reason for a vote with the board" if body.answer == "reason" else "Vote is not about this goal"
        e.log("vote", title, body.text, f"Meeting of {line.day}")


def take_note_back(desk: Desk, engagement_id: str, meeting_id: str) -> None:
    with desk.editing(engagement_id) as e:
        notes = dict(e.details.get(NOTES) or {})
        if notes.pop(meeting_id, None) is None:
            raise DeskError(404, "There is no note on this vote.")
        e.set_details(**{NOTES: notes or None})
        e.log("vote", "Note on a vote taken back")


def ask_against_board(desk: Desk, engagement_id: str, meeting_id: str, body: AgainstBoardIn, user_id: str, role: str) -> list[str]:
    """The same request as `Override` in the Proxy Desk, for each item; all or none. Gives the ids
    of the changed recommendations."""
    changed = []
    with desk.editing(engagement_id) as e:
        line = _line(e, meeting_id)
        items = {i.item_id: i for i in line.items}
        if not line.ahead or not set(body.item_ids) <= set(items):
            raise DeskError(404, "This item is not on the agenda of the next meeting for this goal.")
        if vote_store.frozen_at(e.session, meeting_id):
            raise DeskError(409, "The votes of this meeting are released. Open it again in the Proxy Desk first.")
        for item in (items[i] for i in dict.fromkeys(body.item_ids)):
            rec_id = vote_store.recommendation_id(e.session, item.item_id)
            if rec_id is None:
                raise DeskError(409, "The Proxy Desk has not evaluated this item yet.")
            try:
                vote_store.act(e.session, rec_id, "override", user_id, role, direction="for" if item.board == "against" else "against", reason=body.reason)
            except VoteRefused as refused:
                raise DeskError(refused.status, refused.message) from None
            changed.append(rec_id)
        e.log("vote", "Vote against the board requested", body.reason, f"Meeting of {line.day}")
    return changed
