from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from arp.config import Settings, get_settings
from arp.core.auth import Principal
from arp.db.session import require_dsn
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import enqueue_other
from arp.llm.factory import build_llm_client, build_verifier_llm_client
from arp.storage.run_store import RunStore

logger = logging.getLogger(__name__)
_tasks: set[asyncio.Task] = set()  # strong refs: a running task is never garbage-collected


def _log_failure(task: asyncio.Task) -> None:
    _tasks.discard(task)
    if not task.cancelled() and task.exception() is not None:
        logger.error("Background run failed", exc_info=task.exception())


def keep_task(coro: Awaitable[None]) -> None:
    """create_task that keeps the task until it is done and logs its failure."""
    task = asyncio.ensure_future(coro)
    _tasks.add(task)
    task.add_done_callback(_log_failure)


def mark_batch_run(run_store: RunStore, run_id: str) -> None:
    """Marks the run as a batch run, so a resume keeps it in batch mode."""
    JobManager(run_store)._update(run_id, lambda m: m.params.__setitem__("batch", True))


def schedule_job(
    kind: str,
    *,
    create_fn: Callable[[], str],
    params: Callable[[str], dict] | dict | None = None,
    settings: Settings | None = None,
    run_store: RunStore | None = None,
    started_by: Principal | None = None,
    needs_llm: bool = True,
) -> str:
    """The shared shape of every `POST /runs` endpoint that starts a background job of `kind`: with `needs_llm`,
    resolve both LLM clients FIRST, so a missing/invalid key fails before any run manifest exists (the worker builds
    its own clients), then create the run and enqueue its job, last: everything the handler reads is written by then.

    `params` is what the handler needs besides the stored run (a dict, or a function of the new run_id).
    `settings`, when given, is what the job runs with (a run started with its own models, or a batch run); else the
    app's settings. `run_store` is where the run is written (`create_fn` wrote it there), else a store on
    `settings.runs_dir`. `started_by` is recorded as the run's `params.started_by` (user id) and `started_by_name`
    (the caller must pass `run_store`)."""
    effective = settings or get_settings()
    if needs_llm:
        build_llm_client(effective)
        build_verifier_llm_client(effective)
    run_id = create_fn()
    run_store = run_store or RunStore(require_dsn(effective), effective.runs_dir)
    if settings is not None and settings.llm_batch:
        mark_batch_run(run_store, run_id)
    if started_by is not None:
        JobManager(run_store).set_started_by(run_id, started_by.user_id, started_by.name)
    enqueue_other(run_store, kind, run_id, effective, params(run_id) if callable(params) else params)
    return run_id
