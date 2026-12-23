"""The page of the control: every meeting as it stands, and what a person can do with it."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import NamedTuple

from pydantic import BaseModel
from sqlalchemy.orm import Session

from arp.config import Settings
from arp.db.session import transaction
from arp.domains.stewardiq.desk.calendars import company_in, names_to_find
from arp.domains.stewardiq.desk.engagements import OpenEngagement
from arp.domains.stewardiq.desk.lists import DeskError
from arp.domains.stewardiq.tracker import aladdin, control, outlook
from arp.domains.stewardiq.tracker.aladdin import Aladdin, Entry, NewEntry
from arp.domains.stewardiq.tracker.meetings import (
    Dismissal,
    Judged,
    Known,
    Meeting,
    State,
    code_for,
    companies_of,
    domain_of,
    judged,
    member,
    next_step,
)
from arp.domains.stewardiq.tracker.remote import RemoteError
from arp.domains.stewardiq.tracker.store import LastReading, TrackerStore
from arp.domains.stewardiq.war_room import _rows
from arp.schemas.common import now_iso

MAY_BE_THERE = "The entry may be in Aladdin already. Look there first."
CREATING = timedelta(minutes=5)  # so long another click waits for the answer of Aladdin
SETTLED_SHOWN = timedelta(days=90)
CHECK_RUNS = timedelta(minutes=15)


class Connection(BaseModel):
    name: str
    needs: list[str]  # the settings that are not there yet
    reading: LastReading


class EntryOut(BaseModel):
    id: str
    subject: str
    day: str
    author: str | None
    linked_by: str | None  # None: found by company and day


class ReminderOut(BaseModel):
    step: int
    at: str
    to: str
    state: str


class NextMail(BaseModel):
    step: int
    on: str
    to: str | None  # None: no address known


class MeetingOut(BaseModel):
    id: str
    state: State
    problem: str | None
    day: str
    start: str
    end: str
    title: str
    people: list[str]
    web_link: str | None
    company_uuid: str | None
    company: str | None
    engagement_id: str | None
    topics: list[str]  # the open goals with the company, else the theme
    lead: str | None
    entry: EntryOut | None
    free_entries: list[EntryOut]  # of the same company, without a meeting
    dismissed: Dismissal | None
    reminders: list[ReminderOut]
    next_mail: NextMail | None
    create_unsure: bool  # a try to create the entry may have reached Aladdin


class TrackerPage(BaseModel):
    connections: list[Connection]
    checked_at: str | None
    checking: bool
    reminders_on: bool
    team: list[str]
    meetings: list[MeetingOut]


class EntryDraft(BaseModel):
    """What the form for a new entry starts with."""

    subject: str
    text: str
    company_code: str | None  # what Aladdin will file the entry under


class Actor(NamedTuple):
    settings: Settings
    store: TrackerStore
    name: str


def today() -> date:
    return datetime.now(UTC).date()


def tracker_page(settings: Settings, store: TrackerStore) -> TrackerPage:
    meetings, check, rules, on = store.meetings(), store.last_check(), store.settings(), today()
    ours = control.known(store, meetings)
    found = judged(meetings, ours, on)
    free = _free_entries(found, ours)
    out = [_shown(key, j, ours, free, rules.escalate_after) for key, j in found.items() if not _over(j, on)]
    return TrackerPage(
        connections=[Connection(name="Outlook", needs=control.missing_settings(settings, outlook.NEEDED), reading=check.outlook),
                     Connection(name="Aladdin", needs=control.missing_settings(settings, aladdin.NEEDED), reading=check.aladdin)],
        checked_at=check.finished_at, checking=_running(check.started_at, check.finished_at), reminders_on=rules.reminders_on,
        team=[m.name for m in rules.team], meetings=sorted(out, key=lambda m: (m.start, m.id)))


def _running(started: str | None, finished: str | None) -> bool:
    return bool(started) and started > (finished or "") and datetime.fromisoformat(started) > datetime.now(UTC) - CHECK_RUNS


def _over(j: Judged, on: date) -> bool:
    """A settled meeting leaves the page after a while; one without an entry never does."""
    return j.state in ("in_tracker", "dismissed") and date.fromisoformat(j.meeting.event.day) < on - SETTLED_SHOWN


def _free_entries(found: dict[str, Judged], ours: Known) -> dict[str, list[EntryOut]]:
    taken = {j.entry.id for j in found.values() if j.entry} | {j.meeting.entry_id for j in found.values()}
    about, free = companies_of(ours.entries, ours.ours), defaultdict(list)
    for e in sorted(ours.entries, key=lambda e: e.day, reverse=True):
        if e.id not in taken and e.id in about:
            free[about[e.id]].append(_entry(e, None))
    return free


def _entry(e: Entry, linked_by: str | None) -> EntryOut:
    return EntryOut(id=e.id, subject=e.subject, day=e.day, author=e.author, linked_by=linked_by)


def _engagements(ours: Known, company: str | None) -> list[OpenEngagement]:
    return [e for e in ours.ours.engagements if company and e.company_uuid == company]


def _shown(key: str, j: Judged, ours: Known, free: dict[str, list[EntryOut]], escalate_after: int) -> MeetingOut:
    m, event, engaged = j.meeting, j.meeting.event, _engagements(ours, j.company_uuid)
    entry = _entry(j.entry, m.entry_by) if j.entry else None
    if m.entry_id and not entry:  # linked, but not among the entries that were read
        entry = EntryOut(id=m.entry_id, subject="", day=event.day, author=None, linked_by=m.entry_by)
    lead = member(ours.team, j.lead)
    due = next_step(m, escalate_after, lead.email if lead else "") if j.state == "missing" else None
    return MeetingOut(
        id=key, state=j.state, problem=j.problem, day=event.day, start=event.start, end=event.end, title=event.title, people=[p.name for p in event.people],
        web_link=event.web_link, company_uuid=j.company_uuid, company=ours.ours.names.get(j.company_uuid or ""),
        engagement_id=engaged[0].engagement_id if engaged else None, topics=list(dict.fromkeys(e.goal or e.theme for e in engaged)), lead=j.lead,
        entry=entry, free_entries=free.get(j.company_uuid or "", []) if j.state == "missing" else [], dismissed=m.dismissed,
        reminders=[ReminderOut(**r.model_dump()) for r in m.reminders],
        next_mail=due and NextMail(step=due.step, on=due.on.isoformat(), to=((lead.email if due.step < 4 else lead.manager_email) or None) if lead else None),
        create_unsure=m.create_unsure and not _creating(m))


# --- what a person does


SETTLED = "Somebody has settled this meeting already."


def _open(m: Meeting) -> None:
    if m.entry_id or m.dismissed:
        raise DeskError(409, SETTLED)


def _creating(m: Meeting) -> bool:
    return bool(m.creating_since) and datetime.fromisoformat(m.creating_since) > datetime.now(UTC) - CREATING


def dismiss(who: Actor, key: str, reason: str) -> None:
    def change(m: Meeting) -> None:
        _open(m)
        m.dismissed = Dismissal(by=who.name, at=now_iso(), reason=reason)

    who.store.change(key, change)


def reopen(who: Actor, key: str) -> None:
    """Takes back a link or `Not an engagement`. An entry in Aladdin stays there."""
    def change(m: Meeting) -> None:
        m.dismissed = m.entry_id = m.entry_by = None

    who.store.change(key, change)


def assign(who: Actor, key: str, company_uuid: str | None, lead: str | None) -> None:
    """Says which company the meeting was with and who leads; a field that is None stays."""
    def change(m: Meeting) -> None:
        if company_uuid:
            m.company_uuid, m.confirmed_by = company_uuid, who.name
        m.lead = lead or m.lead

    if company_uuid and company_uuid not in control.known(who.store, {key: _picked(who, key, company_uuid)}).ours.rows:
        raise DeskError(404, "No such company")
    who.store.change(key, change)


def _picked(who: Actor, key: str, company_uuid: str) -> Meeting:
    meeting = who.store.meetings().get(key)
    if not meeting:
        raise DeskError(404, "No such meeting")
    return meeting.model_copy(update={"company_uuid": company_uuid})


def _tracker(settings: Settings) -> Aladdin:
    if control.missing_settings(settings, aladdin.NEEDED):
        raise DeskError(503, "Aladdin is not set up yet.")
    return Aladdin(settings)


def link(who: Actor, key: str, entry_id: str, tracker: Aladdin | None = None) -> None:
    entry = next((e for e in who.store.entries() if e.id == entry_id), None)
    if not entry:
        try:
            entry = (tracker or _tracker(who.settings)).entry(entry_id)
        except RemoteError as exc:
            raise DeskError(502, str(exc)) from None
        if not entry:
            raise DeskError(404, "Aladdin has no entry with this id.")
        who.store.add_entry(entry)
    if any(m.entry_id == entry.id for other, m in who.store.meetings().items() if other != key):
        raise DeskError(409, "This entry already belongs to another meeting.")

    def change(m: Meeting) -> None:
        _open(m)
        m.entry_id, m.entry_by = entry.id, who.name

    who.store.change(key, change)


def create_entry(who: Actor, key: str, subject: str, text: str, looked: bool = False, tracker: Aladdin | None = None) -> str:
    """Writes the entry into Aladdin and links it. A second click while the first is under way is refused. So is one after a try
    whose answer was lost, until a person says that they `looked` in Aladdin and the entry is not there."""
    tracker = tracker or _tracker(who.settings)
    j, ours = _judged_one(who, key)
    if j.entry:  # found by the control since the page was opened
        raise DeskError(409, SETTLED)
    code = j.company_uuid and code_for(j.company_uuid, ours)
    if not code:
        raise DeskError(422, "Aladdin needs a code for the company, and this one has neither an entry there nor an ISIN here.")

    def claim(m: Meeting) -> None:
        _open(m)
        if _creating(m):
            raise DeskError(409, "This entry is being created already.")
        if m.create_unsure and not looked:
            raise DeskError(409, MAY_BE_THERE)
        m.creating_since, m.create_unsure = now_iso(), True

    who.store.change(key, claim)
    people = j.meeting.event.people
    new = NewEntry(subject=subject, text=text, day=date.fromisoformat(j.meeting.event.day), code=code,
                   topics=[e.theme for e in _engagements(ours, j.company_uuid)],
                   ours=[p for p in people if domain_of(p.email) in ours.own_domains], others=[p for p in people if domain_of(p.email) not in ours.own_domains])
    try:
        entry_id = tracker.create(new)
    except RemoteError as exc:
        who.store.change(key, _not_created if exc.refused else _maybe_created)
        raise DeskError(502, str(exc) if exc.refused else f"{exc} {MAY_BE_THERE}") from None
    who.store.add_entry(Entry(id=entry_id, subject=new.subject, author=who.name, day=new.day.isoformat(), day_of_meeting=True, codes=[code]))

    def created(m: Meeting) -> None:
        m.entry_id, m.entry_by, m.creating_since, m.create_unsure = entry_id, who.name, None, False

    who.store.change(key, created)
    return entry_id


def _not_created(m: Meeting) -> None:
    m.creating_since, m.create_unsure = None, False


def _maybe_created(m: Meeting) -> None:
    m.creating_since = None


def _judged_one(who: Actor, key: str) -> tuple[Judged, Known]:
    meetings = who.store.meetings()
    if key not in meetings:
        raise DeskError(404, "No such meeting")
    if date.fromisoformat(meetings[key].event.day) > today():
        raise DeskError(409, "This meeting has not been held yet.")
    ours = control.known(who.store, meetings)
    return judged(meetings, ours, today())[key], ours


def draft(who: Actor, key: str) -> EntryDraft:
    """The contact logged in ARP around that day, when there is one, so that nobody writes it twice."""
    j, ours = _judged_one(who, key)
    company, code = ours.ours.names.get(j.company_uuid or ""), j.company_uuid and code_for(j.company_uuid, ours)
    with transaction(who.store.dsn) as session:
        logged = _logged(session, [e.engagement_id for e in _engagements(ours, j.company_uuid)], date.fromisoformat(j.meeting.event.day))
    title = j.meeting.event.title
    named = not company or company_in(title, names_to_find({j.company_uuid: company}))
    return EntryDraft(subject=title if named else f"{company}: {title}", text="\n\n".join(logged), company_code=code.value if code else None)


def _logged(session: Session, engagements: list[str], day: date) -> list[str]:
    if not engagements:
        return []
    near = [(day + timedelta(days=n)).isoformat() for n in (-1, 0, 1)]
    return [r["summary"] for r in _rows(session, """
        SELECT summary FROM stw_activities WHERE engagement_id IN :engagements AND summary IS NOT NULL
        AND to_char(occurred_at, 'YYYY-MM-DD') IN :near ORDER BY occurred_at, activity_id""", engagements=engagements, near=near)]
