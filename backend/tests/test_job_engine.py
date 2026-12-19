"""The job engine (spec postgres-job-engine, slice 1): claiming, leases, timeouts, settings, enqueue and the worker's exit.
Handlers are test kinds; the request-side wiring is in the tests of each start path."""

import asyncio
import os
import signal
import subprocess
import sys
import textwrap
import time
from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from arp.api import deps
from arp.api.auth import Principal, current_user
from arp.api.routers import extraction
from arp.config import Settings, get_settings
from arp.extraction import pipeline
from arp.job_runtime import jobs as jobs_module
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import (
    JobKind,
    RunBusy,
    enqueue,
    enqueue_run,
    recover,
    register_kind,
    restore_settings,
    run_now,
    run_until_done,
    settings_patch,
    work,
)
from arp.schemas.common import JobStatus
from arp.storage.run_store import RunStore
from tests.job_helpers import jobs

SEEN: list = []
LOST: list = []
FAILED_WITH: list = []


async def _collect(params):
    SEEN.append(params["_job_id"])
    await asyncio.sleep(0.01)


async def _sleep_3(params):
    await asyncio.sleep(3)


async def _sleep_10_and_note_cancel(params):
    try:
        await asyncio.sleep(10)
    except asyncio.CancelledError:
        LOST.append("cancelled")
        raise


async def _sleep_5(params):
    await asyncio.sleep(5)


async def _boom(params):
    raise ValueError("boom")


async def _sleep_30(params):
    await asyncio.sleep(30)


THREAD: list = []


async def _write_in_a_thread(params):
    def write():
        THREAD.append("started")
        time.sleep(1)
        THREAD.append("written")

    await asyncio.to_thread(write)


def _note(params, error):
    FAILED_WITH.append((params["_job_id"], error))


for _kind in (
    JobKind("engine_collect", _collect),
    JobKind("engine_sleep_3", _sleep_3),
    JobKind("engine_sleep_10", _sleep_10_and_note_cancel),
    JobKind("engine_timeout", _sleep_5, timeout_s=1, on_fail=_note),
    JobKind("engine_boom", _boom, on_fail=_note),
    JobKind("engine_sleep_30", _sleep_30, max_attempts=3),
    JobKind("engine_thread", _write_in_a_thread, max_attempts=3),
):
    register_kind(_kind)


@pytest.fixture(autouse=True)
def _reset(pg):
    SEEN.clear(), LOST.clear(), FAILED_WITH.clear(), THREAD.clear()
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _settings(**kw) -> Settings:
    return get_settings().model_copy(update=kw)


def _row(dsn, job_id):
    with create_engine(dsn).connect() as conn:
        return dict(conn.execute(text("SELECT * FROM jobs WHERE id = :id"), {"id": job_id}).one()._mapping)


def test_the_jobs_table_has_the_spec_columns(pg):  # AC-1
    with create_engine(pg).connect() as conn:
        columns = {r[0]: r[1] for r in conn.execute(text(
            "SELECT column_name, data_type FROM information_schema.columns WHERE table_name = 'jobs'"))}
    assert columns == {
        "id": "bigint", "kind": "text", "params": "jsonb", "run_id": "text", "status": "text", "batch_id": "text",
        "batch_index": "integer", "attempts": "integer", "max_attempts": "integer", "lease_owner": "text",
        "lease_expires_at": "timestamp with time zone", "heartbeat_at": "timestamp with time zone", "error": "text",
        "created_at": "timestamp with time zone", "started_at": "timestamp with time zone", "finished_at": "timestamp with time zone",
    }


async def test_two_workers_run_each_job_once(pg):  # AC-16
    ids = [enqueue(pg, "engine_collect", {}) for _ in range(40)]
    settings, stop = _settings(job_slots=4), asyncio.Event()
    loops = [asyncio.create_task(work(settings, stop)) for _ in range(2)]
    deadline = time.monotonic() + 60
    while jobs(pg, "status IN ('queued', 'running')") and time.monotonic() < deadline:
        await asyncio.sleep(0.05)
    stop.set()
    await asyncio.gather(*loops)
    assert sorted(SEEN) == sorted(ids)


async def test_the_heartbeat_keeps_a_long_job_alive(pg):  # AC-17
    job_id = enqueue(pg, "engine_sleep_3", {})
    await run_now(_settings(job_lease_seconds=1, job_heartbeat_seconds=0.3), [job_id])
    row = _row(pg, job_id)
    assert (row["status"], row["attempts"]) == ("done", 1)


async def test_a_lost_lease_cancels_the_handler_and_leaves_the_row(pg):  # AC-18
    job_id = enqueue(pg, "engine_sleep_10", {})
    task = asyncio.create_task(run_now(_settings(job_lease_seconds=1, job_heartbeat_seconds=0.3), [job_id]))
    while _row(pg, job_id)["status"] != "running":
        await asyncio.sleep(0.02)
    with create_engine(pg).begin() as conn:
        conn.execute(text("UPDATE jobs SET lease_owner = 'other:1:00000000' WHERE id = :id"), {"id": job_id})
    started = time.monotonic()
    while not LOST and time.monotonic() - started < 3:
        await asyncio.sleep(0.02)
    assert LOST == ["cancelled"] and time.monotonic() - started < 1.5  # the spec says 1 s; the margin is for a busy runner
    await task
    row = _row(pg, job_id)
    assert (row["lease_owner"], row["status"]) == ("other:1:00000000", "running")


async def test_a_timeout_fails_the_job_and_calls_on_fail(pg):  # AC-19
    job_id = enqueue(pg, "engine_timeout", {})
    await run_now(get_settings(), [job_id])
    row = _row(pg, job_id)
    assert (row["status"], row["error"]) == ("failed", "timed out after 1 s")
    assert [(job_id, "timed out after 1 s")] == FAILED_WITH


async def test_a_handler_that_raises_fails_the_job_without_on_fail(pg):  # AC-20
    job_id = enqueue(pg, "engine_boom", {})
    await run_now(get_settings(), [job_id])
    row = _row(pg, job_id)
    assert (row["status"], row["error"]) == ("failed", "ValueError: boom")
    assert FAILED_WITH == []


def test_the_heartbeat_must_fit_in_the_lease():  # AC-21
    with pytest.raises(ValidationError, match="job_heartbeat_seconds must be at most job_lease_seconds / 3"):
        Settings(job_lease_seconds=30, job_heartbeat_seconds=11)
    assert Settings(job_lease_seconds=30, job_heartbeat_seconds=10).job_heartbeat_seconds == 10


def test_settings_cross_the_queue_without_secrets(tmp_path):  # AC-22
    base = get_settings()
    changed = base.model_copy(update={"runs_dir": tmp_path / "other", "pre_identity_enabled": not base.pre_identity_enabled,
                                      "extraction_group_size": base.extraction_group_size + 3, "anthropic_api_key": "sk-not-stored"})
    patch = settings_patch(changed)
    assert set(patch) == {"runs_dir", "pre_identity_enabled", "extraction_group_size"}
    restored = restore_settings(patch)
    assert restored.runs_dir == tmp_path / "other" and restored.pre_identity_enabled is changed.pre_identity_enabled
    assert restored.extraction_group_size == changed.extraction_group_size
    assert restored.anthropic_api_key == base.anthropic_api_key  # the worker's own


def test_a_second_job_for_a_run_is_refused(pg, tmp_path):  # AC-26
    store = RunStore(pg, tmp_path / "runs")
    run_id = JobManager(store).create_run("extraction", {}, 1).run_id
    enqueue(pg, "engine_collect", {}, run_id=run_id)
    with pytest.raises(RunBusy, match=f"^Run {run_id} already has a worker$"):
        enqueue(pg, "engine_collect", {}, run_id=run_id)
    assert len(jobs(pg, f"run_id = '{run_id}'")) == 1


def test_a_finished_job_frees_the_run_for_a_new_one(pg, tmp_path):
    store = RunStore(pg, tmp_path / "runs")
    run_id = JobManager(store).create_run("extraction", {}, 1).run_id
    first = enqueue(pg, "engine_collect", {}, run_id=run_id)
    asyncio.run(run_now(get_settings(), [first]))
    second = enqueue(pg, "engine_collect", {}, run_id=run_id)
    assert second > first


def test_an_unknown_kind_is_refused_when_enqueued(pg):
    with pytest.raises(ValueError, match="engine_nope"):
        enqueue(pg, "engine_nope", {})


def test_a_worker_leaves_a_job_of_a_kind_it_does_not_know_queued(pg):
    """Slice 2 adds kinds: a worker that still runs the older code must not fail their jobs during an upgrade."""
    with create_engine(pg).begin() as conn:
        job_id = conn.execute(text("INSERT INTO jobs (kind, status, max_attempts) VALUES ('engine_gone', 'queued', 1) RETURNING id")).scalar_one()
    asyncio.run(run_now(get_settings(), [job_id]))
    assert (_row(pg, job_id)["status"], _row(pg, job_id)["attempts"]) == ("queued", 0)


def test_recovery_requeues_while_attempts_are_left_and_then_gives_up(pg):
    with create_engine(pg).begin() as conn:
        ids = [conn.execute(text(
            "INSERT INTO jobs (kind, status, attempts, max_attempts, lease_owner, lease_expires_at) "
            "VALUES ('engine_collect', 'running', :a, 3, 'gone:1:00000000', now() - interval '1 minute') RETURNING id"),
            {"a": a}).scalar_one() for a in (1, 3)]
    recover(pg)
    assert [_row(pg, i)["status"] for i in ids] == ["queued", "failed"]
    assert _row(pg, ids[1])["error"] == "interrupted" and _row(pg, ids[0])["lease_owner"] is None


def test_sigterm_ends_the_worker_at_once_and_its_job_is_recovered(pg, tmp_path):  # AC-28
    job_id = enqueue(pg, "engine_sleep_30", {})
    script = textwrap.dedent("""
        import asyncio
        from arp.job_runtime.jobs import JobKind, register_kind

        async def sleeper(params):
            await asyncio.sleep(30)

        register_kind(JobKind("engine_sleep_30", sleeper, max_attempts=3))
        from arp.worker.main import run_worker
        asyncio.run(run_worker(jobs_only=True))
        print("worker stopped", flush=True)  # the interpreter's own teardown (heavy imports) takes a second more
    """)
    env = {**os.environ, "ARP_RUNS_DIR": str(tmp_path / "runs")}
    proc = subprocess.Popen([sys.executable, "-c", script], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 60
        while _row(pg, job_id)["status"] != "running":
            assert proc.poll() is None and time.monotonic() < deadline, proc.stderr.read() if proc.poll() is not None else "not claimed"
            time.sleep(0.1)
        proc.send_signal(signal.SIGTERM)
        started = time.monotonic()
        assert proc.stdout.readline().strip() == "worker stopped"
        assert time.monotonic() - started < 2
        proc.wait(timeout=15)
    finally:
        if proc.poll() is None:
            proc.kill()
    with create_engine(pg).connect() as conn:
        left = conn.execute(text("SELECT status, lease_expires_at <= now() AS expired FROM jobs WHERE id = :id"), {"id": job_id}).one()
    assert (left.status, left.expired) == ("running", True)
    recover(pg)
    assert _row(pg, job_id)["status"] == "queued"


async def _stop_during_a_thread_write(pg, wait):
    job_id = enqueue(pg, "engine_thread", {})
    settings, stop = _settings(job_lease_seconds=60, job_heartbeat_seconds=15), asyncio.Event()
    loop_task = asyncio.create_task(work(settings, stop))
    while "started" not in THREAD:
        await asyncio.sleep(0.02)
    stop.set()
    await loop_task
    return _row(pg, job_id)


async def test_a_stopping_worker_waits_for_the_threads_of_its_jobs_before_it_hands_them_over(pg):
    row = await _stop_during_a_thread_write(pg, None)
    assert THREAD == ["started", "written"]  # no other worker could have claimed the job before the write ended
    assert row["status"] == "running" and row["lease_expires_at"] <= row["heartbeat_at"] + timedelta(seconds=60)
    with create_engine(pg).connect() as conn:
        assert conn.scalar(text("SELECT lease_expires_at <= now() FROM jobs WHERE id = :id"), {"id": row["id"]})


async def test_a_stopping_worker_leaves_the_lease_alone_while_a_thread_still_writes(pg, monkeypatch):
    monkeypatch.setattr(jobs_module, "_stop_wait", lambda settings: 0.2)
    row = await _stop_during_a_thread_write(pg, None)
    assert THREAD == ["started"]  # it did not wait for the write...
    with create_engine(pg).connect() as conn:  # ...so it also did not expire the lease: that runs out by itself
        assert conn.scalar(text("SELECT lease_expires_at > now() + interval '30 seconds' FROM jobs WHERE id = :id"), {"id": row["id"]})
    await asyncio.sleep(1)  # the thread ends before the test does


async def test_a_job_that_cannot_renew_its_lease_stops_itself(pg, monkeypatch):
    def down(dsn):
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    monkeypatch.setattr(jobs_module, "_lease_engine", down)  # the heartbeat has its own engine, which is what fails here
    job_id = enqueue(pg, "engine_sleep_10", {})
    task = asyncio.create_task(run_now(_settings(job_lease_seconds=2, job_heartbeat_seconds=0.5), [job_id]))
    started = time.monotonic()
    while not LOST and time.monotonic() - started < 6:
        await asyncio.sleep(0.05)
    assert LOST == ["cancelled"]
    assert time.monotonic() - started < 2.5  # before the lease ran out: at lease - heartbeat
    await task
    assert _row(pg, job_id)["status"] == "running"  # not ours to finish; recovery handles it


async def test_run_until_done_waits_for_a_job_another_worker_holds(pg):
    with create_engine(pg).begin() as conn:
        job_id = conn.execute(text(
            "INSERT INTO jobs (kind, status, attempts, max_attempts, lease_owner, lease_expires_at) "
            "VALUES ('engine_collect', 'running', 1, 3, 'other:1:00000000', now() + interval '1 minute') RETURNING id")).scalar_one()
    waiting = asyncio.create_task(run_until_done(get_settings(), [job_id]))
    await asyncio.sleep(1.5)
    assert not waiting.done() and SEEN == []
    with create_engine(pg).begin() as conn:
        conn.execute(text("UPDATE jobs SET status = 'done', lease_owner = NULL WHERE id = :id"), {"id": job_id})
    await asyncio.wait_for(waiting, 5)


async def test_run_until_done_recovers_and_runs_the_job_of_a_dead_worker(pg):
    with create_engine(pg).begin() as conn:
        job_id = conn.execute(text(
            "INSERT INTO jobs (kind, status, attempts, max_attempts, lease_owner, lease_expires_at) "
            "VALUES ('engine_collect', 'running', 1, 3, 'gone:1:00000000', now() - interval '1 minute') RETURNING id")).scalar_one()
    await asyncio.wait_for(run_until_done(get_settings(), [job_id]), 10)
    assert [job_id] == SEEN and _row(pg, job_id)["status"] == "done"


# --- the request side: S1 is POST /api/extraction/runs ---

SCHEMA = {"schema_id": "s", "name": "s", "fields": []}
S1 = {"companies": [{"company_id": "c1", "name": "Acme"}], "datapoint_schema": SCHEMA, "trial": True}


def _app(settings, store):
    app = FastAPI()
    app.include_router(extraction.router)
    app.dependency_overrides[deps.settings_dep] = lambda: settings
    app.dependency_overrides[deps.get_run_store] = lambda: store
    app.dependency_overrides[current_user] = lambda: Principal(user_id="u", name="U", role="analyst")
    return app


def test_a_run_started_through_the_api_completes_in_the_process(pg, tmp_path, monkeypatch):  # AC-25
    monkeypatch.setenv("ARP_JOBS_IN_PROCESS", "true")
    monkeypatch.setenv("ARP_ANTHROPIC_API_KEY", "unused")
    monkeypatch.setenv("ARP_GEMINI_API_KEY", "unused")
    get_settings.cache_clear()
    settings = Settings(anthropic_api_key="unused", gemini_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache", jobs_in_process=True)
    store = RunStore(pg, settings.runs_dir)

    async def execute(run_id, *_a, **_k):
        JobManager(store).record_progress(run_id, completed_delta=1)
        JobManager(store).finish_run(run_id)

    monkeypatch.setattr(pipeline, "execute_extraction_run", execute)  # the model-free end of the run; the Stack rows run it whole
    monkeypatch.setattr("arp.runtime.job_kinds.review_after_run", lambda *_a: None)
    with TestClient(_app(settings, store)) as client:
        res = client.post("/api/extraction/runs", json=S1)
        assert res.status_code == 200, res.text
        run_id = res.json()["run_id"]
        deadline = time.monotonic() + 30
        while store.load_manifest(run_id).status != JobStatus.COMPLETED and time.monotonic() < deadline:
            time.sleep(0.05)
    assert store.load_manifest(run_id).status == JobStatus.COMPLETED
    [job] = jobs(pg)
    assert (job["kind"], job["status"], job["run_id"], job["params"]["mode"]) == ("run", "done", run_id, "start")


def test_without_a_model_key_the_start_is_a_503_and_leaves_no_rows(pg, tmp_path):  # AC-27
    from arp.api.main import app as real_app

    settings = Settings(anthropic_api_key="", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache", standins_dir=None)
    store = RunStore(pg, settings.runs_dir)
    real_app.dependency_overrides[deps.settings_dep] = lambda: settings
    real_app.dependency_overrides[deps.get_run_store] = lambda: store
    real_app.dependency_overrides[current_user] = lambda: Principal(user_id="u", name="U", role="analyst")
    try:
        res = TestClient(real_app).post("/api/extraction/runs", json=S1)
    finally:
        real_app.dependency_overrides.clear()
    assert res.status_code == 503, res.text
    with create_engine(pg).connect() as conn:
        assert conn.execute(text("SELECT (SELECT count(*) FROM runs) + (SELECT count(*) FROM jobs)")).scalar_one() == 0


def test_a_run_is_queued_with_its_settings_and_a_start_mode(pg, tmp_path):  # AC-3, AC-37c: the row a worker reads
    store = RunStore(pg, tmp_path / "runs")
    run_id = JobManager(store).create_run("extraction", {}, 1).run_id
    job_id = enqueue_run(store, run_id, _settings(extraction_group_size=11, runs_dir=tmp_path / "runs"), review_after=True)
    row = _row(pg, job_id)
    assert (row["kind"], row["status"], row["run_id"], row["max_attempts"], row["attempts"]) == ("run", "queued", run_id, 3, 0)
    assert row["params"]["mode"] == "start" and row["params"]["review_after"] is True
    assert row["params"]["settings"]["extraction_group_size"] == 11


def test_arp_runs_cancel_ends_a_run_whose_job_no_worker_took(pg, tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from arp.cli import app

    monkeypatch.setenv("ARP_RUNS_DIR", str(tmp_path / "runs"))
    get_settings.cache_clear()
    store = RunStore(pg, tmp_path / "runs")
    run_id = JobManager(store).create_run("extraction", {}, 1).run_id
    enqueue_run(store, run_id, get_settings())
    res = CliRunner().invoke(app, ["runs", "cancel", run_id])
    assert res.exit_code == 0, res.output
    assert [j["status"] for j in jobs(pg)] == ["cancelled"]
    assert store.load_manifest(run_id).status != JobStatus.RUNNING


# --- kind `run`: what a retried or unreadable job does to its run ---

def _run_params(run_id, attempt, **extra):
    return {"mode": "start", "settings": {}, "review_after": False, "_run_id": run_id, "_attempt": attempt, **extra}


def _handler_never_runs(monkeypatch):
    from arp.runtime import job_kinds

    async def boom(*_a, **_k):
        raise AssertionError("the run must not execute again")

    monkeypatch.setattr(job_kinds, "execute_stored_run", boom)
    monkeypatch.setattr(job_kinds, "resume_run", boom)
    return job_kinds


async def test_a_retry_leaves_a_run_the_lost_worker_had_finished(pg, tmp_path, monkeypatch):
    job_kinds = _handler_never_runs(monkeypatch)
    store = RunStore(pg, tmp_path / "runs")
    run_id = JobManager(store).create_run("extraction", {}, 1).run_id
    JobManager(store).finish_run(run_id)
    await job_kinds._run_job(_run_params(run_id, 2))
    assert store.load_manifest(run_id).status == JobStatus.COMPLETED


async def test_a_retry_carries_out_a_cancel_instead_of_resuming(pg, tmp_path, monkeypatch):
    job_kinds = _handler_never_runs(monkeypatch)
    store = RunStore(pg, tmp_path / "runs")
    run_id = JobManager(store).create_run("extraction", {}, 3).run_id
    JobManager(store).request_cancel(run_id)
    await job_kinds._run_job(_run_params(run_id, 2))
    assert store.load_manifest(run_id).status == JobStatus.CANCELLED


async def test_a_settings_patch_the_worker_cannot_read_fails_the_run(pg, tmp_path):
    from arp.runtime import job_kinds

    store = RunStore(pg, tmp_path / "runs")
    run_id = JobManager(store).create_run("extraction", {}, 1).run_id
    with pytest.raises(ValidationError):
        await job_kinds._run_job(_run_params(run_id, 1, settings={"job_heartbeat_seconds": 1000}))
    manifest = store.load_manifest(run_id)
    assert manifest.status == JobStatus.FAILED and "Could not start the run" in manifest.error


async def test_a_retried_company_gets_its_error_back_when_the_job_gives_up(pg, tmp_path):
    from arp.runtime import job_kinds

    store = RunStore(pg, tmp_path / "runs")
    run_id = JobManager(store).create_run("extraction", {}, 1).run_id
    store.append_error(run_id, {"key": "c1", "error": "old"})
    error_row = {"key": "c2", "error": "kept"}
    job_kinds._run_job_gave_up(_run_params(run_id, 3, settings={}, restore_errors=[{"key": "c1", "error": "old"}, error_row],
                                           company_ids=["c2"]), "interrupted")
    assert [r["key"] for r in store.read_errors(run_id)] == ["c1", "c2"]  # c1 had its row already; c2's came back once
    assert store.load_manifest(run_id).status == JobStatus.FAILED


async def test_a_retry_that_is_cancelled_keeps_retrying_until_the_job_ends(pg, tmp_path, monkeypatch):
    from arp.runtime import job_kinds

    async def cancelled(*_a, **_k):
        raise asyncio.CancelledError

    monkeypatch.setattr(job_kinds, "resume_run", cancelled)
    store = RunStore(pg, tmp_path / "runs")
    run_id = JobManager(store).create_run("extraction", {}, 1).run_id
    manifest = store.load_manifest(run_id)
    manifest.params["retrying"] = ["c1"]
    store.save_manifest(manifest)
    params = _run_params(run_id, 1, mode="resume", company_ids=["c1"])
    with pytest.raises(asyncio.CancelledError):
        await job_kinds._run_job(params)
    assert store.load_manifest(run_id).params.get("retrying") == ["c1"]  # the job is retried: the company stays Waiting
    job_kinds._run_job_gave_up(params, "interrupted")
    assert "retrying" not in store.load_manifest(run_id).params
