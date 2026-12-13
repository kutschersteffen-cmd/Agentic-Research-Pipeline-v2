"""Tests run the jobs a request queued in the test process, as `arp worker run` would (spec postgres-job-engine)."""

import asyncio

from sqlalchemy import create_engine, text

from arp.config import get_settings
from arp.job_runtime.jobs import run_now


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
