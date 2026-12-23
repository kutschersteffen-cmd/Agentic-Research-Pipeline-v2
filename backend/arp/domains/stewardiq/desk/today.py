"""What waits for a person on the desk (spec `engagement-desk`, slice 5): the page Today. Read-only; everything in it comes
from the open engagements and this year's list."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from datetime import date, timedelta
from itertools import chain
from typing import Literal

from pydantic import BaseModel

from arp.db.session import transaction
from arp.domains.data_hub.public import HeldOn
from arp.domains.stewardiq.desk.campaigns import Actor, Campaign
from arp.domains.stewardiq.desk.engagements import OpenEngagement, open_engagements, today
from arp.domains.stewardiq.desk.expectations import Expectations
from arp.domains.stewardiq.desk.list_view import list_view
from arp.domains.stewardiq.desk.lists import EngagementLists, this_year
from arp.domains.stewardiq.desk.reports import Reports
from arp.domains.stewardiq.desk.today_letters import WaitingLetter, letters_waiting
from arp.domains.stewardiq.war_room import _rows

PLANNED_DAYS = 7
NEXT_SHOWN = 5

WaitingKind = Literal["next_step", "promise", "no_reply", "letter", "joint_check", "legal_check", "report"]
ACTIONS: dict[WaitingKind, str] = {
    "next_step": "Log contact", "promise": "Check", "no_reply": "Decide", "letter": "Read letter",
    "joint_check": "Record check", "legal_check": "Record check", "report": "Finish",
}


class Line(BaseModel):
    company_uuid: str | None  # null when the engagement belongs to no registry company
    company: str
    engagement_id: str
    text: str
    due: str | None


class WaitingLine(Line):
    """A report and letters to many companies stand under their own name and belong to no engagement."""

    engagement_id: str | None
    campaign_id: str | None = None
    report_id: str | None = None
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


def today_page(dsn: str, actor: Actor, mine: bool, sees_holdings: bool, held: Callable[[], HeldOn | None]) -> Today:
    """`mine` keeps the engagements this person leads, the letters they may read and the reports they wrote on. `held` reads all holdings,
    so it is asked only when needed."""
    on = today()
    with transaction(dsn) as session:
        everyone = open_engagements(session)
    engagements = [e for e in everyone if not mine or (e.lead or "").lower() == actor.name.lower()]
    letters = [w for w in letters_waiting(dsn, everyone, actor) if w.kind == "letter" or w.about in engagements]
    waiting = _by_due(chain(
        (line for e in engagements for line in _waiting(e, on.isoformat())),
        map(_letter_line, letters),
        _unfinished(dsn, actor.name if mine else None, sees_holdings),
    ))
    lists = EngagementLists(dsn)
    listed = bool(lists.all())
    return Today(
        waiting=waiting, planned=_by_due(line for e in engagements for line in _planned(e, on)),
        promises=_by_due(_line(e, p.text, p.due) for e in engagements for p in e.promises if p.status == "open"),
        next=_next(dsn, lists, held()) if listed and not waiting else [], setup=None if listed else _setup(dsn, held()))


def _by_due(lines: Iterable[Line]) -> list:
    """By date, undated last."""
    return sorted(lines, key=lambda line: (line.due or "9999", line.company.lower(), line.engagement_id or ""))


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


def _letter_line(waiting: WaitingLetter) -> WaitingLine:
    kind, about, text = waiting
    if isinstance(about, Campaign):
        return WaitingLine(company_uuid=None, company=about.name, engagement_id=None, campaign_id=about.id, text=text, due=None, kind=kind, action=ACTIONS[kind])
    return _line(about, text, None, WaitingLine, kind=kind, action=ACTIONS[kind])


def _unfinished(dsn: str, author: str | None, sees_holdings: bool) -> Iterator[WaitingLine]:
    """The drafts of reports with open points; `author` keeps what this person wrote on."""
    for r in Reports(dsn, sees_holdings).all():
        if r.open_points and (author is None or author in r.authors):
            text = "1 point is open" if r.open_points == 1 else f"{r.open_points} points are open"
            yield WaitingLine(company_uuid=None, company=r.title, engagement_id=None, report_id=r.id, text=text, due=r.due, kind="report", action=ACTIONS["report"])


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
