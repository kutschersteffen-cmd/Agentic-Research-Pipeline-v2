"""The meetings of the watched Outlook calendar on Today (spec `outlook-tracker-control`): those ahead and those without an entry
in the engagement tracker."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta
from typing import NamedTuple

from arp.domains.stewardiq.desk.today_lines import WaitingLine
from arp.domains.stewardiq.desk.today_meetings import PREPARE_DAYS
from arp.domains.stewardiq.tracker.control import known
from arp.domains.stewardiq.tracker.meetings import Judged, Known, judged
from arp.domains.stewardiq.tracker.store import TrackerStore


class Watched(NamedTuple):
    lines: list[WaitingLine]
    known: set[tuple[str, str]]  # company and day of every watched meeting, also of the settled ones and those of others


def watched_meetings(dsn: str, on: date, lead: str | None) -> Watched:
    """`lead` keeps the lines of one person."""
    store = TrackerStore(dsn)
    meetings = store.meetings()
    if not meetings:
        return Watched([], set())
    ours = known(store, meetings)
    found = {key: j for key, j in judged(meetings, ours, on).items() if j.company_uuid}
    own = {key: j for key, j in found.items() if not lead or (j.lead or "").lower() == lead.lower()}
    return Watched(list(_lines(own, ours, on)), {(j.company_uuid, j.meeting.event.day) for j in found.values()})


def _lines(found: dict[str, Judged], ours: Known, on: date) -> Iterator[WaitingLine]:
    for key, j in found.items():
        day = date.fromisoformat(j.meeting.event.day)
        engagement = next((e.engagement_id for e in ours.ours.engagements if e.company_uuid == j.company_uuid), None)
        line = {"category": "meetings", "company_uuid": j.company_uuid, "company": ours.ours.names[j.company_uuid], "text": j.meeting.event.title,
                "engagement_id": engagement, "due": day.isoformat(), "event_id": key}
        if j.state == "missing":
            yield WaitingLine(**line, kind="not_in_tracker", action="Open", note="Not in Aladdin yet", days=(on - day).days)
        elif j.state == "upcoming" and day <= on + timedelta(days=PREPARE_DAYS):
            yield WaitingLine(**line, kind="meeting", action="Prepare" if engagement else "New engagement",
                              note=None if engagement else "No open engagement", days=(day - on).days)
