"""What the control stores: one document per meeting, the entries of the tracker (without their text), its settings and how the
last check went."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from datetime import date

from pydantic import BaseModel, Field

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.stewardiq.desk.lists import STALE, DeskError
from arp.domains.stewardiq.tracker.aladdin import Entry
from arp.domains.stewardiq.tracker.meetings import Meeting, TeamMember
from arp.domains.stewardiq.tracker.outlook import CalendarRead, Event

MEETINGS, CONTROL = "tracker_meetings", "tracker_control"


class ControlSettings(BaseModel):
    version: int = 0
    reminders_on: bool = False
    escalate_after: int = Field(28, ge=22, le=90)  # days after the meeting
    team: list[TeamMember] = []


class LastReading(BaseModel):
    """How reading one of the two systems went."""

    at: str | None = None  # the last time it worked
    error: str | None = None


class LastCheck(BaseModel):
    started_at: str | None = None
    finished_at: str | None = None
    outlook: LastReading = LastReading()
    aladdin: LastReading = LastReading()
    own_domain: str = ""  # of the watched mailbox


class TrackerStore:
    def __init__(self, dsn: str) -> None:
        self.dsn = dsn
        self._meetings = JsonDocumentRepo(dsn, MEETINGS)
        self._control = JsonDocumentRepo(dsn, CONTROL)

    # --- meetings

    def meetings(self) -> dict[str, Meeting]:
        return {key: Meeting.model_validate(doc) for key, doc in self._meetings.list_items()}

    def put_events(self, read: CalendarRead, first: date, on: date) -> None:
        """The calendar as it is now. A meeting that was cancelled or made private goes. So does a coming one that is gone from the
        calendar; a past one that is gone stays, as it may have been held. A meeting moved to another day starts its reminders again."""
        stored, found, withdrawn = self.meetings(), {_key(e.id): e for e in read.events}, {_key(i) for i in read.withdrawn}
        for key, event in found.items():
            if key not in stored or stored[key].event != event:
                self._meetings.update(key, lambda doc, event=event: _with_event(doc, event))
        for key, m in stored.items():
            if key in withdrawn or (key not in found and m.event.day >= max(first, on).isoformat()):
                self._meetings.delete(key)

    def change(self, key: str, change: Callable[[Meeting], None]) -> Meeting:
        def updated(doc: dict | None) -> dict:
            if doc is None:
                raise DeskError(404, "No such meeting")
            meeting = Meeting.model_validate(doc)
            change(meeting)
            return meeting.model_dump()

        return Meeting.model_validate(self._meetings.update(key, updated))

    # --- the rest

    def entries(self) -> list[Entry]:
        doc = self._control.get("entries")
        return [Entry.model_validate(e) for e in doc["entries"]] if doc else []

    def put_entries(self, read: list[Entry], first: date) -> None:
        """What was read stands for its days; older entries stay as they were."""
        def updated(doc: dict | None) -> dict:
            now = {e.id: e.model_dump() for e in read}
            return {"entries": [*(e for e in (doc or {"entries": []})["entries"] if e["day"] < first.isoformat() and e["id"] not in now), *now.values()]}

        self._control.update("entries", updated)

    def add_entry(self, entry: Entry) -> None:
        self._control.update("entries", lambda doc: {
            "entries": [*(e for e in (doc or {"entries": []})["entries"] if e["id"] != entry.id), entry.model_dump()]})

    def last_check(self) -> LastCheck:
        return LastCheck.model_validate(self._control.get("check") or {})

    def note_check(self, **values) -> None:
        self._control.update("check", lambda doc: LastCheck.model_validate({**(doc or {}), **values}).model_dump())

    def settings(self) -> ControlSettings:
        return ControlSettings.model_validate(self._control.get("settings") or {})

    def put_settings(self, new: ControlSettings) -> ControlSettings:
        """`new.version` is the version the caller saw."""
        def updated(doc: dict | None) -> dict:
            if ControlSettings.model_validate(doc or {}).version != new.version:
                raise DeskError(409, STALE)
            return {**new.model_dump(), "version": new.version + 1}

        return ControlSettings.model_validate(self._control.update("settings", updated))


def _key(event_id: str) -> str:
    return hashlib.sha256(event_id.encode()).hexdigest()[:24]


def _with_event(doc: dict | None, event: Event) -> dict:
    meeting = Meeting.model_validate(doc) if doc else Meeting(event=event)
    if meeting.event.day != event.day:
        meeting.reminders = []
    meeting.event = event
    return meeting.model_dump()
