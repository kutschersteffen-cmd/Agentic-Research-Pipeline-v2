"""The calendar files people load on Today (spec `today-categories`): which events of an .ics file are meetings with a company
of ours. Only those are kept, with their day and title; no attendee, no text and no other event is stored."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator
from datetime import date, datetime, timedelta

from pydantic import BaseModel

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.stewardiq.case_studies.content import name_variants
from arp.domains.stewardiq.desk.lists import DeskError
from arp.schemas.common import now_iso

NAMESPACE = "engagement_calendars"
BACK, AHEAD = timedelta(days=60), timedelta(days=365)
_DAY = re.compile(r"\d{8}")
_FIELD = re.compile(r'((?:[^":]|"[^"]*")*):(.*)')  # a time zone name in quotes may hold a colon
_SHARE_CLASS = re.compile(r"\s+(?:class|cl|series)\.?\s+[a-z]$", re.IGNORECASE)
_PRIVATE = ("PRIVATE", "CONFIDENTIAL")


class CalendarEvent(BaseModel):
    id: str
    day: str
    title: str
    company_uuid: str


class Calendar(BaseModel):
    """What one person loaded; a new file takes the place of the one before."""

    loaded_at: str
    file_name: str
    events_read: int
    events: list[CalendarEvent]
    dismissed: list[str] = []  # stays, so that the next file does not bring them back


class RawEvent(BaseModel):
    uid: str
    day: date
    title: str
    people: str  # the names and addresses of organiser and attendees


def read_ics(data: bytes) -> list[RawEvent]:
    """The events of a calendar file without cancelled and private ones. A series counts with its first day only."""
    text = re.sub(r"\r?\n[ \t]", "", data.decode("utf-8-sig", errors="replace"))  # a long line goes on after a line break and a space
    if "BEGIN:VCALENDAR" not in text:
        raise DeskError(422, "This is not a calendar file (.ics).")
    return list(_events(text.splitlines()))


def _events(lines: list[str]) -> Iterator[RawEvent]:
    inside: list[str] = []  # the parts we are in; an alarm within an event has fields of the same names
    fields: dict[str, str] = {}
    people: list[str] = []
    for line in lines:
        field = _FIELD.match(line)
        head, value = field.groups() if field else (line, "")
        name = head.partition(";")[0].upper()
        if name == "BEGIN":
            inside.append(value.strip().upper())
            if inside[-1] == "VEVENT":
                fields, people = {}, []
        elif name == "END" and inside:
            if inside.pop() == "VEVENT" and (event := _event(fields, people)):
                yield event
        elif inside[-1:] == ["VEVENT"]:
            if name in ("ORGANIZER", "ATTENDEE"):
                people.append(line)
            fields.setdefault(name, value.strip())


def _event(fields: dict[str, str], people: list[str]) -> RawEvent | None:
    start = _DAY.match(fields.get("DTSTART", ""))
    if not start or fields.get("STATUS", "").upper() == "CANCELLED" or fields.get("CLASS", "").upper() in _PRIVATE:
        return None
    try:
        day = datetime.strptime(start.group(), "%Y%m%d").date()
    except ValueError:
        return None
    title = re.sub(r"\\([,;\\])", r"\1", re.sub(r"\\[nN]", " ", fields.get("SUMMARY", ""))).strip()
    return RawEvent(uid=fields.get("UID", ""), day=day, title=title or "Meeting", people=" ".join(people))


def _words(text: str) -> str:
    """Lower case and parted by single spaces, with one at each end, so that `in` finds whole words only."""
    return " ".join(["", *re.findall(r"[^\W_]+", text.lower()), ""])


def _short_name(name: str) -> str:
    """As people write it: without the share class, the legal form and the `N` of registered shares (`SIEMENS N AG`)."""
    return _words(name_variants((_SHARE_CLASS.sub("", name),))[-1]).removesuffix(" n ").rstrip() + " "


def names_to_find(companies: dict[str, str]) -> list[tuple[str, str]]:
    """The short name and the id of each company, the longest name first, as `company_in` takes them."""
    names = ((_short_name(name), uuid) for uuid, name in companies.items())
    return sorted((n for n in names if n[0].strip()), key=lambda n: (-len(n[0]), n))


def company_in(text: str, names: list[tuple[str, str]]) -> str | None:
    """The company a text names; of several the one with the longest name."""
    words = _words(text)
    return next((uuid for name, uuid in names if name in words), None)


def company_first_in(text: str, names: list[tuple[str, str]]) -> str | None:
    """The company whose name a text starts with."""
    words = _words(text)
    return next((uuid for name, uuid in names if words.startswith(name)), None)


def match(events: list[RawEvent], companies: dict[str, str], on: date) -> list[CalendarEvent]:
    """The events from 60 days ago to a year ahead that name one of these companies in the title or among the people. When
    several are named the longest name counts."""
    names = names_to_find(companies)
    found = {}
    for e in events:
        if not on - BACK <= e.day <= on + AHEAD:
            continue
        if company := company_in(f"{e.title} | {e.people}", names):
            key = hashlib.sha256(f"{e.uid}|{e.day}|{e.title}".encode()).hexdigest()[:16]
            found[key] = CalendarEvent(id=key, day=e.day.isoformat(), title=e.title, company_uuid=company)
    return list(found.values())


class Calendars:
    """One document per person."""

    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    def all(self) -> dict[str, Calendar]:
        return {person: Calendar.model_validate(doc) for person, doc in self._repo.list_items()}

    def load(self, person: str, file_name: str, events_read: int, events: list[CalendarEvent]) -> Calendar:
        """What anybody dismissed stays away."""
        anywhere = {event_id for calendar in self.all().values() for event_id in calendar.dismissed}

        def updated(doc: dict | None) -> dict:
            dismissed = sorted(anywhere | set((doc or {}).get("dismissed", [])))
            return Calendar(loaded_at=now_iso(), file_name=file_name, events_read=events_read, dismissed=dismissed,
                            events=[e for e in events if e.id not in dismissed]).model_dump()

        return Calendar.model_validate(self._repo.update(person, updated))

    def dismiss(self, event_id: str) -> None:
        """The event is no engagement, or needs no entry; it goes from every calendar that holds it."""
        holders = [person for person, calendar in self.all().items() if any(e.id == event_id for e in calendar.events)]
        if not holders:
            raise DeskError(404, "No such meeting")
        for person in holders:
            self._repo.update(person, lambda doc: _without(doc, event_id))


def _without(doc: dict | None, event_id: str) -> dict:
    calendar = Calendar.model_validate(doc)
    calendar.events = [e for e in calendar.events if e.id != event_id]
    calendar.dismissed = [*calendar.dismissed, event_id]
    return calendar.model_dump()
