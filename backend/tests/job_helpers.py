"""Tests run the jobs a request queued in the test process, as `arp worker run` would (spec postgres-job-engine)."""

import asyncio
from datetime import timedelta

from sqlalchemy import create_engine, func, text, update

from arp.config import get_settings
from arp.db import models as m
from arp.db.session import transaction
from arp.job_runtime.jobs import run_now
from arp.refine import turns


def jobs(dsn: str, *where: str) -> list[dict]:
    """The rows of `jobs`, oldest first, optionally narrowed by SQL conditions."""
    sql = "SELECT id, kind, status, run_id, attempts, max_attempts, error, params FROM jobs"
    if where:
        sql += " WHERE " + " AND ".join(where)
    with create_engine(dsn).connect() as conn:
        return [dict(r._mapping) for r in conn.execute(text(sql + " ORDER BY id"))]


def run_queued(dsn: str) -> list[dict]:
    """Claims and runs every queued job in this process and returns their rows afterwards."""
    get_settings.cache_clear()
    ids = [j["id"] for j in jobs(dsn, "status = 'queued'")]
    asyncio.run(run_now(get_settings(), ids))
    return [j for j in jobs(dsn) if j["id"] in ids]


def reap_refine_turns() -> int:
    """The orphan sweep for refine turns, with every running turn made old first: a turn whose job is gone fails."""
    with transaction() as s:
        s.execute(update(m.RefineTurn).where(m.RefineTurn.status == "running").values(created_at=func.now() - timedelta(minutes=10)))
    return turns.sweep("")
