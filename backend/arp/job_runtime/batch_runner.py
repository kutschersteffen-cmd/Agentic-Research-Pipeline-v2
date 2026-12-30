from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TypeVar

from arp.db.observations import applies_facts
from arp.db.runs import RunStore
from arp.db.session import retrying
from arp.db.to_observations import to_observations
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import still_mine, traceback_tail
from arp.job_runtime.review_queue import queue_for_review
from arp.job_runtime.step_tally import on_company, settle_cost, tally_run
from arp.platform.llm.base import BatchRequestFailed
from arp.schemas.common import CompanyRef

logger = logging.getLogger(__name__)

ItemT = TypeVar("ItemT")
ResultT = TypeVar("ResultT")

_KEY_FIELD = "_key"
STOP_POLL_S = 2.0  # how soon a stop reaches a company that is being read


class ReviewRequired(Exception):
    """A worker stopping an item on purpose so a person looks at it: the
    item is not a result, and `report` (what went wrong, and what was known
    up to then) goes to the errors file and, in a company batch, to the
    run's review queue."""

    def __init__(self, message: str, report: dict) -> None:
        super().__init__(message)
        self.report = report


@dataclass(frozen=True)
class BatchSinks:
    """Where a batch reads its already-done keys from and writes result and
    error rows to. `run_sinks` points them at a run's own rows; a batch
    with a side file (emerging themes' extracted tags) builds its own."""

    done: Callable[[], set[str]]
    append_result: Callable[[dict], None]
    append_error: Callable[[dict], None]


def run_sinks(run_store: RunStore, run_id: str) -> BatchSinks:
    def append_result(row: dict) -> None:
        if still_mine():
            retrying(run_store.append_result, run_id, row)

    def append_error(row: dict) -> None:
        if still_mine():
            retrying(run_store.append_error, run_id, row)

    return BatchSinks(done=lambda: run_store.done_keys(run_id, include_errors=True), append_result=append_result,
                      append_error=append_error)


def _keep_cost(job_manager: JobManager, run_id: str, usage, cost: float) -> None:
    """What a job that lost its lease still records: tokens and cost of calls that were paid for."""
    if usage is not None or cost:
        retrying(job_manager.record_progress, run_id, usage=usage, cost_delta_usd=cost)


async def until_stopped(work: Awaitable[ResultT], run_store: RunStore, run_id: str) -> ResultT:
    """`work`'s result, unless a person stops the run first: then `work` is cancelled, so it sends no further model
    call, and the item ends like a batch request a stop took back (no result, no error row). A run that reached its
    cost limit stops softly instead: the items it is reading still finish."""

    def stopped() -> bool:
        try:
            manifest = run_store.load_manifest(run_id)
        except Exception:  # noqa: BLE001 - a database that is away for a moment must not end the company
            logger.warning("could not ask whether run %s was stopped", run_id, exc_info=True)
            return False
        return manifest is not None and manifest.cancel_requested and "stop_reason" not in manifest.params

    task = asyncio.ensure_future(work)
    try:
        while not (await asyncio.wait({task}, timeout=STOP_POLL_S))[0]:
            if await asyncio.to_thread(stopped):
                raise BatchRequestFailed("canceled", "the run was stopped")
        return task.result()
    finally:
        if not task.done():
            task.cancel()
            await asyncio.wait({task})


async def run_batch(
    items: list[ItemT],
    *,
    item_key: Callable[[ItemT], str],
    worker: Callable[[ItemT], Awaitable[ResultT]],
    sinks: BatchSinks,
    concurrency: int,
    result_to_json: Callable[[ResultT], dict],
    on_success: Callable[[ItemT, ResultT], None] | None = None,
    on_error: Callable[[ItemT, Exception], None] | None = None,
    resume: bool = True,
    cancel_check: Callable[[], bool] | None = None,
    write_result: Callable[[ItemT, ResultT, dict], Awaitable[None]] | None = None,
) -> None:
    """Runs `worker` over `items` with bounded concurrency.

    Precision-at-scale controls implemented here:
    - **Checkpointing**: every successful result is appended to
      `sinks.append_result` immediately, so progress is never lost.
    - **Resumability**: item keys already present in the results are
      skipped on the next invocation, so a 4000-company run interrupted at
      item 3,000 picks back up without redoing the first 3,000.
    - **Failure isolation**: one item's exception is logged to
      `sinks.append_error` and does not cancel or affect any other item.
    - **Bounded concurrency**: an `asyncio.Semaphore` caps in-flight work
      to respect API rate limits and be a polite web citizen.
    - **Cooperative cancellation**: `cancel_check`, if supplied, is polled
      before each item that hasn't started yet; once it returns True, no
      further items are launched. Items already in flight still finish and
      checkpoint normally, unless their worker is wrapped in `until_stopped`.

    `write_result`, if supplied, writes each success's row instead of
    `sinks.append_result` (run_company_batch: one transaction per company).
    """
    already_done = sinks.done() if resume else set()

    sem = asyncio.Semaphore(concurrency)
    write_lock = asyncio.Lock()

    async def _run_one(item: ItemT) -> None:
        key = item_key(item)
        if key in already_done:
            return
        async with sem:
            # Checked once the slot is ours: every item reaches here at gather time, so an earlier check sees no cancel.
            if cancel_check and cancel_check():
                return
            try:
                result = await worker(item)
            except Exception as exc:  # noqa: BLE001 - isolate failures per item
                if isinstance(exc, BatchRequestFailed) and exc.result_type == "canceled" and cancel_check and cancel_check():
                    if on_error:  # stopped by the cancel, not failed: no error row, so no Retry button
                        await asyncio.to_thread(on_error, item, exc)
                    return
                logger.exception("Batch item %s failed", key)
                row = {"key": key, "error": str(exc) or type(exc).__name__}  # httpx timeouts have an empty message
                if getattr(exc, "document_problem", False):  # a file the user can replace (Argus step 4)
                    row["document_problem"] = True
                if isinstance(exc, ReviewRequired):
                    row.update(review=True, report=exc.report)
                else:
                    row["traceback"] = traceback_tail(exc)
                # Writes run in threads: a retried write (sleeps, connect timeouts) must not stall the loop.
                async with write_lock:
                    await asyncio.to_thread(sinks.append_error, row)
                if on_error:
                    await asyncio.to_thread(on_error, item, exc)
                return
        record = result_to_json(result)
        record[_KEY_FIELD] = key
        if write_result is not None:
            await write_result(item, result, record)
        else:
            async with write_lock:
                await asyncio.to_thread(sinks.append_result, record)
        if on_success:
            await asyncio.to_thread(on_success, item, result)

    await asyncio.gather(*(_run_one(item) for item in items))


async def run_company_batch(
    run_id: str,
    companies: list[CompanyRef],
    *,
    run_store: RunStore,
    worker: Callable[[CompanyRef], Awaitable[ResultT]],
    result_to_json: Callable[[ResultT], dict],
    review_items: Callable[[CompanyRef, ResultT], list[tuple[str, dict]]] | None = None,
    cost_usd: Callable[[ResultT], float] | None = None,
    concurrency: int,
    before_finish: Callable[[], None] | None = None,
) -> None:
    """The per-company run every pipeline shares: `run_batch` over the
    universe, keyed by company_id, checkpointed into the run's results and
    errors files, cancellable via the manifest's cancel_requested flag.
    Each success queues `review_items(company, result)` for human sign-off
    and records completed/review/token/cost progress (tokens from
    `result.usage`, when the result has one); each failure records
    failed_delta, except a ReviewRequired stop, whose report is queued for
    review instead. When the batch is done, runs `before_finish` (the run's output files), then finishes the run.
    """
    job_manager = JobManager(run_store)
    # The run's stored companies when it has them: resolved (entity_id set), identity conflicts
    # left out (save_companies recorded them as run errors), the same set on a fresh run and a resume.
    # Only the ones passed in, though: a resume of some companies (Argus Retry) must not run the rest.
    if run_store.has_companies(run_id):
        wanted = {c.company_id for c in companies}
        companies = [c for c in run_store.load_companies(run_id) or [] if c.company_id in wanted]

    manifest = run_store.load_manifest(run_id)
    run_type = manifest.run_type if manifest else ""
    # A trial run, or one whose `outputs` leave out `database`, writes its results and observations but applies no facts.
    trial = bool(manifest) and not applies_facts(manifest.params)

    unrecorded: dict[str, float] = {}  # companies that finished but whose cost the run has not counted yet: the cost limit counts it too

    def _commit(company: CompanyRef, result: ResultT, row: dict) -> None:
        """The result row, its observations and facts, and its review items, in one transaction
        (spec §3.1), retried with backoff while the database is unreachable (spec §5); then the
        progress. Runs in a worker thread, which finishes both even if the batch task is cancelled
        meanwhile, so a stored result always has its progress counted. A job that lost its lease writes nothing:
        another attempt runs the company."""
        cost = cost_usd(result) if cost_usd else 0.0
        if not still_mine():  # nothing is stored, but the calls were made: their cost stays in the run's total
            _keep_cost(job_manager, run_id, getattr(result, "usage", None), cost)
            unrecorded.pop(company.company_id, None)
            return
        items = review_items(company, result) if review_items else []
        errors: list[dict] = []
        observations = (
            to_observations(run_type, company.entity_id, run_id, row, trial=trial, errors=errors,
                            fiscal_year_end=company.fiscal_year_end)
            if company.entity_id is not None else []
        )
        retrying(
            run_store.record_company_result,
            run_id, row, observations=observations, review_items=items, company=company, errors=errors,
        )
        settle_cost(run_id, company.company_id)  # the result's own cost, recorded next, includes these calls
        retrying(
            job_manager.record_progress,
            run_id,
            recount=True,  # from the rows: this company's result and its review items (and conflict items, data rule 1)
            usage=getattr(result, "usage", None),
            cost_delta_usd=cost,
        )
        unrecorded.pop(company.company_id, None)

    async def _write_result(company: CompanyRef, result: ResultT, row: dict) -> None:
        await asyncio.to_thread(_commit, company, result, row)

    def _on_error(company: CompanyRef, exc: Exception) -> None:
        # The calls a company finished before it stopped were made: their cost stays in the run's total.
        spent = settle_cost(run_id, company.company_id)
        if not still_mine():
            _keep_cost(job_manager, run_id, None, spent)
            return
        if isinstance(exc, BatchRequestFailed) and exc.result_type == "canceled" and _cancel_check():
            if spent:
                retrying(job_manager.record_progress, run_id, cost_delta_usd=spent)
            return  # stopped by the cancel, not failed: the run must end cancelled, not partial
        if isinstance(exc, ReviewRequired):
            retrying(queue_for_review, run_store, run_id, company.company_id, exc.report, company=company)
        retrying(job_manager.record_progress, run_id, recount=True, cost_delta_usd=spent)

    async def _worker(company: CompanyRef) -> ResultT:
        with on_company(company.company_id):
            result = await until_stopped(worker(company), run_store, run_id)
        unrecorded[company.company_id] = cost_usd(result) if cost_usd else 0.0  # before the next company may start
        return result

    def _cancel_check() -> bool:
        current = run_store.load_manifest(run_id)
        if current is None:
            return False
        limit = current.params.get("cost_limit_usd")  # an Argus settings profile's limit; spent so far counts finished companies
        if limit and not current.cancel_requested and current.estimated_cost_usd + sum(unrecorded.values()) >= limit:
            current = job_manager.stop_for_cost(run_id)
        return current.cancel_requested

    with tally_run(run_store, run_id):
        await run_batch(
            companies,
            item_key=lambda c: c.company_id,
            worker=_worker,
            sinks=run_sinks(run_store, run_id),
            concurrency=concurrency,
            result_to_json=result_to_json,
            on_error=_on_error,
            cancel_check=_cancel_check,
            write_result=_write_result,
        )
    if before_finish:  # the files exist before the run reads as finished
        await asyncio.to_thread(before_finish)
    retrying(job_manager.finish_run, run_id)
