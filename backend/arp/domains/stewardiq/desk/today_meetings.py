"""The meetings on Today (spec `today-categories`): shareholder meetings of companies with an open engagement, with what we are
going to recommend, and our own meetings from the calendars people loaded."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from datetime import date, timedelta
from typing import NamedTuple

from sqlalchemy.orm import Session

from arp.domains.stewardiq import project_meetings
from arp.domains.stewardiq.desk.calendars import BACK, CalendarEvent
from arp.domains.stewardiq.desk.engagements import OpenEngagement
from arp.domains.stewardiq.desk.escalation import STAGES
from arp.domains.stewardiq.desk.today_lines import ACTIONS, AHEAD_DAYS, WaitingLine, line_of
from arp.domains.stewardiq.vote_backtest import POLICY
from arp.stewardship.config_store import PolicyStore

PREPARE_DAYS = 30


class Talk(NamedTuple):
    """A meeting of ours with a company, planned on an engagement or found in a calendar."""

    company_uuid: str
    company: str
    day: str
    title: str
    engagement: OpenEngagement | None
    event_id: str | None


def by_company(engagements: list[OpenEngagement]) -> dict[str, list[OpenEngagement]]:
    found = defaultdict(list)
    for e in engagements:
        if e.company_uuid:
            found[e.company_uuid].append(e)
    return found


# --- shareholder meetings


def shareholder_lines(session: Session, dsn: str, engagements: list[OpenEngagement], on: date) -> list[WaitingLine]:
    ours = by_company(engagements)
    if not ours:
        return []
    days = (on, on + timedelta(days=AHEAD_DAYS))
    found = project_meetings.list_meetings(session, dsn, list(ours), days, PolicyStore(dsn).active_version(POLICY))
    return [shareholder_line(m, ours[str(m["company_uuid"])], on) for m in found]


def shareholder_line(meeting: dict, engagements: list[OpenEngagement], on: date) -> WaitingLine:
    goals = "1 open engagement" if len(engagements) == 1 else f"{len(engagements)} open engagements"
    day, cutoff = meeting["meeting_date"].date(), meeting["cutoff_at"]
    parts = [f"Vote by {cutoff.date()}"] if cutoff else []
    return line_of(engagements[0], "shareholder_meetings", "shareholder_meeting", f"Shareholder meeting, {goals}", meeting_id=meeting["meeting_id"],
                   note=" · ".join([*parts, expected_vote(meeting, engagements)]), due=day.isoformat(), days=(day - on).days)


def expected_vote(meeting: dict, engagements: list[OpenEngagement]) -> str:
    """What our voting guidelines recommend so far, and whether it goes against what we announced in an engagement."""
    if meeting["not_evaluated"] == meeting["items"]:
        return "No vote recommended yet"
    counts = [(meeting["for"], "for"), (meeting["against"], "against"), (meeting["abstain"], "abstain"), (meeting["open"], "open")]
    text = "Recommended: " + ", ".join(f"{n} {word}" for n, word in counts if n)
    announced = any(STAGES.index(e.escalation_stage) >= STAGES.index("vote_against_management") for e in engagements)
    if announced and not meeting["against"] and not meeting["open"]:
        text += " · A vote against was planned here"
    return text


# --- our own meetings


def talks_of(engagements: list[OpenEngagement], events: list[CalendarEvent], names: dict[str, str]) -> list[Talk]:
    """Each meeting once, also when two people have it in their calendars or it is planned on the engagement too."""
    ours = by_company(engagements)
    found = {(v.company_uuid, v.day, v.title): v for v in events if v.company_uuid in names}
    held = {(v.company_uuid, v.day) for v in found.values()}
    planned = [Talk(e.company_uuid, e.company, e.planned_meeting, e.goal or e.theme, e, None) for e in engagements
               if e.company_uuid and e.planned_meeting and (e.company_uuid, e.planned_meeting) not in held]
    return planned + [Talk(v.company_uuid, names[v.company_uuid], v.day, v.title, next(iter(ours[v.company_uuid]), None), v.id) for v in found.values()]


def talk_lines(talks: list[Talk], contact_days: dict[str, set[str]], on: date) -> Iterator[WaitingLine]:
    """`contact_days` are the days with a stored contact per company. An entry a day off still counts as the one of a past meeting;
    for a meeting of today only one of today does."""
    for t in talks:
        day = date.fromisoformat(t.day)
        near = {(day + timedelta(days=n)).isoformat() for n in (-1, 0, 1)}
        logged = near & contact_days.get(t.company_uuid, set())
        if day == on and t.day in logged:
            continue
        if on <= day <= on + timedelta(days=PREPARE_DAYS):
            note = None if t.engagement else "No open engagement"
            yield _talk_line(t, "meeting", note, (day - on).days, "Prepare" if t.engagement else "New engagement")
        elif on - BACK <= day < on and not logged:
            yield _talk_line(t, "unlogged", "No entry yet", (on - day).days, ACTIONS["unlogged"])


def _talk_line(t: Talk, kind, note: str | None, days: int, action: str) -> WaitingLine:
    return WaitingLine(category="meetings", kind=kind, action=action, company_uuid=t.company_uuid, company=t.company, text=t.title, note=note,
                       engagement_id=t.engagement and t.engagement.engagement_id, due=t.day, days=days, event_id=t.event_id)
