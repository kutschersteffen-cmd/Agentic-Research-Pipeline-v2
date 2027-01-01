from __future__ import annotations

import logging
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass

from arp.db.runs import RunStore
from arp.platform.hooks import get_exposure_sync, request_calculations
from arp.platform.llm.base import LLMUsage
from arp.schemas.common import CompanyRef, JobStatus, RunManifest, new_id

logger = logging.getLogger(__name__)

# Set by a plan step's `start` around its run type's create call: the run's manifest stores it in
# `params["launch_key"]`, in the same write that creates the run, so a resumed step finds the run again.
LAUNCH_KEY: ContextVar[str | None] = ContextVar("launch_key", default=None)


@dataclass(frozen=True)
class BatchSlot:
    batch_id: str
    index: int
    size: int


# Set by `POST /api/extraction/batches` around each sub-run's create call: the run is stored `pending` with the
# slot in its params, and its job waits in the queue for the sub-runs before it (see `enqueue_run`).
BATCH_SLOT: ContextVar[BatchSlot | None] = ContextVar("batch_slot", default=None)


COST_STOP = "Cost limit reached"  # the `stop_reason` of a run that spent its limit


class JobManager:
    """Owns run lifecycle: creation, progress updates, completion.

    Thin wrapper over RunStore so pipelines don't hand-roll manifest
    bookkeeping; all state changes go through here and are immediately
    flushed to disk, so the API/CLI/UI can always read live progress.
    """

    def __init__(self, store: RunStore) -> None:
        self.store = store

    def create_run(
        self,
        run_type: str,
        params: dict,
        company_count: int,
        model: str | None = None,
        verifier_model: str | None = None,
        companies: list[CompanyRef] | None = None,
        models: dict[str, str] | None = None,
    ) -> RunManifest:
        if (key := LAUNCH_KEY.get()) is not None:
            params = {**params, "launch_key": key}
        if models:
            params = {**params, "models": models}
        if (slot := BATCH_SLOT.get()) is not None:
            params = {**params, "batch_id": slot.batch_id, "batch_index": slot.index, "batch_size": slot.size}
        manifest = RunManifest(
            run_id=new_id(run_type),
            run_type=run_type,
            status=JobStatus.PENDING if slot else JobStatus.RUNNING,
            params=params,
            company_count=company_count,
            model=model,
            verifier_model=verifier_model,
        )
        self.store.save_manifest(manifest)
        if companies is not None:
            # What a resume re-runs over: see RunStore.load_companies.
            self.store.save_companies(manifest.run_id, companies)
        return manifest

    def _update(self, run_id: str, fn: Callable[[RunManifest], None]) -> RunManifest:
        # Locked because a batch's own progress writes (from the event-loop
        # thread) and a sync API route like /cancel (dispatched to a real
        # worker thread by FastAPI) both read-modify-write the same
        # manifest.json -- without this, whichever write lands second wins
        # outright and silently discards the other side's update.
        with self.store.lock(run_id):
            manifest = self.store.load_manifest(run_id)
            if manifest is None:
                raise ValueError(f"Unknown run_id: {run_id}")
            fn(manifest)
            self.store.save_manifest(manifest)
            return manifest

    def record_progress(
        self,
        run_id: str,
        *,
        completed_delta: int = 0,
        failed_delta: int = 0,
        review_delta: int = 0,
        usage: LLMUsage | None = None,
        cost_delta_usd: float = 0.0,
        recount: bool = False,
    ) -> RunManifest:
        """`usage` adds an LLM call's tokens; a disk-cache hit (usage.cached) spent none. `recount` sets the three
        counters from the run's rows (`RunStore.progress_counts`) instead of adding the deltas: a row that is stored
        is counted once, however often a job wrote it, and a crash after the row heals at the next call. Tokens and
        cost always add: a model call that was made was paid."""
        live = usage if usage is not None and not usage.cached else LLMUsage()

        def fn(manifest: RunManifest) -> None:
            if recount:
                manifest.completed_count, manifest.failed_count, manifest.review_count = self.store.progress_counts(run_id)
            else:
                manifest.completed_count += completed_delta
                manifest.failed_count += failed_delta
                manifest.review_count += review_delta
            manifest.input_tokens += live.input_tokens
            manifest.output_tokens += live.output_tokens
            manifest.cache_read_tokens += live.cache_read_tokens
            manifest.cache_creation_tokens += live.cache_creation_tokens
            manifest.estimated_cost_usd += cost_delta_usd
            if usage is not None and (usage.cached or usage.partly_cached):
                manifest.params = {**manifest.params, "reused_answers": True}  # cost and time are lower than a fresh run's
            if live.batch:
                manifest.batch_saved_usd += cost_delta_usd  # at 50% the saving equals the spend

        return self._update(run_id, fn)

    def finish_run(self, run_id: str, error: str | None = None) -> RunManifest:
        def fn(manifest: RunManifest) -> None:
            if manifest.status == JobStatus.CANCELLED:  # `mark_cancelled` ended it while this call was in flight
                return
            manifest.batch_wait = None  # nothing is waited on any more, even after a hard kill
            if error:
                manifest.status = JobStatus.FAILED
                manifest.error = error
            elif manifest.cancel_requested and manifest.completed_count + manifest.failed_count < manifest.company_count:
                # Cancelled before every item was processed -- distinct from a
                # legitimate partial failure, so the UI/CLI can tell "the user
                # stopped this" apart from "some items errored out".
                manifest.status = JobStatus.CANCELLED
            elif manifest.failed_count > 0:
                manifest.status = JobStatus.PARTIALLY_COMPLETED
            else:
                manifest.status = JobStatus.COMPLETED

        manifest = self._update(run_id, fn)
        if manifest.run_type == "theme" and manifest.status in (JobStatus.COMPLETED, JobStatus.PARTIALLY_COMPLETED):
            self._sync_exposures(run_id)
        if manifest.run_type == "extraction" and manifest.status in (JobStatus.COMPLETED, JobStatus.PARTIALLY_COMPLETED):
            request_calculations(self.store, run_id)
        return manifest

    def _sync_exposures(self, run_id: str) -> None:
        """Stores the finished run's company exposures per theme graph node; a failure only goes to the run's live log."""
        if (sync := get_exposure_sync()) is None:
            return
        try:
            sync(self.store, run_id)
        except Exception as exc:  # noqa: BLE001 - the run is finished whatever the sync does
            logger.warning("run %s: exposures not synced: %s", run_id, exc)

    def set_started_by(self, run_id: str, user_id: str, name: str) -> RunManifest:
        """The id is what Only mine matches on; the name is what the start page shows."""
        return self._update(run_id, lambda m: m.params.update(started_by=user_id, started_by_name=name))

    def continue_run(self, run_id: str, cost_limit_usd: float | None) -> RunManifest:
        """A stopped run goes on with this limit (none: no limit). The reason of its stop is gone, so a person can stop it again at once."""

        def fn(manifest: RunManifest) -> None:
            manifest.params["cost_limit_usd"] = cost_limit_usd
            manifest.params.pop("stop_reason", None)

        return self._update(run_id, fn)

    def mark_batch(self, run_id: str) -> RunManifest:
        """Marks the run as a batch run, so a resume keeps it in batch mode."""
        return self._update(run_id, lambda m: m.params.__setitem__("batch", True))

    def add_skipped_slot(self, run_id: str) -> RunManifest:
        """A scheduled slot that did not start because this run was still going."""
        return self._update(run_id, lambda m: m.params.update(skipped_slots=m.params.get("skipped_slots", 0) + 1))

    def mark_running(self, run_id: str) -> RunManifest:
        """A (re)start: running again, with the last attempt's error, cancel request and stop reason cleared."""

        def fn(manifest: RunManifest) -> None:
            manifest.status = JobStatus.RUNNING
            manifest.error = None
            manifest.cancel_requested = False
            manifest.params.pop("stop_reason", None)
            manifest.batch_wait = None  # a hard-killed attempt's wait; a reattach records it afresh

        return self._update(run_id, fn)

    def cancel_if_pending(self, run_id: str) -> None:
        """A batch's sub-run that never started: `cancelled`, so its job skips it. A started run is left as it is."""

        def fn(manifest: RunManifest) -> None:
            if manifest.status == JobStatus.PENDING:
                manifest.status = JobStatus.CANCELLED

        self._update(run_id, fn)

    def start_if_pending(self, run_id: str) -> bool:
        """One locked step for a batch's next sub-run: `running` if it is still pending and nobody asked to cancel it,
        `cancelled` if someone did. False when it was not started."""
        started = False

        def fn(manifest: RunManifest) -> None:
            nonlocal started
            if manifest.status != JobStatus.PENDING:
                return
            if manifest.cancel_requested:
                manifest.status = JobStatus.CANCELLED
            else:
                manifest.status, started = JobStatus.RUNNING, True

        self._update(run_id, fn)
        return started

    def stop_for_cost(self, run_id: str) -> RunManifest:
        """The run spent its profile's cost limit: no new item starts; the ones running finish."""

        def fn(manifest: RunManifest) -> None:
            manifest.cancel_requested = True
            manifest.params["stop_reason"] = COST_STOP

        return self._update(run_id, fn)

    def mark_cancelled(self, run_id: str) -> RunManifest:
        """Someone stopped a run whose result is dropped: it ends now, without waiting for the call in flight."""

        def fn(manifest: RunManifest) -> None:
            manifest.cancel_requested = True
            manifest.status = JobStatus.CANCELLED

        return self._update(run_id, fn)

    def request_cancel(self, run_id: str) -> RunManifest:
        return self._update(run_id, lambda m: setattr(m, "cancel_requested", True))
