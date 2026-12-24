"""What waits for a person on the desk (specs `engagement-desk`, slice 5, and `today-categories`): the page Today, put
together from the open engagements, the coming shareholder meetings, the loaded calendars and this year's list."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from typing import NamedTuple

from pydantic import BaseModel

from arp.db.session import transaction
from arp.domains.data_hub.public import HeldOn
from arp.domains.stewardiq.desk.calendars import Calendar, Calendars, match, read_ics
from arp.domains.stewardiq.desk.campaigns import Actor
from arp.domains.stewardiq.desk.desk_settings import desk_settings
from arp.domains.stewardiq.desk.engagements import open_engagements, today
from arp.domains.stewardiq.desk.expectations import Expectations
from arp.domains.stewardiq.desk.list_view import list_view, registry_rows
from arp.domains.stewardiq.desk.lists import EngagementLists, this_year
from arp.domains.stewardiq.desk.our_companies import our_companies
from arp.domains.stewardiq.desk.record import records_of
from arp.domains.stewardiq.desk.today_approvals import letter_lines, report_lines
from arp.domains.stewardiq.desk.today_letters import SentBack
from arp.domains.stewardiq.desk.today_lines import WaitingLine, in_order, lines_of
from arp.domains.stewardiq.desk.today_meetings import shareholder_lines, talk_lines, talks_of
from arp.domains.stewardiq.desk.today_tracker import watched_meetings
from arp.domains.stewardiq.war_room import _rows

NEXT_SHOWN = 5
NOW = ("missed", "no_reply", "stalled", "approvals")  # the categories in which something waits today


class NextCompany(BaseModel):
    company_uuid: str
    company: str
    themes: list[str]


class Setup(BaseModel):
    """What is done before there is an engagement list; `holdings` is null for a user who may not see them."""

    holdings: bool | None
    guidelines: bool
    first_contact: bool


class LoadedCalendar(BaseModel):
    """The calendar the person who asks has loaded."""

    loaded_at: str
    file_name: str
    events_read: int
    kept: int


class Today(BaseModel):
    waiting: list[WaitingLine]  # by category, the most urgent first
    next: list[NextCompany]  # only when nothing waits today and there is a list
    calendar: LoadedCalendar | None
    setup: Setup | None  # only while there is no list for any year


class Viewer(NamedTuple):
    actor: Actor
    mine: bool  # only the engagements this person leads and their own calendar
    held: Callable[[], HeldOn | None]  # reads all holdings, so it is asked only when needed
    sent_back: SentBack

    @property
    def name(self) -> str:
        return self.actor.name


def today_page(dsn: str, viewer: Viewer) -> Today:
    lists, calendars = EngagementLists(dsn), Calendars(dsn).all()
    own = calendars.get(viewer.name)
    waiting = _waiting(dsn, viewer, [own] if viewer.mine and own else [] if viewer.mine else list(calendars.values()))
    listed, busy = bool(lists.all()), any(w.category in NOW for w in waiting)
    return Today(
        waiting=waiting, calendar=own and LoadedCalendar(**own.model_dump(include={"loaded_at", "file_name", "events_read"}), kept=len(own.events)),
        next=_next(dsn, lists, viewer.held()) if listed and not busy else [], setup=None if listed else _setup(dsn, viewer.held()))


def _waiting(dsn: str, viewer: Viewer, calendars: list[Calendar]) -> list[WaitingLine]:
    on = today()
    watched, known = watched_meetings(dsn, on, viewer.name if viewer.mine else None)  # the watched mailbox wins over a loaded file
    events = [e for c in calendars for e in c.events if (e.company_uuid, e.day) not in known]
    with transaction(dsn) as session:
        everyones = open_engagements(session)
        engagements = [e for e in everyones if not viewer.mine or (e.lead or "").lower() == viewer.name.lower()]
        names = {k: v["name"] for k, v in registry_rows(session, sorted({e.company_uuid for e in events})).items()}
        own = {e.engagement_id for e in engagements}  # comparing whole engagements takes seconds with thousands of them
        own_first = [*engagements, *(e for e in everyones if e.engagement_id not in own)]
        talks = [t for t in talks_of(own_first, events, names) if t.event_id or t.engagement.engagement_id in own]
        records = records_of(session, sorted({t.company_uuid for t in talks}))
        shareholder = shareholder_lines(session, dsn, engagements, on)
        stalled_days = desk_settings(session).stalled_days
    talk_days = defaultdict(list)
    for t in talks:
        talk_days[t.company_uuid].append(t.day)
    for w in watched:
        talk_days[w.company_uuid].append(w.due)
    return in_order([
        *(line for e in engagements for line in lines_of(e, on, stalled_days, talk_days[e.company_uuid])), *shareholder, *watched,
        *talk_lines(talks, {company: {c.day for c in r.contacts} for company, r in records.items()}, on),
        *report_lines(dsn, viewer.actor, viewer.mine, on), *letter_lines(dsn, everyones, own, viewer.actor, viewer.sent_back)])


def load_calendar(dsn: str, person: str, file_name: str, data: bytes) -> LoadedCalendar:
    """Keeps the meetings with companies of this year's list or with an open engagement."""
    events = read_ics(data)
    with transaction(dsn) as session:
        names = our_companies(session, dsn).names
    stored = Calendars(dsn).load(person, file_name, len(events), match(events, names, today()))
    return LoadedCalendar(loaded_at=stored.loaded_at, file_name=stored.file_name, events_read=stored.events_read, kept=len(stored.events))


def _next(dsn: str, lists: EngagementLists, held: HeldOn | None) -> list[NextCompany]:
    """The first companies of this year's list nobody has been in contact with, in the order of the list."""
    year = this_year()
    companies = list_view(dsn, year, lists.get(year), held).companies
    return [NextCompany(company_uuid=c.company_uuid, company=c.name, themes=c.themes) for c in companies if c.state == "none"][:NEXT_SHOWN]


def _setup(dsn: str, held: HeldOn | None) -> Setup:
    with transaction(dsn) as session:
        contact = bool(_rows(session, "SELECT 1 AS found FROM stw_activities LIMIT 1"))
    return Setup(holdings=held and bool(held.companies), guidelines=bool(Expectations(dsn).all()), first_contact=contact)
