"""Rows of `scheduled_runs` (spec argus-run-backend, slice 5). Every function takes the caller's session."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.trace_models import ScheduledRun


def list_schedules(s: Session) -> list[ScheduledRun]:
    return list(s.scalars(select(ScheduledRun).order_by(ScheduledRun.name, ScheduledRun.schedule_id)))


def get_schedule(s: Session, schedule_id: str) -> ScheduledRun | None:
    return s.get(ScheduledRun, schedule_id)


def due_schedules(s: Session, now: datetime) -> list[ScheduledRun]:
    """Enabled schedules whose `next_run_at` has passed, locked so that no other tick takes them."""
    query = (select(ScheduledRun)
             .where(ScheduledRun.enabled, ScheduledRun.next_run_at <= now)
             .order_by(ScheduledRun.next_run_at)
             .with_for_update(skip_locked=True))
    return list(s.scalars(query))
