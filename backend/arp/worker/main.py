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
from datetime import UTC, datetime
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.pool import NullPool

from arp.api.deps import (
    get_calibration_scheduler,
    get_emerging_themes_scheduler,
    get_portfolio_monitoring_scheduler,
    get_publishing_scheduler,
    get_review_analytics_scheduler,
    get_scheduler,
    get_taxonomy_researcher_scheduler,
)
from arp.api.routers import plans
from arp.config import Settings, get_settings
from arp.db.session import require_cutover, require_postgres
from arp.refine.turns import reap_stale_turns
from arp.research_desk.turn import reap_stale_desk_turns
from arp.runtime.container import wire as wire_runtime
from arp.storage.postgres import _CONNECT_TIMEOUT_SECONDS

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


_SEVEN_SCHEDULERS: tuple[str, ...] = (
    "scheduler",
    "taxonomy_researcher_scheduler",
    "calibration_scheduler",
    "emerging_themes_scheduler",
    "portfolio_monitoring_scheduler",
    "publishing_scheduler",
    "review_analytics_scheduler",
)

_ORIG_DEPS_GETTERS = {
    "scheduler": get_scheduler,
    "taxonomy_researcher_scheduler": get_taxonomy_researcher_scheduler,
    "calibration_scheduler": get_calibration_scheduler,
    "emerging_themes_scheduler": get_emerging_themes_scheduler,
    "portfolio_monitoring_scheduler": get_portfolio_monitoring_scheduler,
    "publishing_scheduler": get_publishing_scheduler,
    "review_analytics_scheduler": get_review_analytics_scheduler,
}


def _resolve_scheduler(name: str):
    from arp.api import deps

    local_fn = globals()[f"get_{name}"]
    orig_fn = _ORIG_DEPS_GETTERS[name]
    if local_fn is not orig_fn:
        return local_fn()
    return getattr(deps, f"get_{name}", local_fn)()


def _build_schedulers() -> list:
    return [_resolve_scheduler(name) for name in _SEVEN_SCHEDULERS]


def _install_signal_handlers(loop: asyncio.AbstractEventLoop, stop: asyncio.Event) -> None:
    for sig in (signal.SIGTERM, signal.SIGINT):
        with suppress(NotImplementedError, RuntimeError):
            loop.add_signal_handler(sig, stop.set)


def _shutdown_schedulers(started: list) -> None:
    for sched in reversed(started):
        try:
            if hasattr(sched, "shutdown"):
                sched.shutdown()
            elif hasattr(sched, "stop"):
                sched.stop()
        except Exception:  # noqa: BLE001 - continue shutting down remaining schedulers
            logger.warning("Scheduler %s failed during shutdown", type(sched).__name__, exc_info=True)


async def run_worker(
    settings: Settings | None = None,
    *,
    stop_event: asyncio.Event | None = None,
    retry_seconds: float = 5.0,
    once: bool = False,
) -> dict | None:
    """Run the leader-elected background worker until `stop_event` or SIGTERM/SIGINT (or one tick if `once=True`)."""
    cfg = settings or get_settings()
    dsn = require_postgres(cfg)
    require_cutover(cfg)
    cfg.ensure_dirs()

    stop = stop_event or asyncio.Event()
    if stop_event is None:
        _install_signal_handlers(asyncio.get_running_loop(), stop)

    # AUTOCOMMIT + NullPool avoids idle-in-transaction sessions and ensures connection close frees the lock.
    with _leader_engine(dsn).connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        acquired = False
        while not stop.is_set():
            if acquire_leader_lock(conn):
                acquired = True
                break
            if once:
                logger.info("Another arp worker holds leader lock %s; skipping --once tick", ADVISORY_LOCK_KEY)
                return {"lock_acquired": False, "schedulers": [], "reaped_refine": 0, "reaped_desk": 0}
            logger.info("Another arp worker holds leader lock %s; waiting %.1fs", ADVISORY_LOCK_KEY, retry_seconds)
            with suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=retry_seconds)

        if not acquired:
            return None

        logger.info("Acquired arp worker leader lock %s; starting schedulers", ADVISORY_LOCK_KEY)
        started: list = []
        plan_worker: asyncio.Task | None = None
        reaped_refine = 0
        reaped_desk = 0
        try:
            now = datetime.now(UTC)
            reaped_refine = int(reap_stale_turns(now=now) or 0)
            reaped_desk = int(reap_stale_desk_turns(now=now) or 0)

            for sched in _build_schedulers():
                sched.start()
                started.append(sched)
            if cfg.plan_worker_seconds > 0:
                from arp.transition_plan import plans as tp_plans

                starter = tp_plans.start_plan_worker or plans.start_plan_worker
                plan_worker = starter(cfg)
            if not once:
                await stop.wait()
        finally:
            if plan_worker is not None and hasattr(plan_worker, "cancel"):
                plan_worker.cancel()
                if asyncio.isfuture(plan_worker) or asyncio.iscoroutine(plan_worker):
                    with suppress(asyncio.CancelledError):
                        await plan_worker
            _shutdown_schedulers(started)
            with suppress(Exception):
                release_leader_lock(conn)
            logger.info("arp worker stopped cleanly")
        if once:
            sched_names = list(_SEVEN_SCHEDULERS) if len(started) == len(_SEVEN_SCHEDULERS) else [type(s).__name__ for s in started]
            return {
                "lock_acquired": True,
                "schedulers": sched_names,
                "reaped_refine": reaped_refine,
                "reaped_desk": reaped_desk,
            }
        return None
