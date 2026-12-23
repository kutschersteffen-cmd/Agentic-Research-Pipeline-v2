"""The meetings of the watched Outlook calendar on Today (spec `outlook-tracker-control`): those ahead and those without an entry
in the engagement tracker."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta

from arp.domains.stewardiq.desk.today_lines import WaitingLine
from arp.domains.stewardiq.desk.today_meetings import PREPARE_DAYS
from arp.domains.stewardiq.tracker.control import known
from arp.domains.stewardiq.tracker.meetings import Judged, Known, judged
from arp.domains.stewardiq.tracker.store import TrackerStore


def tracker_lines(dsn: str, on: date, lead: str | None) -> list[WaitingLine]:
    """`lead` keeps the meetings of one person."""
    store = TrackerStore(dsn)
    meetings = store.meetings()
    if not meetings:
        return []
    ours = known(store, meetings)
    found = {key: j for key, j in judged(meetings, ours, on).items() if j.company_uuid and (not lead or (j.lead or "").lower() == lead.lower())}
    return list(_lines(found, ours, on))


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
