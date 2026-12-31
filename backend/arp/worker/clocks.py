"""What the leading worker does at fixed intervals. A new recurring task is one function and one line in `CLOCKS`; a long
one queues a job. Tasks whose interval a person sets in the app are `IntervalScheduler`s (arp/runtime/schedulers.py)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import NamedTuple

from arp.argus.scheduled_runs import run_due
from arp.argus.scheduled_start import start_scheduled_run
from arp.config import Settings
from arp.db.runs import RunStore
from arp.db.session import require_dsn, require_postgres
from arp.db.trace_store import delete_expired_calls
from arp.domains.data_hub.public import start_due_releases, start_nightly_data_check
from arp.domains.rd_lab import public as rd_lab
from arp.domains.stewardiq.tracker.control import run_check, set_up
from arp.domains.stewardiq.tracker.store import TrackerStore
from arp.ingestion.edgar import EdgarDocumentSource
from arp.research_desk.uploads import expire_uploads
from arp.storage.factories import get_run_store
from arp.worker.project_runs import project_pass
from arp.worker.trace_attempts import interrupt_dead_attempts
from arp.worker.vds_autoload import load_new_vds_files

logger = logging.getLogger(__name__)

MINUTE, HOUR, DAY = 60, 3600, 24 * 3600


class Clock(NamedTuple):
    name: str
    seconds: float
    turn: Callable[[Settings], Awaitable[None]]


async def model_call_retention(settings: Settings) -> None:
    """Deletes the model calls (and their chunk rows) older than `trace_retention_days` (spec argus-run-backend, slice 1)."""
    if deleted := await asyncio.to_thread(delete_expired_calls, settings.trace_retention_days):
        logger.info("trace retention deleted %d model calls", deleted)


async def desk_upload_retention(settings: Settings) -> None:
    """Deletes the Research Desk uploads nobody saved to a company (spec desk-uploads-ledger, slice 1)."""
    if expired := await asyncio.to_thread(expire_uploads, settings, apply=True):
        logger.info("desk upload retention deleted %d uploads", len(expired))


async def attempt_check(settings: Settings) -> None:
    if interrupted := await asyncio.to_thread(interrupt_dead_attempts, RunStore(require_dsn(settings), settings.runs_dir)):
        logger.info("marked %d attempts of stopped runs as interrupted", interrupted)


async def scheduled_runs(settings: Settings) -> None:
    """Starts the Argus runs whose schedule is due (spec argus-run-backend, slice 5)."""
    run_store = get_run_store()
    await asyncio.to_thread(run_due, run_store, lambda req, row: start_scheduled_run(req, row, settings, run_store))


async def project_runs(settings: Settings) -> None:
    await asyncio.to_thread(project_pass, settings, get_run_store())


async def vds_autoload(settings: Settings) -> None:
    await asyncio.to_thread(load_new_vds_files, settings)


async def tracker_control(settings: Settings) -> None:
    """Checks the engagement meetings in Outlook against the entries in Aladdin and sends the reminders that are due (spec
    outlook-tracker-control). Without both connections it does nothing."""
    if set_up(settings):
        await asyncio.to_thread(run_check, settings, TrackerStore(require_dsn(settings)))


async def data_states(settings: Settings) -> None:
    """Starts the data states whose release was set for today (spec data-hub, decision 23)."""
    await asyncio.to_thread(start_due_releases, require_postgres(settings), datetime.now(UTC).date())


async def data_checks(settings: Settings) -> None:
    """Starts a check of the ontology rules when none was started since the last 01:00 UTC (spec data-checks)."""
    await asyncio.to_thread(start_nightly_data_check, require_postgres(settings), datetime.now(UTC))


async def research_watch(settings: Settings) -> None:
    """Looks for new SEC reports of the companies whose research is watched (spec thesis-watch). It calls no model: a
    person starts the reading."""
    await rd_lab.look_for_research_reports(require_dsn(settings), EdgarDocumentSource(settings.edgar_user_agent, settings.cache_dir))


CLOCKS = (
    Clock("model call retention", DAY, model_call_retention),
    Clock("desk upload retention", DAY, desk_upload_retention),
    Clock("attempt check", MINUTE, attempt_check),
    Clock("scheduled runs", MINUTE, scheduled_runs),
    Clock("project runs", HOUR, project_runs),
    Clock("VDS autoload", DAY, vds_autoload),
    Clock("tracker control", HOUR, tracker_control),
    Clock("data states", 5 * MINUTE, data_states),
    Clock("data checks", 15 * MINUTE, data_checks),
    Clock("research watch", DAY, research_watch),
)


async def run_clock(clock: Clock, settings: Settings) -> None:
    """Takes a turn at once and then every `clock.seconds`, until it is cancelled."""
    while True:
        try:
            await clock.turn(settings)
        except Exception:  # noqa: BLE001 - a failed turn (database away) must not end the worker
            logger.exception("%s failed", clock.name)
        await asyncio.sleep(clock.seconds)
