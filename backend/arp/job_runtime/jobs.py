from __future__ import annotations

import asyncio
import json
import logging
import os
import socket
import threading
import time
import traceback
import uuid
import weakref
from collections.abc import Awaitable, Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from typing import TYPE_CHECKING

from sqlalchemy import Engine, Row, create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import NullPool

from arp.core.errors import NotConfigured
from arp.db.engine import _CONNECT_TIMEOUT_SECONDS, get_engine
from arp.db.runs import RunStore
from arp.db.session import retrying
from arp.job_runtime.job_manager import JobManager
from arp.platform.call_log import asked_by, note_job

if TYPE_CHECKING:
    from arp.config import Settings

logger = logging.getLogger(__name__)


class RunBusy(NotConfigured):
    """The run (or plan) already has an active job."""


@lru_cache
def _lease_engine(dsn: str) -> Engine:
    """No pool: a heartbeat must not wait for the app's pool."""
    connect_args = {} if "connect_timeout" in dsn else {"connect_timeout": _CONNECT_TIMEOUT_SECONDS}
    return create_engine(dsn, poolclass=NullPool, connect_args=connect_args)


def traceback_tail(exc: BaseException, limit: int = 8000) -> str:
    """The end of the formatted traceback, where the failing frame and message are."""
    return "".join(traceback.format_exception(exc))[-limit:]


# ---------------------------------------------------------------------------------------------------------------
# The job engine (spec postgres-job-engine): the API writes a row to `jobs`, `arp worker run` claims it with
# FOR UPDATE SKIP LOCKED, keeps its lease alive with a heartbeat and runs it. A job whose worker died is found by
# `recover`: retried, or given up with the failure the old reapers wrote.
# ---------------------------------------------------------------------------------------------------------------

JobHandler = Callable[[dict], Awaitable[None]]


@dataclass(frozen=True)
class JobKind:
    """How one kind of job runs. `handler` gets the row's params plus `_job_id`, `_run_id` and `_attempt` (1, 2, ...).
    `on_fail(params, error)` is called only when the handler had no chance to record the failure itself (timeout,
    give-up); a handler that raises records its own."""

    name: str
    handler: JobHandler
    max_attempts: int = 1
    timeout_s: float | None = None
    on_fail: Callable[[dict, str], None] | None = None
    sweep: Callable[[str], int] | None = None


_KINDS: dict[str, JobKind] = {}


def register_kind(kind: JobKind) -> None:
    if kind.name in _KINDS:
        raise ValueError(f"Job kind {kind.name!r} is already registered")
    _KINDS[kind.name] = kind


_COLLECTED: ContextVar[list[int] | None] = ContextVar("collected_jobs", default=None)


@contextmanager
def collect_jobs() -> Iterator[list[int]]:
    """The ids `enqueue` returns inside the block, also those of tasks it starts: for a CLI command that runs them."""
    ids: list[int] = []
    token = _COLLECTED.set(ids)
    try:
        yield ids
    finally:
        _COLLECTED.reset(token)


_in_process_tasks: set[asyncio.Task] = set()  # strong refs: a running task is never garbage-collected
_in_process_threads: set[threading.Thread] = set()  # jobs started off the event loop (`join_in_process_jobs` waits for them)


def enqueue(dsn: str, kind: str, params: dict, *, run_id: str | None = None, batch_id: str | None = None,
            batch_index: int | None = None) -> int:
    """Inserts a `queued` job and returns its id. With `run_id` and an active job for that run (or a `plan_run` for a
    plan that has one) it raises `RunBusy` and inserts nothing."""
    if kind not in _KINDS:
        raise ValueError(f"Unknown job kind {kind!r}")
    insert = text(
        "INSERT INTO jobs (kind, params, run_id, status, batch_id, batch_index, max_attempts, asked_by) "
        "VALUES (:kind, CAST(:params AS jsonb), :run_id, 'queued', :batch_id, :batch_index, :max_attempts, :asked_by) RETURNING id"
    )
    values = {"kind": kind, "params": json.dumps(params), "run_id": run_id, "batch_id": batch_id,
              "batch_index": batch_index, "max_attempts": _KINDS[kind].max_attempts, "asked_by": asked_by()}
    try:
        with get_engine(dsn).begin() as conn:
            job_id = conn.execute(insert, values).scalar_one()
    except IntegrityError as exc:
        if run_id is not None and "uq_jobs_active_run" in str(exc):
            raise RunBusy(f"Run {run_id} already has a worker") from None
        if "uq_jobs_active_plan" in str(exc):
            raise RunBusy(f"Plan {params.get('plan_id')} already has a worker") from None
        if "uq_jobs_queued_calculations" in str(exc):
            raise RunBusy(f"Project {params.get('project_id')} already waits to calculate") from None
        raise
    if (collected := _COLLECTED.get()) is not None:
        collected.append(job_id)
    _maybe_run_in_process(job_id)
    return job_id


def enqueue_run(run_store: RunStore, run_id: str, settings: Settings, *, mode: str = "start", use_current_settings: bool = False) -> int:
    """Enqueues the `run` job of an existing run (kind `run`, see arp.runtime.job_kinds). Call it last: everything the
    job reads is written first. A batch's sub-run (`BATCH_SLOT` set while it was created) is queued in batch order."""
    from arp.job_runtime.job_manager import BATCH_SLOT

    params = {"mode": mode, "settings": settings_patch(settings),
              **({"use_current_settings": True} if use_current_settings else {})}  # resume a run that stored no settings anyway
    slot = BATCH_SLOT.get()
    return enqueue(run_store.dsn, "run", params, run_id=run_id,
                   batch_id=slot.batch_id if slot else None, batch_index=slot.index if slot else None)


def enqueue_new_run(run_store: RunStore, run_id: str, settings: Settings, **kwargs) -> int:
    """`enqueue_run` for a run its caller has just created: if no job can be queued nothing would ever end the run,
    so it is finished `failed` first."""
    try:
        return enqueue_run(run_store, run_id, settings, **kwargs)
    except Exception as exc:
        from arp.job_runtime.job_manager import JobManager

        JobManager(run_store).finish_run(run_id, error=f"Could not start the run: {exc}")
        raise


def enqueue_other(run_store: RunStore, kind: str, run_id: str, settings: Settings, params: dict | None = None) -> int:
    """Enqueues a job of another kind for a run, with the settings the request ran under. If no job can be queued
    nothing would ever end a run its caller has just created, so it is finished `failed` first (not when the run
    already has a job: that one ends it)."""
    try:
        return enqueue(run_store.dsn, kind, {**(params or {}), "settings": settings_patch(settings)}, run_id=run_id)
    except RunBusy:
        raise
    except Exception as exc:
        JobManager(run_store).finish_run(run_id, error=f"Could not start the run: {exc}")
        raise


def _maybe_run_in_process(job_id: int) -> None:
    from arp.config import get_settings

    settings = get_settings()
    if not settings.jobs_in_process:
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        thread = threading.Thread(target=lambda: _run_in_thread(settings, job_id), name=f"in-process job {job_id}", daemon=True)
        _in_process_threads.add(thread)
        thread.start()
        return
    task = loop.create_task(run_now(settings, [job_id]))
    _in_process_tasks.add(task)
    task.add_done_callback(_in_process_tasks.discard)


def _run_in_thread(settings: Settings, job_id: int) -> None:
    try:
        asyncio.run(run_now(settings, [job_id]))
    finally:
        _in_process_threads.discard(threading.current_thread())


def join_in_process_jobs(timeout: float = 60.0) -> None:
    """Tests only: waits for the jobs `ARP_JOBS_IN_PROCESS` started in threads, so none outlives its test and
    queries the next test's tables."""
    for thread in list(_in_process_threads):
        thread.join(timeout)
        if thread.is_alive():
            raise RuntimeError(f"An in-process job thread was still running after {timeout:.0f} s: {thread.name}")


def cancel_queued(dsn: str, run_id: str) -> bool:
    """A `queued` job of the run becomes `cancelled`; False when it has none."""
    with get_engine(dsn).begin() as conn:
        done = conn.execute(
            text("UPDATE jobs SET status = 'cancelled', finished_at = now() WHERE run_id = :run_id AND status = 'queued'"),
            {"run_id": run_id},
        )
    return done.rowcount > 0


def job_alive(dsn: str, run_id: str | None) -> bool:
    """The run has a `queued` job, or a `running` one whose lease has not run out: someone is (about to be) working on it."""
    if not run_id:
        return False
    with get_engine(dsn).connect() as conn:
        return bool(conn.scalar(text(
            "SELECT EXISTS (SELECT 1 FROM jobs WHERE run_id = :run_id AND "
            "(status = 'queued' OR (status = 'running' AND lease_expires_at > now())))"), {"run_id": run_id}))


SWEEP_EVERY_HEARTBEATS = 12  # `work` sweeps orphans every `job_heartbeat_seconds * 12`: 3 minutes by default
ORPHAN_AFTER_MINUTES = 5  # a row `running` this long with no job behind it lost its job (see `sweep_orphans`)


def no_job_names(kind: str, key: str, row_id_sql: str) -> str:
    """An SQL condition for a sweep: no `queued` or `running` job of `kind` has `params->>key` equal to the row's id."""
    return (f"NOT EXISTS (SELECT 1 FROM jobs j WHERE j.kind = '{kind}' AND j.status IN ('queued', 'running') "
            f"AND j.params->>'{key}' = ({row_id_sql})::text)")


def has_active_job(dsn: str, kind: str, key: str, value: str) -> bool:
    """A `queued` or `running` job of `kind` has `params->>key` equal to `value` (for the sweeps of rows kept as documents)."""
    with get_engine(dsn).connect() as conn:
        return bool(conn.scalar(text(
            "SELECT EXISTS (SELECT 1 FROM jobs WHERE kind = :kind AND status IN ('queued', 'running') AND params->>:key = :value)"),
            {"kind": kind, "key": key, "value": value}))


def latest_job(dsn: str, kind: str, key: str, value: str) -> Row | None:
    """`status`, `error` and `created_at` of the newest job of `kind` whose `params->>key` is `value`."""
    with get_engine(dsn).connect() as conn:
        return conn.execute(text(
            "SELECT status, error, created_at FROM jobs WHERE kind = :kind AND params->>:key = :value ORDER BY id DESC LIMIT 1"),
            {"kind": kind, "key": key, "value": value}).first()


def runs_with_active_job(dsn: str, run_ids: list[str]) -> set[str]:
    """Those of `run_ids` with a `queued` or `running` job: a resumed run is only marked running once a worker takes it."""
    with get_engine(dsn).connect() as conn:
        rows = conn.execute(text("SELECT DISTINCT run_id FROM jobs WHERE run_id = ANY(:ids) AND status IN ('queued', 'running')"), {"ids": run_ids})
        return {row.run_id for row in rows}


def job_runs(dsn: str, job_ids: list[int]) -> dict[int, str | None]:
    """Job id -> its run id (None for a job without one)."""
    with get_engine(dsn).connect() as conn:
        rows = conn.execute(text("SELECT id, run_id FROM jobs WHERE id = ANY(:ids)"), {"ids": list(job_ids)})
        return {row.id: row.run_id for row in rows}


def settings_patch(settings: Settings) -> dict:
    """The fields of `settings` that differ from `get_settings()`, as JSON. Keys, secrets, passwords, tokens and DSNs
    are never written: the worker uses its own."""
    from arp.config import get_settings

    base, now = get_settings().model_dump(mode="json"), settings.model_dump(mode="json")
    return {k: v for k, v in now.items() if v != base.get(k) and not k.endswith(_NEVER_STORED)}


def restore_settings(patch: dict) -> Settings:
    """`get_settings()` with the patch on it, validated. `llm_batch` is the one field `Settings` refuses globally: a
    run sets it itself (`batch_settings`), so it is copied in after the validation."""
    from arp.config import Settings, get_settings

    patch = dict(patch)
    batch = patch.pop("llm_batch", False)
    restored = Settings.model_validate({**get_settings().model_dump(), **patch})
    return restored.model_copy(update={"llm_batch": True}) if batch else restored


_NEVER_STORED = ("_key", "_secret", "_password", "_token", "_dsn")

_CLAIM = text("""
    UPDATE jobs SET status = 'running', attempts = attempts + 1, lease_owner = :owner, started_at = now(),
        heartbeat_at = now(), lease_expires_at = now() + make_interval(secs => :lease)
    WHERE id = (
        SELECT j.id FROM jobs j
        WHERE j.status = 'queued' AND j.kind = ANY(CAST(:kinds AS text[]))
          AND (CAST(:only AS bigint) IS NULL OR j.id = CAST(:only AS bigint))
          AND (j.batch_id IS NULL OR NOT EXISTS (
                SELECT 1 FROM jobs b WHERE b.batch_id = j.batch_id AND (b.batch_index, b.id) < (j.batch_index, j.id)
                AND b.status IN ('queued', 'running')))
        ORDER BY j.created_at, j.id LIMIT 1 FOR UPDATE SKIP LOCKED)
    RETURNING id, kind, params, run_id, attempts, asked_by
""")
_FINISH = text("""
    UPDATE jobs SET status = :status, error = :error, finished_at = now(), lease_owner = NULL, lease_expires_at = NULL
    WHERE id = :id AND lease_owner = :owner AND status = 'running' RETURNING id
""")
_REQUEUE = text("""
    UPDATE jobs SET status = 'queued', lease_owner = NULL, lease_expires_at = NULL
    WHERE id IN (SELECT id FROM jobs WHERE status = 'running' AND lease_expires_at < now() AND attempts < max_attempts
                 FOR UPDATE SKIP LOCKED)
""")
_GIVE_UP = text("""
    UPDATE jobs SET status = 'failed', error = 'interrupted', finished_at = now(), lease_owner = NULL, lease_expires_at = NULL
    WHERE id IN (SELECT id FROM jobs WHERE status = 'running' AND lease_expires_at < now() AND attempts >= max_attempts
                 FOR UPDATE SKIP LOCKED)
    RETURNING id, kind, params, run_id
""")


def recover(dsn: str) -> list[dict]:
    """One pass over `running` jobs whose lease ran out: back to `queued` while attempts are left, else `failed` with
    `interrupted` and the kind's `on_fail`. Returns the jobs it gave up."""
    with get_engine(dsn).begin() as conn:
        conn.execute(_REQUEUE)
        given_up = [{"id": r.id, "kind": r.kind, "params": r.params, "run_id": r.run_id} for r in conn.execute(_GIVE_UP)]
    for job in given_up:
        _call_on_fail(dsn, job["kind"], {**job["params"], "_run_id": job["run_id"], "_job_id": job["id"]}, "interrupted")
    return given_up


def sweep_orphans(dsn: str) -> int:
    """Every kind's `sweep` and the sweep of runs, once: ends the rows that say `running` with no job behind them (what
    was running when the engine was deployed, a job whose `on_fail` failed, or whose enqueue failed after the row was
    committed). `work` calls it at start and every `job_heartbeat_seconds * 12`. Returns how many rows it ended."""
    ended = 0
    for sweep in [kind.sweep for kind in _KINDS.values() if kind.sweep is not None] + [sweep_runs]:
        try:
            ended += sweep(dsn)
        except Exception:  # noqa: BLE001 - the others are swept all the same
            logger.exception("sweep %s failed", getattr(sweep, "__qualname__", sweep))
    return ended


_DEAD_RUNS = text("""
    SELECT r.run_id FROM runs r
    WHERE r.status IN ('pending', 'running') AND r.updated_at < now() - make_interval(mins => :age)
      AND r.run_type <> 'authority_taxonomy'  -- its stages wait for the user between jobs and its state document tells where it stands
      AND EXISTS (SELECT 1 FROM jobs j WHERE j.run_id = r.run_id)
      AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.run_id = r.run_id AND j.status IN ('queued', 'running'))
""")


def sweep_runs(dsn: str) -> int:
    """A run that is `pending` or `running`, untouched for `ORPHAN_AFTER_MINUTES`, that a job has named and that has no
    `queued` or `running` job any more: `failed` (`interrupted`) with a `run_failed` event. A queued batch sub-run has a
    queued job, and a run no job ever named (a CLI run in the foreground) is left alone. Returns how many it ended."""
    from arp.config import get_settings

    with get_engine(dsn).connect() as conn:
        run_ids = [r[0] for r in conn.execute(_DEAD_RUNS, {"age": ORPHAN_AFTER_MINUTES})]
    if not run_ids:
        return 0
    run_store = RunStore(dsn, get_settings().runs_dir)
    for run_id in run_ids:
        JobManager(run_store).finish_run(run_id, error="interrupted")
        run_store.append_event(run_id, {"type": "run_failed", "at": datetime.now(UTC).isoformat(), "traceback": "interrupted"})
    return len(run_ids)


_HELD_JOB: ContextVar[tuple[int, str, str] | None] = ContextVar("held_job", default=None)  # (job id, lease owner, dsn)


def still_mine() -> bool:
    """For a write made on behalf of a job (in its task or in a thread it started): False once the job no longer holds
    its lease, because its worker was taken over and another attempt may be running it. The write is then dropped and
    a warning names the job. True when no job runs this code (the CLI in the foreground). It checks, then the caller
    writes: a takeover in between is not caught, only the unique result key keeps that to one row."""
    held = _HELD_JOB.get()
    if held is None:
        return True
    job_id, owner, dsn = held
    mine = retrying(_holds_lease, dsn, job_id, owner)  # a short database outage backs off like the write after it
    if not mine:
        logger.warning("job %s no longer holds its lease: a write it made is dropped", job_id)
    return mine


def _holds_lease(dsn: str, job_id: int, owner: str) -> bool:
    with get_engine(dsn).connect() as conn:
        return bool(conn.scalar(text("SELECT EXISTS (SELECT 1 FROM jobs WHERE id = :id AND lease_owner = :owner AND status = 'running')"),
                                {"id": job_id, "owner": owner}))


@contextmanager
def holding_job(job_id: int, owner: str, dsn: str) -> Iterator[None]:
    """Marks the code inside as running for job `job_id` under lease `owner` (what `still_mine` checks)."""
    token = _HELD_JOB.set((job_id, owner, dsn))
    try:
        yield
    finally:
        _HELD_JOB.reset(token)


def _call_on_fail(dsn: str, kind_name: str, params: dict, error: str) -> None:
    kind = _KINDS.get(kind_name)
    if kind is None or kind.on_fail is None:
        return
    try:
        kind.on_fail(params, error)
    except Exception as exc:  # noqa: BLE001 - the job is already failed; its cleanup must not stop the worker
        logger.exception("on_fail of job kind %s failed", kind_name)
        try:  # visible on the row; the sweep ends what the cleanup left running
            with get_engine(dsn).begin() as conn:
                conn.execute(text("UPDATE jobs SET error = COALESCE(error, '') || :note WHERE id = :id"),
                             {"id": params.get("_job_id"), "note": f"; on_fail failed: {type(exc).__name__}: {exc}"})
        except Exception:  # noqa: BLE001 - the log line above is all that is left
            logger.exception("could not record the failed on_fail of job %s", params.get("_job_id"))


# One heartbeat thread per process (not an asyncio task: a blocked event loop must not lose the leases) renews every
# lease this process holds. A job whose lease it cannot renew has been taken over: its task is cancelled.
@dataclass
class _Beat:
    dsn: str
    owner: str
    lease_s: float
    heartbeat_s: float
    loop: asyncio.AbstractEventLoop
    task: asyncio.Task
    renewed: float = field(default_factory=time.monotonic)  # when the last renewal was sent (monotonic): the lease is at least this young


_beats: dict[int, _Beat] = {}
_beats_lock = threading.Lock()
_beat_thread: threading.Thread | None = None
_beat_wake = threading.Event()  # set when a job with a shorter heartbeat than the thread is sleeping for arrives
_beat_sleep = 1.0
_RENEW = text("""
    UPDATE jobs SET lease_expires_at = now() + make_interval(secs => :lease), heartbeat_at = now()
    WHERE lease_owner = :owner AND status = 'running' AND id = ANY(:ids) RETURNING id
""")


def _hold(job_id: int, held: _Beat) -> None:
    global _beat_thread
    with _beats_lock:
        _beats[job_id] = held
        if _beat_thread is None or not _beat_thread.is_alive():
            _beat_thread = threading.Thread(target=_beat_loop, name="job-heartbeat", daemon=True)
            _beat_thread.start()
        elif held.heartbeat_s < _beat_sleep:
            _beat_wake.set()


def _release(job_id: int) -> _Beat | None:
    with _beats_lock:
        return _beats.pop(job_id, None)


def _beat_loop() -> None:
    global _beat_sleep
    while True:
        with _beats_lock:
            _beat_sleep = min((h.heartbeat_s for h in _beats.values()), default=1.0)
            _beat_wake.clear()
        _beat_wake.wait(_beat_sleep)
        _beat_once()


def _beat_once() -> None:
    with _beats_lock:
        groups: dict[tuple[str, str, float], list[tuple[int, _Beat]]] = {}
        for job_id, held in _beats.items():
            groups.setdefault((held.dsn, held.owner, held.lease_s), []).append((job_id, held))
    for (dsn, owner, lease), items in groups.items():
        sent = time.monotonic()
        try:
            with _lease_engine(dsn).begin() as conn:  # not the app's pool: a full pool must not delay a renewal
                alive = {r[0] for r in conn.execute(_RENEW, {"lease": lease, "owner": owner, "ids": [i for i, _ in items]})}
        except Exception:  # noqa: BLE001 - the next beat tries again
            logger.exception("job heartbeat failed")
            _fence(items)
            continue
        for job_id, held in items:
            if job_id in alive:
                held.renewed = sent
            if job_id not in alive and not held.task.done():
                logger.warning("job %s lost its lease; cancelling it", job_id)
                with suppress(RuntimeError):  # the loop is closed
                    held.loop.call_soon_threadsafe(_cancel_if_held, job_id, held)


def _fence(items: list[tuple[int, _Beat]]) -> None:
    """Renewals keep failing: a job whose lease is about to run out is cancelled here, before another worker's recovery
    can requeue it and run it a second time. One beat of margin, because the next beat comes too late."""
    now = time.monotonic()
    for job_id, held in items:
        if now - held.renewed >= held.lease_s - held.heartbeat_s and not held.task.done():
            logger.warning("job %s could not renew its lease; cancelling it", job_id)
            with suppress(RuntimeError):  # the loop is closed
                held.loop.call_soon_threadsafe(_cancel_if_held, job_id, held)


def _cancel_if_held(job_id: int, held: _Beat) -> None:
    """On the loop: a job that finished since the beat read it (its entry is released first) is left alone."""
    if _beats.get(job_id) is held:
        held.task.cancel()


class _CountingExecutor(ThreadPoolExecutor):
    """The loop's default executor, which counts the calls still running: a cancelled task's `to_thread` call goes on."""

    def __init__(self) -> None:
        super().__init__(thread_name_prefix="asyncio")
        self.busy = 0
        self._busy_lock = threading.Lock()

    def submit(self, fn, /, *args, **kwargs):
        with self._busy_lock:
            self.busy += 1
        future = super().submit(fn, *args, **kwargs)
        future.add_done_callback(self._done)
        return future

    def _done(self, _future) -> None:
        with self._busy_lock:
            self.busy -= 1


_executors: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, _CountingExecutor] = weakref.WeakKeyDictionary()


def _threads_of(loop: asyncio.AbstractEventLoop) -> _CountingExecutor:
    if (executor := _executors.get(loop)) is None:
        executor = _executors[loop] = _CountingExecutor()
        loop.set_default_executor(executor)
    return executor


def _stop_wait(settings: Settings) -> float:
    """How long a stopping worker waits for the threads of its cancelled jobs: well inside the lease."""
    return settings.job_lease_seconds / 2


class _Runner:
    """The claims, leases and finishes of one `work()` loop or `run_now` call (one lease owner)."""

    def __init__(self, settings: Settings) -> None:
        from arp.db.session import require_dsn

        self.settings = settings
        self.dsn = require_dsn(settings)
        self.owner = f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"
        self.tasks: dict[int, asyncio.Task] = {}

    def claim(self, only: int | None = None) -> dict | None:
        with get_engine(self.dsn).begin() as conn:
            row = conn.execute(_CLAIM, {"owner": self.owner, "lease": self.settings.job_lease_seconds, "only": only,
                                        "kinds": list(_KINDS)}).first()
        return None if row is None else {"id": row.id, "kind": row.kind, "params": row.params, "run_id": row.run_id,
                                          "attempts": row.attempts, "asked_by": row.asked_by}

    def finish(self, job_id: int, status: str, error: str | None) -> bool:
        with get_engine(self.dsn).begin() as conn:
            return conn.execute(_FINISH, {"id": job_id, "owner": self.owner, "status": status, "error": error}).first() is not None

    def start(self, job: dict) -> asyncio.Task:
        _threads_of(asyncio.get_running_loop())  # before the handler's first `to_thread`
        task = asyncio.get_running_loop().create_task(self._run(job), name=f"job-{job['id']}")
        self.tasks[job["id"]] = task
        held = _Beat(self.dsn, self.owner, self.settings.job_lease_seconds, self.settings.job_heartbeat_seconds,
                     asyncio.get_running_loop(), task)
        _hold(job["id"], held)
        task.add_done_callback(lambda _t, i=job["id"]: self.tasks.pop(i, None))
        return task

    async def _run(self, job: dict) -> None:
        job_id = job["id"]
        kind = _KINDS[job["kind"]]  # the claim takes only registered kinds
        params = {**job["params"], "_job_id": job_id, "_run_id": job["run_id"], "_attempt": job["attempts"]}
        status, error, give_up = "done", None, False
        _HELD_JOB.set((job_id, self.owner, self.dsn))  # this task's own context: its threads inherit it
        note_job(job_id, job["asked_by"])
        try:
            try:
                async with asyncio.timeout(kind.timeout_s) as timeout:
                    await kind.handler(params)
            except TimeoutError:
                if not timeout.expired():
                    raise
                status, error, give_up = "failed", f"timed out after {kind.timeout_s:g} s", True
            except Exception as exc:  # noqa: BLE001 - the failure is the job's outcome
                logger.exception("Job %s (%s) failed", job_id, job["kind"])
                status, error = "failed", f"{type(exc).__name__}: {exc}"
        except asyncio.CancelledError:
            raise  # a lost lease or a stopping worker: the row is not ours to finish
        finally:
            _release(job_id)  # before the finish: a finished job must not read as a lost lease
        if await self._finish(job_id, status, error) and give_up:
            await asyncio.to_thread(_call_on_fail, self.dsn, job["kind"], params, error)

    async def _finish(self, job_id: int, status: str, error: str | None) -> bool:
        return await asyncio.to_thread(self.finish, job_id, status, error)

    async def stop(self) -> None:
        """Cancels what runs, waits (bounded) for the threads of those jobs, then expires their leases at once (status
        stays `running`): the next recovery pass, in any worker, handles them. A thread still busy after the wait leaves
        the leases to run out, so no other worker takes a job over while this process still writes for it."""
        tasks = list(self.tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.wait(tasks, timeout=5)
            threads, deadline = _threads_of(asyncio.get_running_loop()), time.monotonic() + _stop_wait(self.settings)
            while threads.busy and time.monotonic() < deadline:  # a pipeline's `to_thread` write is still going on
                await asyncio.sleep(0.05)
            if threads.busy:
                logger.warning("%s still runs %d threads of its cancelled jobs; their leases run out by themselves", self.owner, threads.busy)
                return
        try:
            with get_engine(self.dsn).begin() as conn:
                conn.execute(text("UPDATE jobs SET lease_expires_at = now() WHERE lease_owner = :owner AND status = 'running'"),
                             {"owner": self.owner})
        except Exception:  # noqa: BLE001 - the leases run out by themselves; a database that is down must not stop the shutdown
            logger.exception("could not expire the leases of %s", self.owner)


async def work(settings: Settings, stop: asyncio.Event) -> None:
    """The worker loop: claims while fewer than `job_slots` jobs run, polls when idle, runs each claimed job under
    its kind's timeout and every `job_heartbeat_seconds` recovers the jobs of dead workers."""
    runner = _Runner(settings)
    poll = min(1.0, settings.job_heartbeat_seconds)
    last_recovery = float("-inf")
    sweep_every = settings.job_heartbeat_seconds * SWEEP_EVERY_HEARTBEATS
    stopped = asyncio.ensure_future(stop.wait())
    try:
        await asyncio.to_thread(sweep_orphans, runner.dsn)
        last_sweep = time.monotonic()
        while not stop.is_set():
            if time.monotonic() - last_sweep >= sweep_every:
                last_sweep = time.monotonic()
                try:
                    await asyncio.to_thread(sweep_orphans, runner.dsn)
                except Exception:  # noqa: BLE001 - the next pass tries again
                    logger.exception("orphan sweep failed")
            if time.monotonic() - last_recovery >= settings.job_heartbeat_seconds:
                last_recovery = time.monotonic()
                try:
                    await asyncio.to_thread(recover, runner.dsn)
                except Exception:  # noqa: BLE001 - the next pass tries again
                    logger.exception("job recovery failed")
            while len(runner.tasks) < settings.job_slots and not stop.is_set():
                try:
                    job = await asyncio.to_thread(runner.claim)
                except Exception:  # noqa: BLE001 - e.g. the database is down for a moment
                    logger.exception("job claim failed")
                    break
                if job is None:
                    break
                runner.start(job)
            await asyncio.wait([stopped, *runner.tasks.values()], timeout=poll, return_when=asyncio.FIRST_COMPLETED)
    finally:
        stopped.cancel()
        await runner.stop()


def _unfinished(dsn: str, job_ids: list[int]) -> list[int]:
    with get_engine(dsn).connect() as conn:
        return [r[0] for r in conn.execute(text("SELECT id FROM jobs WHERE id = ANY(:ids) AND status IN ('queued', 'running') ORDER BY id"),
                                           {"ids": job_ids})]


async def run_until_done(settings: Settings, job_ids: list[int]) -> None:
    """`run_now`, then waits for the jobs a worker took first (recovering them if that worker dies): a CLI command
    reports a run complete only when its jobs have ended."""
    from arp.db.session import require_dsn

    dsn = require_dsn(settings)
    while True:
        await run_now(settings, job_ids)
        if not (job_ids := await asyncio.to_thread(_unfinished, dsn, job_ids)):
            return
        await asyncio.sleep(1)
        await asyncio.to_thread(recover, dsn)


async def run_as_job(run_store: RunStore, run_id: str, settings: Settings) -> None:
    """Runs the stored execution of a run the caller has just created (a plan step, a scheduler, a CLI command) as a
    `run` job: enqueued, then run here (or by a worker that claims it first) until it has ended. A run that already has
    an active job (a plan resumed after a crash) is waited for the same way, a dead worker's job being requeued and run
    here; if the run is still unfinished when that job has ended, it gets a job of its own. Raises if the job failed."""
    from arp.db.session import require_dsn

    dsn = require_dsn(settings)
    while True:
        try:
            job_id = enqueue_run(run_store, run_id, settings)
        except RunBusy:
            await run_until_done(settings, await asyncio.to_thread(_active_job_ids, dsn, run_id))
            manifest = run_store.load_manifest(run_id)
            if manifest is not None and manifest.status.value not in {"pending", "running"}:
                return
            continue
        await run_until_done(settings, [job_id])
        with get_engine(dsn).connect() as conn:
            status, error = conn.execute(text("SELECT status, error FROM jobs WHERE id = :id"), {"id": job_id}).one()
        if status == "failed":
            raise RuntimeError(error)
        return


def _active_job_ids(dsn: str, run_id: str) -> list[int]:
    with get_engine(dsn).connect() as conn:
        return [r[0] for r in conn.execute(text("SELECT id FROM jobs WHERE run_id = :run_id AND status IN ('queued', 'running') ORDER BY id"),
                                           {"run_id": run_id})]


async def run_now(settings: Settings, job_ids: list[int]) -> None:
    """Claims exactly these jobs in this process (same claim, lease and finish as `work()`) and returns when all have
    ended: a CLI command or a test runs its jobs without a worker. A job another worker holds is left to it."""
    runner = _Runner(settings)
    try:
        started = []
        for job_id in job_ids:
            if (job := await asyncio.to_thread(runner.claim, job_id)) is not None:
                started.append(runner.start(job))
        await asyncio.gather(*started, return_exceptions=True)
    finally:
        await runner.stop()
