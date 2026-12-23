"""What of one open engagement stands on Today, and in which category (spec `today-categories`). Pure: every rule here takes
its data and reads nothing."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import date, timedelta
from typing import Literal, NamedTuple, get_args

from pydantic import BaseModel

from arp.domains.stewardiq.desk.engagement_actions import ESCALATION_STEPS
from arp.domains.stewardiq.desk.engagements import OpenEngagement

AHEAD_DAYS = 90  # how far `Approaching timelines` and `Shareholder meetings` look; the page narrows it to 30 or 60

Category = Literal["missed", "approaching", "no_reply", "stalled", "shareholder_meetings", "meetings", "approvals"]  # most urgent first
CATEGORIES: tuple[str, ...] = get_args(Category)
WaitingKind = Literal["next_step", "promise", "goal", "no_reply", "stalled", "joint_check", "shareholder_meeting", "meeting", "unlogged",
                      "report", "letter", "legal_check", "not_in_tracker"]
ACTIONS: dict[WaitingKind, str] = {
    "next_step": "Log contact", "promise": "Check", "goal": "Open", "no_reply": "Decide", "stalled": "Open", "joint_check": "Record check",
    "shareholder_meeting": "Open vote", "meeting": "Prepare", "unlogged": "Log contact", "report": "Finish",
    "letter": "Read letter", "legal_check": "Record check", "not_in_tracker": "Open",
}


class WaitingLine(BaseModel):
    category: Category
    kind: WaitingKind
    action: str
    company_uuid: str | None  # null when the engagement belongs to no registry company
    company: str  # or the title of a report, or the name of letters to many companies
    engagement_id: str | None  # null for those, and for a meeting with a company we have no open engagement with
    text: str
    note: str | None = None
    due: str | None = None
    days: int | None = None  # late, left, or since the letter or the last movement
    meeting_id: str | None = None  # of a shareholder meeting
    event_id: str | None = None  # of a calendar entry
    report_id: str | None = None
    campaign_id: str | None = None  # of letters to many companies


class Dated(NamedTuple):
    """Something of an engagement that has a day."""

    kind: WaitingKind
    text: str
    due: str


def in_order(lines: Iterable[WaitingLine]) -> list[WaitingLine]:
    """By category, then by date; without one the longest waiting first."""
    return sorted(lines, key=lambda w: (CATEGORIES.index(w.category), w.due or "9999", -(w.days or 0), w.company.lower(), w.engagement_id or ""))


def line_of(e: OpenEngagement, category: Category, kind: WaitingKind, text: str, **more) -> WaitingLine:
    return WaitingLine(category=category, kind=kind, company_uuid=e.company_uuid, company=e.company, engagement_id=e.engagement_id, text=text,
                       **{"action": ACTIONS[kind], **more})


def lines_of(e: OpenEngagement, on: date, stalled_days: int, talks: list[str]) -> Iterator[WaitingLine]:
    """`talks` are the days on which a meeting with the company is planned."""
    timed = [line for d in _dated(e) if (line := _timed(e, d, on, talks))]
    yield from timed
    if e.no_reply_days:
        yield line_of(e, "no_reply", "no_reply", e.goal or e.theme, note=_standing(e), days=e.no_reply_days)
    if e.joint and e.joint.state == "waiting":
        yield line_of(e, "approvals", "joint_check", "The joint engagement waits for the check by Legal and Compliance")
    if all(line.kind == "goal" and line.category == "approaching" for line in timed) and not e.no_reply_days and not _has_plan(e, on, talks) and (still := _days(e.moved_on, on)) >= stalled_days:
        yield line_of(e, "stalled", "stalled", e.goal or e.theme, note=f"{e.step or 'Information talk'} · {_standing(e)}", days=still)


def _dated(e: OpenEngagement) -> Iterator[Dated]:
    if e.next_step and e.next_step.due:
        yield Dated("next_step", e.next_step.text, e.next_step.due)
    for p in e.promises:
        if p.status == "open" and p.due:
            yield Dated("promise", p.text, p.due)
    if e.goal and e.goal_due and e.step != "Delivered":
        yield Dated("goal", e.goal, e.goal_due)


def _timed(e: OpenEngagement, d: Dated, on: date, talks: list[str]) -> WaitingLine | None:
    """What is due today is not late yet."""
    left = -_days(d.due, on)
    if left < 0:
        return line_of(e, "missed", d.kind, d.text, note=_standing(e), due=d.due, days=-left)
    if left > AHEAD_DAYS:
        return None
    if d.kind == "next_step":
        return line_of(e, "approaching", d.kind, d.text, due=d.due, days=left)
    talk = next((t for t in sorted(talks) if on.isoformat() <= t <= d.due), None)
    action = {"action": "Prepare"} if d.kind == "promise" and left else {}
    return line_of(e, "approaching", d.kind, d.text, note=f"Meeting planned on {talk}" if talk else "No meeting planned before", due=d.due, days=left, **action)


def _has_plan(e: OpenEngagement, on: date, talks: list[str]) -> bool:
    """A step or promise with a day still to come, or a planned meeting; the date of the goal alone moves nothing."""
    return any(d.kind != "goal" and d.due >= on.isoformat() for d in _dated(e)) or any(t >= on.isoformat() for t in talks)


def _standing(e: OpenEngagement) -> str:
    escalated = [f"Escalated: {ESCALATION_STEPS[e.escalation[-1].step]}"] if e.escalation else []
    return " · ".join([*escalated, f"Last contact {e.last_contact}" if e.last_contact else "No contact yet"])


def _days(day: str, on: date) -> int:
    """Since `day`; negative for a day to come."""
    return (on - date.fromisoformat(day)) // timedelta(days=1)
