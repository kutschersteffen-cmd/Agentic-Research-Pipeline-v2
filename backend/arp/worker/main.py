"""Dedicated background worker process (`arp worker run`).

Runs all scheduled background jobs and the autonomous plan worker outside the
FastAPI HTTP process so the API can scale across multiple stateless workers.
A Postgres session-level advisory lock (`pg_try_advisory_lock`) guarantees that
at most one worker instance runs schedulers at a time; standby instances wait
until the lock is released and exit cleanly on SIGTERM/SIGINT.
"""

from __future__ import annotations

import asyncio
import logging
import signal
from contextlib import suppress
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from arp.config import Settings, get_settings
from arp.db.engine import _CONNECT_TIMEOUT_SECONDS
from arp.db.runs import RunStore
from arp.db.session import require_cutover, require_postgres
from arp.job_runtime.jobs import work
from arp.orchestration.plan_worker import start_plan_worker
from arp.runtime.container import wire as wire_runtime
from arp.runtime.schedulers import (
    get_calibration_scheduler,
    get_emerging_themes_scheduler,
    get_green_bond_search_scheduler,
    get_light_scan_scheduler,
    get_portfolio_monitoring_scheduler,
    get_publishing_scheduler,
    get_review_analytics_scheduler,
    get_scheduler,
    get_taxonomy_researcher_scheduler,
)
from arp.worker.data_states import data_states
from arp.worker.project_runs import project_runs
from arp.worker.research_watch import research_watch
from arp.worker.scheduled_runs import scheduled_runs
from arp.worker.trace_attempts import trace_attempts
from arp.worker.trace_retention import trace_retention
from arp.worker.tracker_control import tracker_control
from arp.worker.vds_autoload import vds_autoload

wire_runtime()

logger = logging.getLogger(__name__)

# Stable 64-bit Postgres advisory lock key ("ARPW" = 0x41525057).
ADVISORY_LOCK_KEY = 0x41525057


@lru_cache
def _leader_engine(dsn: str) -> Engine:
    """Unpooled engine dedicated to the worker leader lock so closing the connection ends the session."""
    connect_args = {} if "connect_timeout" in dsn else {"connect_timeout": _CONNECT_TIMEOUT_SECONDS}
    return create_engine(dsn, poolclass=NullPool, connect_args=connect_args)


def acquire_leader_lock(conn) -> bool:
    """Attempt a non-blocking session-level Postgres advisory lock."""
    return bool(conn.execute(text("SELECT pg_try_advisory_lock(:key)"), {"key": ADVISORY_LOCK_KEY}).scalar())


def release_leader_lock(conn) -> bool:
    """Release the session-level Postgres advisory lock."""
    return bool(conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": ADVISORY_LOCK_KEY}).scalar())


def _build_schedulers() -> list:
    return [
        get_scheduler(),
        get_taxonomy_researcher_scheduler(),
        get_calibration_scheduler(),
        get_emerging_themes_scheduler(),
        get_light_scan_scheduler(),
        get_portfolio_monitoring_scheduler(),
        get_publishing_scheduler(),
        get_review_analytics_scheduler(),
        get_green_bond_search_scheduler(),
    ]


def _install_signal_handlers(loop: asyncio.AbstractEventLoop, stop: asyncio.Event) -> None:
    for sig in (signal.SIGTERM, signal.SIGINT):
        with suppress(NotImplementedError, RuntimeError):
            loop.add_signal_handler(sig, stop.set)


async def run_worker(
    settings: Settings | None = None,
    *,
    stop_event: asyncio.Event | None = None,
    retry_seconds: float = 5.0,
    jobs_only: bool = False,
) -> None:
    """Run the background worker until `stop_event` or SIGTERM/SIGINT. Every instance runs jobs (`work()`); the
    schedulers and the plan worker run only in the one that holds the leader lock. `jobs_only`: the job loop alone."""
    cfg = settings or get_settings()
    dsn = require_postgres(cfg)
    require_cutover(cfg)
    cfg.ensure_dirs()

    stop = stop_event or asyncio.Event()
    if stop_event is None:
        _install_signal_handlers(asyncio.get_running_loop(), stop)

    jobs = asyncio.create_task(work(cfg, stop))
    try:
        if jobs_only:
            await jobs
        else:
            await _run_leader(cfg, dsn, stop, retry_seconds)
    finally:
        stop.set()
        await jobs
        logger.info("arp worker stopped cleanly")


LEADER_CHECK_SECONDS = 10  # how often the leader checks that its lock connection is still alive


async def _run_leader(cfg: Settings, dsn: str, stop: asyncio.Event, retry_seconds: float) -> None:
    """Leads while it can: a leader that loses its lock connection (network blip, failover) stops its schedulers at
    once and goes back to waiting for the lock, since another worker may hold it by then."""
    while not stop.is_set():
        try:
            await _lead_once(cfg, dsn, stop, retry_seconds)
        except OperationalError:  # Postgres is down for a moment (a restart, a failover): wait, as the job loop does
            logger.exception("Leader lock connection failed; trying again in %.1fs", retry_seconds)
            with suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=retry_seconds)


async def _lock_lost(conn, stop: asyncio.Event) -> None:
    """Waits until `stop` is set or the lock connection no longer answers (a session lock goes with it)."""
    while True:
        with suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=LEADER_CHECK_SECONDS)
        if stop.is_set():
            return
        try:  # off the loop: on a half-open connection the call can block for minutes
            await asyncio.to_thread(conn.execute, text("SELECT 1"))
        except Exception:  # noqa: BLE001 - any failure of the lock connection ends the leadership
            logger.warning("The leader lock connection is gone; stopping the schedulers", exc_info=True)
            return


async def _lead_once(cfg: Settings, dsn: str, stop: asyncio.Event, retry_seconds: float) -> None:
    # AUTOCOMMIT + NullPool avoids idle-in-transaction sessions and ensures connection close frees the lock.
    with _leader_engine(dsn).connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        acquired = False
        while not stop.is_set():
            if acquire_leader_lock(conn):
                acquired = True
                break
            logger.info("Another arp worker holds leader lock %s; waiting %.1fs", ADVISORY_LOCK_KEY, retry_seconds)
            with suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=retry_seconds)

        if not acquired:
            return

        logger.info("Acquired arp worker leader lock %s; starting schedulers", ADVISORY_LOCK_KEY)
        started: list = []
        plan_worker: asyncio.Task | None = None
        retention = asyncio.create_task(trace_retention(cfg))
        attempt_check = asyncio.create_task(trace_attempts(RunStore(dsn, cfg.runs_dir)))
        scheduled = asyncio.create_task(scheduled_runs(cfg))
        projects = asyncio.create_task(project_runs(cfg))
        vds = asyncio.create_task(vds_autoload(cfg))
        tracker = asyncio.create_task(tracker_control(cfg))
        releases = asyncio.create_task(data_states(cfg))
        research = asyncio.create_task(research_watch(cfg))
        try:
            for sched in _build_schedulers():
                sched.start()
                started.append(sched)
            if cfg.plan_worker_seconds > 0:
                plan_worker = start_plan_worker(cfg)
            await _lock_lost(conn, stop)
        finally:
            for task in (plan_worker, retention, attempt_check, scheduled, projects, vds, releases, tracker, research):
                if task is not None:
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task
            for sched in reversed(started):
                try:
                    sched.shutdown()
                except Exception:  # noqa: BLE001 - continue shutting down remaining schedulers
                    logger.warning("Scheduler %s failed during shutdown", type(sched).__name__, exc_info=True)
            with suppress(Exception):
                release_leader_lock(conn)
