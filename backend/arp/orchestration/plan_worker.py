"""The plan worker: finds plans that need a worker and queues a `plan_run` job for each (specs agent-panel-code-mode D1,
job-engine-completion).

`POST /api/plans/{id}/run` claims a plan and queues its job; `scan()` queues the jobs a restart or a passed review gate
left to do. `arp worker run` runs `scan()` every `ARP_PLAN_WORKER_SECONDS` (`start_plan_worker` below) in the leader, and
`arp plan worker` runs the same loop on its own. Any `arp worker run` claims the jobs (`plan_run`, arp/runtime/job_kinds.py).
"""
from __future__ import annotations

import asyncio
import logging

from sqlalchemy import text

from arp.config import Settings, get_settings
from arp.db.engine import get_engine
from arp.db.session import require_dsn
from arp.job_runtime.jobs import RunBusy, enqueue, has_active_job
from arp.orchestration import plan_spec
from arp.orchestration.plan_executor import ReviewedFn
from arp.orchestration.plan_store import PlanStore

logger = logging.getLogger(__name__)
_running: set[asyncio.Task] = set()  # strong refs: the plan worker's task is never garbage-collected


def enqueue_plan(store: PlanStore, plan_id: str) -> int:
    """Queues the plan's `plan_run` job. Raises RunBusy when the plan already has an active one."""
    return enqueue(store.dsn, "plan_run", {"plan_id": plan_id})


def active_plan_jobs(store: PlanStore, plan_id: str) -> list[int]:
    """The ids of the plan's `queued` or `running` `plan_run` job (at most one)."""
    with get_engine(store.dsn).connect() as conn:
        return [r[0] for r in conn.execute(text(
            "SELECT id FROM jobs WHERE kind = 'plan_run' AND status IN ('queued', 'running') AND params->>'plan_id' = :id"),
            {"id": plan_id})]


def scan(store: PlanStore, reviewed: ReviewedFn) -> list[str]:
    """One pass: queue a job for every `running` plan nobody works on, and for every `awaiting_review` plan whose waiting
    call `reviewed()` now accepts. The job runs the plan up to its next review gate or end. Returns the ids it queued.
    A plan in the retired script format is set `failed` instead, without waiting for a review."""
    queued = []
    for plan_id, status in store.active():
        if not plan_spec.is_plan(store.get(plan_id)["script"]):  # a retired script: nothing to run or review
            store.set_status(plan_id, "failed", error=plan_spec.RETIRED)
            continue
        if status == "awaiting_review":
            waiting = [c for c in store.calls(plan_id) if c["status"] == "awaiting_review"]
            if waiting and not reviewed(waiting[0]):
                continue
        if has_active_job(store.dsn, "plan_run", "plan_id", plan_id):
            continue
        try:
            enqueue_plan(store, plan_id)
        except RunBusy:
            continue  # another scan or the API queued it first
        queued.append(plan_id)
    return queued


def plan_store() -> PlanStore:
    return PlanStore(require_dsn(get_settings()))


def build_runtime(settings: Settings):
    """The real step functions and review check; tests replace this."""
    from arp.db.runs import RunStore
    from arp.orchestration.plan_steps import build_reviewed, build_steps

    run_store = RunStore(require_dsn(settings), settings.runs_dir)
    return build_steps(settings, run_store), build_reviewed(run_store)


def start_plan_worker(settings: Settings) -> asyncio.Task:
    """Started by `arp worker run` when `plan_worker_seconds` is above 0; the caller cancels it on shutdown."""
    task = asyncio.create_task(plan_worker(settings))
    _running.add(task)
    task.add_done_callback(_done)
    return task


async def plan_worker(settings: Settings) -> None:
    """The worker process's plan worker: a scan every `plan_worker_seconds`. It only queues jobs, so a long plan never
    holds up a new one."""
    store = plan_store()
    _, reviewed = build_runtime(settings)
    while True:
        try:
            await asyncio.to_thread(scan, store, reviewed)
        except Exception:  # noqa: BLE001 - a failed scan (database away) must not end the worker
            logger.exception("plan worker scan failed")
        await asyncio.sleep(settings.plan_worker_seconds)


def _done(task: asyncio.Task) -> None:
    _running.discard(task)
    if not task.cancelled() and task.exception() is not None:
        logger.error("plan worker failed", exc_info=task.exception())
