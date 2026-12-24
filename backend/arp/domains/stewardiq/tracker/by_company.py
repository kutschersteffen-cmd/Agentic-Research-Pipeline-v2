"""The meetings of the watched calendar by company, as they stand today (spec `company-360`, slice 4). Reads only."""

from __future__ import annotations

from collections import defaultdict

from arp.domains.stewardiq.tracker import control
from arp.domains.stewardiq.tracker.meetings import Judged, judged
from arp.domains.stewardiq.tracker.page import today
from arp.domains.stewardiq.tracker.store import TrackerStore


def meetings_by_company(store: TrackerStore) -> dict[str, list[Judged]]:
    """Without a connection the store holds no meeting, so nothing is read and nothing is shown."""
    meetings = store.meetings()
    if not meetings:
        return {}
    by_company: dict[str, list[Judged]] = defaultdict(list)
    for j in judged(meetings, control.known(store, meetings), today()).values():
        if j.company_uuid:
            by_company[j.company_uuid].append(j)
    return by_company


def tracker_view(found: list[Judged], topics: list[str]) -> dict:
    """`missing` newest first, `upcoming` the earliest; `topics` are the open goals of the company."""
    missing = sorted((j.meeting.event for j in found if j.state == "missing"), key=lambda e: e.start, reverse=True)
    coming = min((j.meeting.event for j in found if j.state == "upcoming"), key=lambda e: e.start, default=None)
    return {
        "missing": [{"date": e.day, "title": e.title} for e in missing],
        "upcoming": coming and {"date": coming.day, "time": coming.start, "title": coming.title, "people": [p.name for p in coming.people],
                                "topics": topics, "web_link": coming.web_link},
    }
