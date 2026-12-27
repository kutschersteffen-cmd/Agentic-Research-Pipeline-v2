"""Batch sub-runs (spec state-model-tests B1..B7, on the job engine of spec postgres-job-engine): a batch of extraction
runs that start one after another, with cancel. The real JobManager, job engine (enqueue, claim, finish) and cancel_batch
run on Postgres, and so does `recover`, which queues a job again whose worker was lost; the worker's start step (`start_if_pending`) is what the `run` handler does first, and the pipeline is
left out."""

from __future__ import annotations

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, precondition, rule, run_state_machine_as_test
from sqlalchemy import text

from arp.config import get_settings
from arp.db.engine import get_engine
from arp.db.runs import RunStore
from arp.job_runtime import batches
from arp.job_runtime.job_manager import BATCH_SLOT, BatchSlot, JobManager
from arp.job_runtime.jobs import _Runner, enqueue_run, recover
from arp.schemas.common import JobStatus, new_id

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/job_runtime/job_manager.py", "arp/job_runtime/jobs.py", "arp/job_runtime/batches.py")
SYNC = "6c38c77"

DONE = {JobStatus.COMPLETED, JobStatus.PARTIALLY_COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED}


class BatchMachine(RuleBasedStateMachine):
    def __init__(self, dsn, runs_dir) -> None:
        super().__init__()
        self.dsn = dsn
        with get_engine(dsn).begin() as conn:  # the jobs of earlier examples: a worker claims the oldest job of any batch
            conn.execute(text("DELETE FROM jobs"))
        self.store = RunStore(dsn, runs_dir)
        self.jobs = JobManager(self.store)
        self.runner = _Runner(get_settings())
        self.batch_id = new_id("batch")
        self.run_ids: list[str] = []
        self.cancelled_while_pending: set[str] = set()
        self.runs: list = []  # the sub-runs' manifests as of the last step
        self.last_status: dict[str, JobStatus] = {}
        self.lost: set[str] = set()  # sub-runs whose worker was lost once (a second loss could give the job up: another model)

    @initialize(company_counts=st.lists(st.integers(1, 3), min_size=1, max_size=4))
    def create_and_queue(self, company_counts):
        """The sub-runs are stored `pending` and queued in batch order, as POST /api/extraction/batches does."""
        for index, count in enumerate(company_counts):
            token = BATCH_SLOT.set(BatchSlot(self.batch_id, index, len(company_counts)))
            try:
                run_id = self.jobs.create_run("extraction", {}, count).run_id
                enqueue_run(self.store, run_id, get_settings())
            finally:
                BATCH_SLOT.reset(token)
            self.run_ids.append(run_id)
        self.after_step()

    @precondition(lambda self: self.queued_jobs())
    @rule()
    def worker_claims_next(self):
        """A worker claims the next job and starts its sub-run, as the `run` handler does first; a cancelled one ends
        without work."""
        job = self.runner.claim()
        if job is None:
            return
        self.start_claimed(job)

    def start_claimed(self, job) -> None:
        if self.jobs.start_if_pending(job["run_id"]):
            pass
        elif job["run_id"] in self.lost and self.store.load_manifest(job["run_id"]).status == JobStatus.RUNNING:
            pass  # the retried job takes the run over where the lost worker left it: the job stays running until the run ends
        else:
            self.runner.finish(job["id"], "done", None)
        self.after_step()

    @precondition(lambda self: self.queued_jobs() and self.pending())
    @rule()
    def cancel_requested_just_before_the_worker_claims(self):
        """B5, aimed: the sub-run of the next job gets its cancel request after it was queued and before its worker starts it.
        The worker ends it cancelled; left pending, no job would ever end it. A random cancel meets this order only by chance."""
        job = self.runner.claim()
        if job is None:
            return
        run_id = job["run_id"]
        if self.store.load_manifest(run_id).status == JobStatus.PENDING:
            self.note_cancel({run_id})
            self.jobs.request_cancel(run_id)
        self.start_claimed(job)
        after = self.store.load_manifest(run_id).status
        assert after != JobStatus.PENDING or "B5" in KNOWN_BROKEN, f"B5: sub-run {run_id} is still pending after its worker claimed it with a cancel request"

    @precondition(lambda self: any(m.run_id not in self.lost for m in self.running()))
    @rule()
    def worker_is_lost(self):
        """The worker of a running sub-run dies: its lease runs out and `recover` queues the job again (once per sub-run)."""
        run = next(m for m in self.running() if m.run_id not in self.lost)
        self.lost.add(run.run_id)
        with get_engine(self.dsn).begin() as conn:
            conn.execute(text("UPDATE jobs SET lease_expires_at = now() - interval '1 minute' WHERE id = :id"), {"id": self.job_of(run.run_id)})
        recover(self.dsn)
        self.after_step()

    def queued_jobs(self) -> int:
        with get_engine(self.dsn).connect() as conn:
            return conn.scalar(text("SELECT count(*) FROM jobs WHERE batch_id = :b AND status = 'queued'"), {"b": self.batch_id})

    # Directed: the worker is lost and the batch is cancelled before another worker claims the job again, so the long
    # path (a started run whose job waits to be retried) is reached inside twenty steps.
    @precondition(lambda self: any(m.run_id not in self.lost for m in self.running()))
    @rule()
    def worker_is_lost_then_batch_cancelled(self):
        self.worker_is_lost()
        self.cancel_batch()

    # Directed: the running sub-run is asked to stop and ends before it processed everything (B6).
    @precondition(lambda self: self.running())
    @rule()
    def cancel_running_then_finish_early(self):
        run = self.running()[0]
        self.note_cancel({run.run_id})
        self.jobs.request_cancel(run.run_id)
        self.after_step()
        self.finish_running_sub_run(0, 0, None)

    def has_job(self, run_id) -> bool:
        with get_engine(self.dsn).connect() as conn:
            return bool(conn.scalar(text("SELECT count(*) FROM jobs WHERE run_id = :r AND status IN ('queued', 'running')"), {"r": run_id}))

    def job_of(self, run_id) -> int:
        with get_engine(self.dsn).connect() as conn:
            return conn.scalar(text("SELECT id FROM jobs WHERE run_id = :run_id AND status = 'running'"), {"run_id": run_id})

    def active_jobs(self) -> int:
        with get_engine(self.dsn).connect() as conn:
            return conn.scalar(text("SELECT count(*) FROM jobs WHERE batch_id = :b AND status IN ('queued', 'running')"),
                               {"b": self.batch_id})

    def running(self):
        return [m for m in self.runs if m.status == JobStatus.RUNNING]

    def pending(self):
        return [m for m in self.runs if m.status == JobStatus.PENDING]

    def after_step(self) -> None:
        """Reads every sub-run once, for the invariants too. B4 compares with the last step, so it is checked here."""
        self.runs = [self.store.load_manifest(run_id) for run_id in self.run_ids]  # not `batch_runs`: it lists earlier examples too
        for m in self.runs:
            before = self.last_status.get(m.run_id)
            assert before not in DONE or m.status == before or "B4" in KNOWN_BROKEN, f"B4: sub-run {m.run_id} went from {before} to {m.status}"
            self.last_status[m.run_id] = m.status

    @precondition(lambda self: self.running())
    @rule(completed=st.integers(0, 3), failed=st.integers(0, 3), error=st.sampled_from([None, "boom"]))
    def finish_running_sub_run(self, completed, failed, error):
        run = self.running()[0]
        completed = min(completed, run.company_count)
        failed = min(failed, run.company_count - completed)
        self.jobs.record_progress(run.run_id, completed_delta=completed, failed_delta=failed)
        finished = self.jobs.finish_run(run.run_id, error=error)
        cut_short = not error and finished.cancel_requested and completed + failed < run.company_count
        assert not cut_short or finished.status == JobStatus.CANCELLED or "B6" in KNOWN_BROKEN, (
            f"B6: sub-run {run.run_id} was cancelled before all items were done but ended {finished.status}"
        )
        self.runner.finish(self.job_of(run.run_id), "done", None)  # the worker ends the job; the next one may be claimed
        self.after_step()

    @precondition(lambda self: any(m.cancel_requested for m in self.running()))
    @rule(done=st.integers(0, 2))
    def finish_cancelled_sub_run(self, done):
        """A stopped run that has done less than all its items ends `cancelled`, not completed or partial (B6). The
        rule above reaches this only by chance; this one starts from a run that was asked to stop."""
        run = next(m for m in self.running() if m.cancel_requested)
        done = min(done, run.company_count - 1)
        self.jobs.record_progress(run.run_id, completed_delta=done)
        finished = self.jobs.finish_run(run.run_id)
        assert finished.status == JobStatus.CANCELLED or "B6" in KNOWN_BROKEN, (
            f"B6: sub-run {run.run_id} was stopped with {done} of {run.company_count} items done but ended {finished.status}"
        )
        self.runner.finish(self.job_of(run.run_id), "done", None)
        self.after_step()

    def note_cancel(self, run_ids) -> None:
        """Called before a cancel: B2 follows the sub-runs that were still pending when it reached them."""
        self.cancelled_while_pending |= {m.run_id for m in self.pending() if m.run_id in run_ids}

    @rule(which=st.integers(0, 3))
    def request_cancel(self, which):
        run_id = self.run_ids[which % len(self.run_ids)]
        self.note_cancel({run_id})
        self.jobs.request_cancel(run_id)
        self.after_step()

    # The next two are offered only while they can change something, so a sequence does not end in cancels.
    @precondition(lambda self: self.pending())
    @rule(which=st.integers(0, 3))
    def cancel_if_pending(self, which):
        run_id = self.run_ids[which % len(self.run_ids)]
        before = next(m.status for m in self.runs if m.run_id == run_id)
        self.note_cancel({run_id})
        self.jobs.cancel_if_pending(run_id)
        self.after_step()
        after = next(m.status for m in self.runs if m.run_id == run_id)
        # a sub-run that never started is cancelled; one that started, or ended, is left as it is
        assert before != JobStatus.PENDING or after == JobStatus.CANCELLED or "B2" in KNOWN_BROKEN, (
            f"B2: sub-run {run_id} is {after} after cancel_if_pending, not cancelled"
        )
        assert before == JobStatus.PENDING or after == before or "B4" in KNOWN_BROKEN, (
            f"B4: sub-run {run_id} went from {before} to {after} on cancel_if_pending"
        )

    @precondition(lambda self: any(m.status != JobStatus.PENDING for m in self.runs))
    @rule(which=st.integers(0, 3))
    def cancel_if_pending_on_a_started_run(self, which):
        """B4 from the other side: the rule above picks any sub-run, so it reaches a started one only by chance."""
        started = [m for m in self.runs if m.status != JobStatus.PENDING]
        run = started[which % len(started)]
        self.jobs.cancel_if_pending(run.run_id)
        self.after_step()
        after = next(m.status for m in self.runs if m.run_id == run.run_id)
        assert after == run.status or "B4" in KNOWN_BROKEN, f"B4: sub-run {run.run_id} went from {run.status} to {after} on cancel_if_pending"

    @precondition(lambda self: self.pending() or self.running())
    @rule()
    def cancel_batch(self):
        self.note_cancel(set(self.run_ids))
        pending_before = {m.run_id for m in self.pending()}
        batches.cancel_batch(self.store, self.batch_id)
        self.after_step()
        left = sorted(m.run_id for m in self.pending() if m.run_id in pending_before)
        assert not left or "B2" in KNOWN_BROKEN, f"B2: sub-runs {left} are still pending after cancel_batch"

    @invariant()
    def rules_hold(self):
        """One invariant, because Hypothesis reports the first one that fails and runs them by name: B2 goes before B1,
        since a cancelled run that starts next to the running one breaks both and the cancel is the better message."""
        started = [m.run_id for m in self.running() if m.run_id in self.cancelled_while_pending]
        assert not started or "B2" in KNOWN_BROKEN, f"B2: sub-runs {started} started after a cancel"
        assert len(self.running()) <= 1 or "B1" in KNOWN_BROKEN, f"B1: {len(self.running())} sub-runs are running at once"
        for m in self.running():
            behind = [o.run_id for o in self.pending() if o.params["batch_index"] < m.params["batch_index"]]
            assert not behind or "B3" in KNOWN_BROKEN, f"B3: sub-run {m.run_id} runs while {behind} is still pending"
        stranded = [m.run_id for m in self.running() if not self.has_job(m.run_id)]
        assert not stranded or "B7" in KNOWN_BROKEN, f"B7: sub-runs {stranded} are running and no job will ever end them"
        assert not self.pending() or self.active_jobs() or "B5" in KNOWN_BROKEN, (
            f"B5: {[m.run_id for m in self.pending()]} is still pending but no job of the batch is queued or running"
        )


def test_batch_runs(pg, tmp_path):
    profile = settings(settings.get_profile("state-models"), max_examples=150)  # a cancel that reaches a sub-run before its turn
    run_state_machine_as_test(lambda: BatchMachine(pg, tmp_path / "runs"), settings=profile)
