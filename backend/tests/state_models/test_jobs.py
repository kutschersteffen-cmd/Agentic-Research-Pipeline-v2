"""The job engine (spec postgres-job-engine J1..J8): jobs enqueued, claimed by two workers, renewed, left behind by a
dead worker, recovered, finished, cancelled and swept. The real engine (arp/job_runtime/jobs.py) runs on Postgres; time is
simulated by moving a job's lease into the past, and no handler runs."""

from __future__ import annotations

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, precondition, rule, run_state_machine_as_test
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from arp.config import get_settings
from arp.db.engine import get_engine
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import _RENEW, JobKind, RunBusy, _Runner, cancel_queued, enqueue, recover, register_kind, sweep_orphans
from arp.storage.run_store import RunStore

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/job_runtime/jobs.py",)
SYNC = "81b39c84"

TERMINAL = {"done", "failed", "cancelled"}


async def _nothing(params: dict) -> None:
    return None


ONE, THREE = "state_model_one", "state_model_three"
register_kind(JobKind(ONE, _nothing, max_attempts=1))
register_kind(JobKind(THREE, _nothing, max_attempts=3))


class JobsMachine(RuleBasedStateMachine):
    def __init__(self, dsn, runs_dir) -> None:
        super().__init__()
        self.dsn = dsn
        with get_engine(dsn).begin() as conn:  # the jobs of earlier examples
            conn.execute(text("DELETE FROM jobs"))
        store = RunStore(dsn, runs_dir)
        self.run_ids = [JobManager(store).create_run("extraction", {}, 1).run_id for _ in range(2)]
        self.workers = [_Runner(get_settings()), _Runner(get_settings())]
        self.jobs: dict[int, dict] = {}  # id -> what the model expects of the row
        self.batch_next = 0

    def active(self, run_id) -> bool:
        return any(j["run_id"] == run_id and j["status"] in ("queued", "running") for j in self.jobs.values())

    def row(self, job_id) -> dict:
        with get_engine(self.dsn).connect() as conn:
            return dict(conn.execute(text("SELECT status, lease_owner, attempts, error FROM jobs WHERE id = :id"),
                                     {"id": job_id}).one()._mapping)

    @initialize()
    def start(self):
        self.after_step()

    @rule(kind=st.sampled_from([ONE, THREE]), run=st.sampled_from([None, 0, 1]))
    def enqueue_job(self, kind, run):
        self.enqueue_one(kind, None if run is None else self.run_ids[run], {})

    @rule(kind=st.sampled_from([ONE, THREE]))
    def enqueue_batch_job(self, kind):
        self.enqueue_one(kind, None, {"batch_id": "b1", "batch_index": self.batch_next})

    def enqueue_one(self, kind, run_id, batch) -> None:
        try:
            job_id = enqueue(self.dsn, kind, {}, run_id=run_id, **batch)
        except RunBusy:
            assert run_id is not None and self.active(run_id), f"J2: enqueue refused a run that has no active job ({run_id})"
            return
        except IntegrityError as exc:
            raise AssertionError(f"J2: a second job for a run raised {type(exc).__name__}, not RunBusy") from None
        assert run_id is None or not self.active(run_id) or "J2" in KNOWN_BROKEN, f"J2: run {run_id} has two active jobs"
        self.batch_next += bool(batch)
        self.jobs[job_id] = {"status": "queued", "owner": None, "attempts": 0, "max": 1 if kind == ONE else 3, "run_id": run_id,
                             "batch": batch.get("batch_index"), "expired": False}
        self.after_step()

    @rule(w=st.integers(0, 1))
    def claim(self, w):
        job = self.workers[w].claim()
        if job is None:
            return
        model = self.jobs[job["id"]]
        status = model["status"]
        assert status != "running" or "J1" in KNOWN_BROKEN, f"J1: job {job['id']} was claimed while another worker held it"
        assert status != "cancelled" or "J6" in KNOWN_BROKEN, f"J6: cancelled job {job['id']} was claimed"
        assert status == "queued" or "J3" in KNOWN_BROKEN, f"J3: {status} job {job['id']} was claimed again"
        behind = [i for i, j in self.jobs.items() if model["batch"] is not None and j["batch"] is not None
                  and j["batch"] < model["batch"] and j["status"] in ("queued", "running")]
        assert not behind or "J5" in KNOWN_BROKEN, f"J5: batch job {job['id']} runs while {behind} is queued or running"
        model.update(status="running", owner=w, attempts=model["attempts"] + 1, expired=False)
        self.after_step()

    @rule(w=st.integers(0, 1))
    def heartbeat(self, w):
        ids = [i for i, j in self.jobs.items() if j["status"] == "running" and j["owner"] == w]
        with get_engine(self.dsn).begin() as conn:
            conn.execute(_RENEW, {"lease": 60, "owner": self.workers[w].owner, "ids": ids})
        for i in ids:
            self.jobs[i]["expired"] = False

    @precondition(lambda self: any(j["status"] == "running" for j in self.jobs.values()))
    @rule(which=st.integers(0, 10))
    def lease_runs_out(self, which):
        running = [i for i, j in self.jobs.items() if j["status"] == "running"]
        job_id = running[which % len(running)]
        with get_engine(self.dsn).begin() as conn:
            conn.execute(text("UPDATE jobs SET lease_expires_at = now() - interval '1 minute' WHERE id = :id"), {"id": job_id})
        self.jobs[job_id]["expired"] = True

    @precondition(lambda self: any(j["expired"] for j in self.jobs.values()))
    @rule()
    def recovery_pass(self):
        recover(self.dsn)
        for j in self.jobs.values():
            if j["status"] == "running" and j["expired"]:
                j.update(status="queued" if j["attempts"] < j["max"] else "failed", owner=None, expired=False)
        with get_engine(self.dsn).connect() as conn:
            stuck = conn.scalar(text("SELECT count(*) FROM jobs WHERE status = 'running' AND lease_expires_at < now()"))
        assert stuck == 0 or "J4" in KNOWN_BROKEN, "J4: a running job with an expired lease is left after a recovery pass"
        for i, j in self.jobs.items():
            row = self.row(i)
            assert row["status"] == j["status"] or "J4" in KNOWN_BROKEN, (
                f"J4: job {i} (attempts {j['attempts']} of {j['max']}) is {row['status']} after recovery, not {j['status']}")
            assert j["status"] != "failed" or row["error"] == "interrupted" or j["max"] == 0 or "J4" in KNOWN_BROKEN, (
                f"J4: job {i} was given up with error {row['error']!r}, not 'interrupted'")
        self.after_step()

    @precondition(lambda self: self.jobs)
    @rule(w=st.integers(0, 1), which=st.integers(0, 20), status=st.sampled_from(["done", "failed"]))
    def finish(self, w, which, status):
        ids = sorted(self.jobs)
        job_id = ids[which % len(ids)]
        model = self.jobs[job_id]
        owner = model["status"] == "running" and model["owner"] == w
        finished = self.workers[w].finish(job_id, status, "boom" if status == "failed" else None)
        assert finished == owner or "J7" in KNOWN_BROKEN, (
            f"J7: job {job_id} ({model['status']}, held by worker {model['owner']}) finish by worker {w} returned {finished}")
        if finished:
            model.update(status=status, owner=None)
        self.after_step()

    @rule(run=st.integers(0, 1))
    def cancel(self, run):
        run_id = self.run_ids[run]
        queued = [j for j in self.jobs.values() if j["run_id"] == run_id and j["status"] == "queued"]
        cancelled = cancel_queued(self.dsn, run_id)
        assert cancelled == bool(queued), f"J3: cancel of run {run_id} returned {cancelled} with {len(queued)} queued job(s)"
        for j in queued:
            j["status"] = "cancelled"
        self.after_step()

    @rule(run=st.integers(0, 1))
    def orphan_sweep(self, run):
        """A run that says `running`, untouched for longer than the orphan age: ended by the sweep when a job once named it
        and none is queued or running; left alone while one is, and when no job ever named it (J8)."""
        run_id = self.run_ids[run]
        with get_engine(self.dsn).begin() as conn:
            conn.execute(text("UPDATE runs SET status = 'running', updated_at = now() - interval '10 minutes' WHERE run_id = :r"),
                         {"r": run_id})
        named = any(j["run_id"] == run_id for j in self.jobs.values())
        sweep_orphans(self.dsn)
        with get_engine(self.dsn).connect() as conn:
            status = conn.scalar(text("SELECT status::text FROM runs WHERE run_id = :r"), {"r": run_id})
        if named and not self.active(run_id):
            assert status != "running" or "J8" in KNOWN_BROKEN, (
                f"J8: a run with a job row and no active job, older than the orphan age, is left running after a sweep ({run_id})")
        else:
            assert status == "running" or "J8" in KNOWN_BROKEN, f"J8: a sweep ended run {run_id}, which is still held ({status})"
        self.after_step()

    def after_step(self) -> None:
        for i, j in self.jobs.items():
            row = self.row(i)
            assert j["status"] not in TERMINAL or row["status"] == j["status"] or "J3" in KNOWN_BROKEN, (
                f"J3: job {i} was {j['status']} and is now {row['status']}")

    @invariant()
    def one_active_job_per_run(self):
        with get_engine(self.dsn).connect() as conn:
            twice = conn.execute(text("SELECT run_id FROM jobs WHERE status IN ('queued', 'running') AND run_id IS NOT NULL "
                                      "GROUP BY run_id HAVING count(*) > 1")).all()
        assert not twice or "J2" in KNOWN_BROKEN, f"J2: runs with two active jobs: {[r[0] for r in twice]}"


def test_jobs(pg, tmp_path):
    profile = settings(settings.get_profile("state-models"), max_examples=150)  # rare orders: a given-up job, a batch's second job
    run_state_machine_as_test(lambda: JobsMachine(pg, tmp_path / "runs"), settings=profile)
