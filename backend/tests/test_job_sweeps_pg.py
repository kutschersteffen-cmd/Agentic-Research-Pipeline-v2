"""Slice 4 of job-engine-completion: the periodic orphan sweep, an `on_fail` that fails stays visible, counters that are
counted from rows, and writes fenced by the job's lease (AC-22 to AC-27c)."""
from __future__ import annotations

import asyncio
import logging
import time

import pytest
from sqlalchemy import text

from arp.config import Settings, get_settings
from arp.db.engine import get_engine
from arp.job_runtime.batch_runner import run_company_batch
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import JobKind, _Runner, enqueue, holding_job, recover, register_kind, still_mine, sweep_orphans, work
from arp.platform.llm.base import LLMUsage
from arp.schemas.common import CompanyRef
from arp.storage.run_store import RunStore
from tests.job_helpers import jobs

pytestmark = pytest.mark.usefixtures("pg")


def _on_fail_raises(params, error):
    raise ValueError("x")


register_kind(JobKind("sweep_probe", lambda params: asyncio.sleep(0)))
register_kind(JobKind("sweep_bad_cleanup", lambda params: asyncio.sleep(0), on_fail=_on_fail_raises))


def _sql(dsn: str, sql: str, **params) -> None:
    with get_engine(dsn).begin() as conn:
        conn.execute(text(sql), params)


def _run(pg, tmp_path, *, status: str = "running", age_minutes: int = 10, n: int = 3) -> tuple[RunStore, str]:
    store = RunStore(pg, tmp_path)
    run_id = JobManager(store).create_run("test", {}, n).run_id
    _sql(pg, "UPDATE runs SET status = :s, updated_at = now() - make_interval(mins => :a) WHERE run_id = :r",
         s=status, a=age_minutes, r=run_id)
    return store, run_id


def _status(store: RunStore, run_id: str) -> tuple[str, str | None]:
    m = store.load_manifest(run_id)
    return m.status.value, m.error


def _failed_events(store: RunStore, run_id: str) -> list[dict]:
    return [e for e in store.read_events(run_id) if e.get("type") == "run_failed"]


async def test_the_worker_sweeps_orphans_again_while_it_runs(pg, tmp_path):  # AC-22
    settings = Settings(job_heartbeat_seconds=0.05, job_lease_seconds=1)
    stop = asyncio.Event()
    loop = asyncio.create_task(work(settings, stop))
    await asyncio.sleep(0.3)  # the sweep at start has run
    store, run_id = _run(pg, tmp_path)
    job_id = enqueue(pg, "sweep_probe", {}, run_id=run_id)
    _sql(pg, "UPDATE jobs SET status = 'done', finished_at = now() WHERE id = :id", id=job_id)  # its job is over, the run is not
    deadline = time.monotonic() + 10
    while _status(store, run_id)[0] == "running" and time.monotonic() < deadline:
        await asyncio.sleep(0.1)
    stop.set()
    await loop
    assert _status(store, run_id) == ("failed", "interrupted")
    assert len(_failed_events(store, run_id)) == 1


def test_a_run_with_a_queued_job_is_left_alone(pg, tmp_path):  # AC-23
    store, run_id = _run(pg, tmp_path, status="pending")
    enqueue(pg, "sweep_probe", {}, run_id=run_id)
    assert sweep_orphans(pg) == 0
    assert _status(store, run_id) == ("pending", None)


def test_a_run_no_job_ever_named_and_a_young_run_are_left_alone(pg, tmp_path):  # AC-23
    foreground, foreground_id = _run(pg, tmp_path)  # a CLI run in the foreground
    young, young_id = _run(pg, tmp_path, age_minutes=1)
    _sql(pg, "INSERT INTO jobs (kind, params, run_id, status) VALUES ('sweep_probe', '{}', :r, 'done')", r=young_id)
    assert sweep_orphans(pg) == 0
    assert _status(foreground, foreground_id)[0] == "running" and _status(young, young_id)[0] == "running"


def test_an_authority_taxonomy_run_waiting_for_the_user_is_left_alone(pg, tmp_path):  # AC-23
    store, run_id = _run(pg, tmp_path)
    _sql(pg, "UPDATE runs SET run_type = 'authority_taxonomy' WHERE run_id = :r", r=run_id)
    job_id = enqueue(pg, "sweep_probe", {}, run_id=run_id)
    _sql(pg, "UPDATE jobs SET status = 'done', finished_at = now() WHERE id = :id", id=job_id)  # a stage ended, the next waits for the user
    assert sweep_orphans(pg) == 0
    assert _status(store, run_id) == ("running", None)


def test_a_failed_on_fail_is_written_on_the_job_row(pg):  # AC-24
    job_id = enqueue(pg, "sweep_bad_cleanup", {})
    assert _Runner(get_settings()).claim(job_id) is not None
    _sql(pg, "UPDATE jobs SET lease_expires_at = now() - interval '1 second', attempts = max_attempts WHERE id = :id", id=job_id)
    recover(pg)
    [row] = jobs(pg, f"id = {job_id}")
    assert (row["status"], row["error"]) == ("failed", "interrupted; on_fail failed: ValueError: x")


def test_the_run_a_failed_on_fail_left_running_is_ended_by_the_sweep(pg, tmp_path):  # AC-24b
    store, run_id = _run(pg, tmp_path)
    job_id = enqueue(pg, "sweep_bad_cleanup", {}, run_id=run_id)
    assert _Runner(get_settings()).claim(job_id) is not None
    _sql(pg, "UPDATE jobs SET lease_expires_at = now() - interval '1 second', attempts = max_attempts WHERE id = :id", id=job_id)
    recover(pg)
    assert _status(store, run_id)[0] == "running"
    assert sweep_orphans(pg) == 1
    assert _status(store, run_id) == ("failed", "interrupted")
    assert len(_failed_events(store, run_id)) == 1
    assert sweep_orphans(pg) == 0  # once


def _companies(*ids: str) -> list[CompanyRef]:
    return [CompanyRef(company_id=i, name=i) for i in ids]


class _Out:
    def __init__(self, company_id: str) -> None:
        self.company_id = company_id
        self.usage = LLMUsage(input_tokens=1, output_tokens=1)


async def _batch(store: RunStore, run_id: str, companies: list[CompanyRef], worker=None) -> None:
    async def default(c: CompanyRef) -> _Out:
        return _Out(c.company_id)

    await run_company_batch(run_id, companies, run_store=store, worker=worker or default,
                            result_to_json=lambda r: {"company_id": r.company_id}, review_items=lambda c, r: [],
                            cost_usd=lambda r: 0.1, concurrency=1)


async def test_a_resumed_attempt_counts_every_stored_result(pg, tmp_path):  # AC-25
    store = RunStore(pg, tmp_path)
    cs = _companies("a", "b", "c")
    run_id = JobManager(store).create_run("test", {}, 3).run_id
    await _batch(store, run_id, cs[:2])  # attempt 1 is lost after two results
    await _batch(store, run_id, cs)  # attempt 2 resumes with all three
    m = store.load_manifest(run_id)
    assert (m.completed_count, len(store.read_results(run_id))) == (3, 3)


async def test_the_counter_follows_the_rows_even_after_a_lost_update(pg, tmp_path):  # AC-26
    store = RunStore(pg, tmp_path)
    run_id = JobManager(store).create_run("test", {}, 3).run_id
    store.append_result(run_id, {"company_id": "a", "_key": "a"})  # a result whose counter update was lost
    await _batch(store, run_id, _companies("b"))
    m = store.load_manifest(run_id)
    assert m.completed_count == len(store.read_results(run_id)) == 2


async def test_a_job_that_lost_its_lease_writes_nothing(pg, tmp_path, caplog):  # AC-27, AC-27b
    store = RunStore(pg, tmp_path)
    run_id = JobManager(store).create_run("test", {}, 2).run_id
    job_id = enqueue(pg, "sweep_probe", {}, run_id=run_id)
    runner = _Runner(get_settings())
    assert runner.claim(job_id) is not None
    with holding_job(job_id, runner.owner, pg):
        assert still_mine()
        _sql(pg, "UPDATE jobs SET lease_owner = 'someone-else' WHERE id = :id", id=job_id)  # another worker took the job over
        with caplog.at_level(logging.WARNING):
            await _batch(store, run_id, _companies("a", "b"))
    assert store.read_results(run_id) == []
    m = store.load_manifest(run_id)
    assert m.completed_count == 0
    assert (m.input_tokens, round(m.estimated_cost_usd, 2)) == (2, 0.2)  # the calls were paid for: their cost stays
    assert any(str(job_id) in r.getMessage() and "no longer holds its lease" in r.getMessage() for r in caplog.records)


async def test_a_dropped_attempt_leaves_exactly_one_result_per_company(pg, tmp_path):  # AC-27c
    store = RunStore(pg, tmp_path)
    run_id = JobManager(store).create_run("test", {}, 1).run_id
    job_id = enqueue(pg, "sweep_probe", {}, run_id=run_id)
    runner = _Runner(get_settings())
    assert runner.claim(job_id) is not None
    cs = _companies("a")
    with holding_job(job_id, runner.owner, pg):
        _sql(pg, "UPDATE jobs SET lease_owner = 'someone-else' WHERE id = :id", id=job_id)
        await _batch(store, run_id, cs)  # the old attempt: dropped
    await _batch(store, run_id, cs)  # the new attempt, outside any job
    assert len(store.read_results(run_id)) == 1
    assert store.load_manifest(run_id).completed_count == 1
