"""Scheduled Argus runs (spec argus-run-backend, slice 5): when a schedule is next due, and the tick that starts the
due ones. The worker calls `run_due` every minute."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from arp.argus.start_request import StartRequest
from arp.db import schedule_store
from arp.db.session import transaction
from arp.db.trace_models import ScheduledRun
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import job_alive
from arp.storage.run_store import RunStore

logger = logging.getLogger(__name__)

BERLIN = ZoneInfo("Europe/Berlin")
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
_TIME = r"([01]\d|2[0-3]):([0-5]\d)"
_FORMATS = {
    "daily": re.compile(rf"daily {_TIME}"),
    "weekly": re.compile(rf"weekly ({'|'.join(WEEKDAYS)}) {_TIME}"),
    "monthly": re.compile(rf"monthly (0?[1-9]|1\d|2[0-8]) {_TIME}"),
}
FORMAT_HELP = "Use `daily HH:MM`, `weekly Mon HH:MM` (Mon to Sun) or `monthly D HH:MM` (D from 1 to 28), Berlin time."


def check_schedule(schedule: str) -> str:
    """The schedule string when it has one of the three formats, else ValueError."""
    kind = schedule.split(" ", 1)[0]
    if kind not in _FORMATS or not _FORMATS[kind].fullmatch(schedule):
        raise ValueError(FORMAT_HELP)
    return schedule


def next_slot(schedule: str, after: datetime) -> datetime:
    """The first slot of `schedule` strictly after `after`, in UTC. Slots are in Berlin time."""
    kind, *parts = check_schedule(schedule).split(" ")
    hour, minute = map(int, parts[-1].split(":"))
    day = parts[0] if len(parts) == 2 else None

    def on_day(d: date) -> bool:
        if kind == "weekly":
            return WEEKDAYS[d.weekday()] == day
        return kind == "daily" or d.day == int(day)

    first = after.astimezone(BERLIN).date()
    for offset in range(62):  # a monthly slot is at most a month away
        d = first + timedelta(days=offset)
        slot = datetime.combine(d, time(hour, minute), tzinfo=BERLIN)
        if on_day(d) and slot > after:
            return slot.astimezone(UTC)
    raise ValueError(FORMAT_HELP)  # not reached for a checked schedule


def _still_going(run_store: RunStore, run_id: str | None) -> bool:
    """The run has a queued job or a running one with a live lease: a run left "running" by a crashed worker is not going."""
    return job_alive(run_store.dsn, run_id)


Starter = Callable[[StartRequest, ScheduledRun], str]


def _claim_slot(now: datetime, schedule_id: str) -> tuple[dict, str | None] | None:
    """Moves the schedule to its next slot and commits at once (a crash while its run starts must not fire the slot again).
    Returns the saved request (JSON) and the last run id, or None when another tick took the schedule or it is no longer due."""
    with transaction() as s:
        row = s.scalars(select(ScheduledRun).where(
            ScheduledRun.schedule_id == schedule_id, ScheduledRun.enabled, ScheduledRun.next_run_at <= now,
        ).with_for_update(skip_locked=True)).first()
        if row is None:
            return None
        try:
            row.next_run_at = next_slot(row.schedule, now)
        except ValueError:  # a schedule string that never passed the check
            logger.error("Scheduled run %s has no valid schedule; disabled", row.schedule_id)
            row.enabled = False
        return row.start_request, row.last_run_id


def run_due(run_store: RunStore, start: Starter, now: datetime | None = None) -> list[str]:
    """Starts every due schedule and returns the new run ids. A schedule whose last run is still going (a job is queued or
    holds a lease) skips the slot (counted on that run as `params.skipped_slots`); missed slots are not run: `next_run_at`
    becomes the first slot after now, saved before the run starts."""
    now = now or datetime.now(UTC)
    with transaction() as s:
        due_ids = [row.schedule_id for row in schedule_store.due_schedules(s, now)]
    started: list[str] = []
    for schedule_id in due_ids:
        try:
            claimed = _claim_slot(now, schedule_id)
            if claimed is None:
                continue
            saved_request, last_run_id = claimed
            if _still_going(run_store, last_run_id):
                JobManager(run_store).add_skipped_slot(last_run_id)
                continue
            with transaction() as s:
                row = s.get(ScheduledRun, schedule_id)
                row.last_run_id = start(StartRequest.model_validate(saved_request), row)
                started.append(row.last_run_id)
        except Exception:  # noqa: BLE001 - one broken schedule must not stop the others
            logger.exception("Scheduled run %s failed to start", schedule_id)
    return started
