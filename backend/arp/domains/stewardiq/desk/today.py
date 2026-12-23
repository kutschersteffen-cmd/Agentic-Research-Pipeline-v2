"""What waits for a person on the desk (spec `engagement-desk`, slice 5): the page Today. Read-only; everything in it comes
from the open engagements and this year's list."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel

from arp.db.session import transaction
from arp.domains.data_hub.public import HeldOn
from arp.domains.stewardiq.desk.engagements import OpenEngagement, open_engagements, today
from arp.domains.stewardiq.desk.expectations import Expectations
from arp.domains.stewardiq.desk.list_view import list_view
from arp.domains.stewardiq.desk.lists import EngagementLists, this_year
from arp.domains.stewardiq.war_room import _rows

PLANNED_DAYS = 7
NEXT_SHOWN = 5

WaitingKind = Literal["next_step", "promise", "no_reply", "joint_check"]
ACTIONS: dict[WaitingKind, str] = {
    "next_step": "Log contact", "promise": "Check", "no_reply": "Decide", "joint_check": "Record check",
}


class Line(BaseModel):
    company_uuid: str | None  # null when the engagement belongs to no registry company
    company: str
    engagement_id: str
    text: str
    due: str | None


class WaitingLine(Line):
    kind: WaitingKind
    action: str


class PlannedLine(Line):
    kind: Literal["next_step", "meeting"]


class NextCompany(BaseModel):
    company_uuid: str
    company: str
    themes: list[str]


class Setup(BaseModel):
    """What is done before there is an engagement list; `holdings` is null for a user who may not see them."""

    holdings: bool | None
    guidelines: bool
    first_contact: bool


class Today(BaseModel):
    waiting: list[WaitingLine]
    planned: list[PlannedLine]
    promises: list[Line]
    next: list[NextCompany]  # only when nothing waits and there is a list
    setup: Setup | None  # only while there is no list for any year


def today_page(dsn: str, lead: str | None, held: Callable[[], HeldOn | None]) -> Today:
    """`lead` keeps the engagements this person leads; None is the whole team. `held` reads all holdings, so it is asked only when needed."""
    on = today()
    with transaction(dsn) as session:
        engagements = [e for e in open_engagements(session) if lead is None or (e.lead or "").lower() == lead.lower()]
    waiting = _by_due(line for e in engagements for line in _waiting(e, on.isoformat()))
    lists = EngagementLists(dsn)
    listed = bool(lists.all())
    return Today(
        waiting=waiting, planned=_by_due(line for e in engagements for line in _planned(e, on)),
        promises=_by_due(_line(e, p.text, p.due) for e in engagements for p in e.promises if p.status == "open"),
        next=_next(dsn, lists, held()) if listed and not waiting else [], setup=None if listed else _setup(dsn, held()))


def _by_due(lines: Iterator[Line]) -> list:
    """By date, undated last."""
    return sorted(lines, key=lambda line: (line.due or "9999", line.company.lower(), line.engagement_id))


def _line(e: OpenEngagement, text: str, due: str | None, model: type[Line] = Line, **more) -> Line:
    return model(company_uuid=e.company_uuid, company=e.company, engagement_id=e.engagement_id, text=text, due=due, **more)


def _waiting(e: OpenEngagement, on: str) -> Iterator[Line]:
    def line(kind: WaitingKind, text: str, due: str | None = None) -> Line:
        return _line(e, text, due, WaitingLine, kind=kind, action=ACTIONS[kind])

    if e.next_step and e.next_step.due and e.next_step.due <= on:
        yield line("next_step", e.next_step.text, e.next_step.due)
    for p in e.promises:
        if p.status == "open" and p.due and p.due <= on:
            yield line("promise", p.text, p.due)
    if e.no_reply_days:
        yield line("no_reply", f"No reply for {e.no_reply_days} days")
    if e.joint and e.joint.state == "waiting":
        yield line("joint_check", "The joint engagement waits for the check by Legal and Compliance")


def _planned(e: OpenEngagement, on: date) -> Iterator[Line]:
    """A step due today already waits; a meeting today is still to come."""
    first, last = on.isoformat(), (on + timedelta(days=PLANNED_DAYS)).isoformat()
    if e.next_step and e.next_step.due and first < e.next_step.due <= last:
        yield _line(e, e.next_step.text, e.next_step.due, PlannedLine, kind="next_step")
    if e.planned_meeting and first <= e.planned_meeting <= last:
        yield _line(e, e.goal or e.theme, e.planned_meeting, PlannedLine, kind="meeting")


def _next(dsn: str, lists: EngagementLists, held: HeldOn | None) -> list[NextCompany]:
    """The first companies of this year's list nobody has been in contact with, in the order of the list."""
    year = this_year()
    companies = list_view(dsn, year, lists.get(year), held).companies
    return [NextCompany(company_uuid=c.company_uuid, company=c.name, themes=c.themes) for c in companies if c.state == "none"][:NEXT_SHOWN]


def _setup(dsn: str, held: HeldOn | None) -> Setup:
    with transaction(dsn) as session:
        contact = bool(_rows(session, "SELECT 1 AS found FROM stw_activities LIMIT 1"))
    return Setup(holdings=held and bool(held.companies), guidelines=bool(Expectations(dsn).all()), first_contact=contact)
