"""Running a check: the job, and the three things that start one (a request, a release, the worker's clock)."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from arp.db.engine import get_engine
from arp.domains.data_hub.checks import store
from arp.domains.data_hub.ontology.check import check_ontology
from arp.job_runtime.jobs import enqueue, still_mine

JOB = "data_check"
TIMEOUT_S = 15 * 60
NIGHTLY_HOUR_UTC = 1
_LOCK = text("select pg_advisory_xact_lock(hashtext('data_check'))")
_ACTIVE = "select exists (select 1 from jobs where kind = 'data_check' and status in ('queued', 'running'))"


def run_check(dsn: str, job_id: int) -> None:
    """The job: the six rules, each in its own read-only transaction, then the result. A check that stops half way stores nothing."""
    started = time.monotonic()
    accepted = {rule_id: tuple(store.accepted_gaps(dsn, rule_id)) for rule_id in ("company_has_official_id", "company_has_sector")}
    results = check_ontology(dsn, examples=0, accepted=accepted, on_rule=lambda number: store.keep_progress(dsn, job_id, number))
    if not still_mine():  # the job timed out or was taken over: its thread is still running, and a newer check owns the result
        return
    store.keep_result(dsn, {
        "at": datetime.now(UTC).isoformat(), "took_s": max(1, round(time.monotonic() - started)),
        "rules": {r.rule.id: {"count": r.count, "of": r.of} for r in results}})


def start_check(dsn: str) -> bool:
    """Queues a check unless one is queued or running; True when it queued one. Looking and queueing happen under one lock that is
    held until the job row is committed, so two requests at the same moment start one check. It is a transaction lock: a failed
    read lets it go with the connection."""
    with get_engine(dsn).connect() as conn:
        conn.execute(_LOCK)
        if conn.execute(text(_ACTIVE)).scalar_one():
            return False
        enqueue(dsn, JOB, {})
        conn.commit()
        return True


def last_night(now: datetime) -> datetime:
    """The newest 01:00 UTC that is not after `now`."""
    day = now.astimezone(UTC).replace(hour=NIGHTLY_HOUR_UTC, minute=0, second=0, microsecond=0)
    return day if day <= now else day - timedelta(days=1)


def start_nightly_check(dsn: str, now: datetime) -> bool:
    """The worker's clock: starts a check when no `data_check` job was created since the last 01:00 UTC, so a night the worker missed is
    caught up and the first start of the worker brings the first result."""
    with get_engine(dsn).connect() as conn:
        since = conn.execute(text("select exists (select 1 from jobs where kind = 'data_check' and created_at >= :since)"),
                             {"since": last_night(now)}).scalar_one()
    return False if since else start_check(dsn)
