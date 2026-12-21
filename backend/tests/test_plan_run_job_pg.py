"""The `plan_run` job (spec job-engine-completion slice 1): a plan runs as a job, one job per plan, a lost worker's
plan is resumed by attempt 2, a given-up job fails its plan (AC-1..AC-3, AC-5, AC-10)."""
from __future__ import annotations

import asyncio
import threading
import time

import pytest
from sqlalchemy import text

from arp.config import get_settings
from arp.db.engine import get_engine
from arp.job_runtime.jobs import RunBusy, _Runner, recover, run_now
from arp.orchestration import plan_worker
from arp.orchestration.plan_executor import Step, cancel_plan, claim_plan, run_plan
from arp.orchestration.plan_store import PlanStore
from arp.orchestration.plan_worker import enqueue_plan, scan
from arp.runtime.job_handlers import plan_run
from arp.runtime.job_kinds import register_job_kinds
from tests.plan_fixtures import scan_and_run
from tests.test_plan_worker_pg import P3Stubs, _approved


@pytest.fixture
def store(pg):
    register_job_kinds()
    return PlanStore(pg)


def _jobs(pg, plan_id) -> list[dict]:
    with get_engine(pg).connect() as conn:
        rows = conn.execute(text("SELECT id, status, attempts, error FROM jobs WHERE kind = 'plan_run' "
                                 "AND params->>'plan_id' = :id ORDER BY id"), {"id": plan_id})
        return [dict(r._mapping) for r in rows]


def _running(store) -> str:
    plan_id = _approved(store)
    claim_plan(store, plan_id)
    return plan_id


def test_queueing_a_second_job_for_a_plan_is_refused(store, pg):  # AC-1, AC-2
    plan_id = _running(store)
    enqueue_plan(store, plan_id)
    with pytest.raises(RunBusy, match=f"^Plan {plan_id} already has a worker$"):
        enqueue_plan(store, plan_id)
    assert [j["status"] for j in _jobs(pg, plan_id)] == ["queued"]
    other = _running(store)  # another plan is not held back
    enqueue_plan(store, other)


def test_a_plan_that_reaches_a_review_gate_ends_its_job(store, pg):  # AC-3
    plan_id = _running(store)
    scan_and_run(store, P3Stubs(gate_seq=2).steps(), lambda c: False)
    assert store.get(plan_id)["status"] == "awaiting_review"
    assert [j["status"] for j in _jobs(pg, plan_id)] == ["done"]
    assert scan(store, lambda c: False) == []  # no job while the review is open


def test_a_job_lost_with_its_worker_is_resumed_by_attempt_two(store, pg, monkeypatch):  # AC-5
    plan_id = _running(store)
    stubs = P3Stubs()
    steps = stubs.steps()
    extraction = steps["extraction"]

    def dies(launch_key, **params):
        raise SystemExit  # the first worker is gone: `run_plan` leaves step 2 `starting`
    steps["extraction"] = Step(dies, extraction.finish)
    monkeypatch.setattr(plan_worker, "build_runtime", lambda _settings: (steps, lambda c: True))
    job_id = enqueue_plan(store, plan_id)
    runner = _Runner(get_settings())
    assert runner.claim(job_id)["attempts"] == 1
    with pytest.raises(SystemExit):
        run_plan(plan_id, store, steps, lambda c: True, return_at_gate=True, active_only=True)
    with get_engine(pg).begin() as conn:  # its lease runs out
        conn.execute(text("UPDATE jobs SET lease_expires_at = now() - interval '1 second' WHERE id = :id"), {"id": job_id})
    recover(pg)
    assert [(j["status"], j["attempts"]) for j in _jobs(pg, plan_id)] == [("queued", 1)]
    steps["extraction"] = extraction
    asyncio.run(run_now(get_settings(), [job_id]))
    assert store.get(plan_id)["status"] == "done"
    assert [(j["status"], j["attempts"]) for j in _jobs(pg, plan_id)] == [("done", 2)]
    assert stubs.starts[1] == 1  # step 1 was done by attempt 1 and is not started again


def test_a_job_given_up_fails_its_plan_so_scan_does_not_queue_it_again(store, pg):
    plan_id = _running(store)
    job_id = enqueue_plan(store, plan_id)
    runner = _Runner(get_settings())
    for _ in range(3):  # three workers lost, one after the other
        assert runner.claim(job_id) is not None
        with get_engine(pg).begin() as conn:
            conn.execute(text("UPDATE jobs SET lease_expires_at = now() - interval '1 second' WHERE id = :id"), {"id": job_id})
        recover(pg)
    assert [(j["status"], j["error"]) for j in _jobs(pg, plan_id)] == [("failed", "interrupted")]
    plan = store.get(plan_id)
    assert (plan["status"], plan["error"]) == ("failed", "interrupted")
    assert scan(store, lambda c: True) == []


def test_an_error_outside_the_steps_fails_the_plan(store, pg, monkeypatch):
    plan_id = _running(store)
    job_id = enqueue_plan(store, plan_id)

    def broken(_settings):
        raise RuntimeError("no model configured")

    monkeypatch.setattr(plan_worker, "build_runtime", broken)
    asyncio.run(run_now(get_settings(), [job_id]))
    assert [j["status"] for j in _jobs(pg, plan_id)] == ["failed"]
    plan = store.get(plan_id)
    assert plan["status"] == "failed" and "no model configured" in plan["error"]


def test_a_cancelled_plan_starts_no_step(store, pg):  # AC-10
    plan_id = _running(store)
    stubs = P3Stubs()
    enqueue_plan(store, plan_id)
    cancel_plan(plan_id, store)
    scan_and_run(store, stubs.steps(), lambda c: True)
    assert not stubs.starts
    assert store.get(plan_id)["status"] == "cancelled"
    assert [j["status"] for j in _jobs(pg, plan_id)] == ["done"]


def test_a_cancelled_plan_needs_no_runtime(store, pg, monkeypatch):  # AC-10
    plan_id = _running(store)
    job_id = enqueue_plan(store, plan_id)
    cancel_plan(plan_id, store)

    def broken(_settings):
        raise RuntimeError("no model configured")

    monkeypatch.setattr(plan_worker, "build_runtime", broken)
    asyncio.run(run_now(get_settings(), [job_id]))
    assert [j["status"] for j in _jobs(pg, plan_id)] == ["done"]
    assert store.get(plan_id)["status"] == "cancelled"


@pytest.mark.parametrize("blocked_kind, later_starts", [("extraction", 0), ("report_render", 1)])
def test_a_job_that_lost_its_lease_leaves_the_plan_to_attempt_two(store, monkeypatch, blocked_kind, later_starts):
    plan_id = _running(store)
    stubs = P3Stubs()
    steps = stubs.steps()
    inner = steps[blocked_kind]
    inside, release, ended = threading.Event(), threading.Event(), threading.Event()

    def start(launch_key, **params):
        inside.set()
        release.wait(10)
        return inner.start(launch_key, **params)

    def finish(run_id, **params):
        try:
            return inner.finish(run_id, **params)
        finally:
            ended.set()

    steps[blocked_kind] = Step(start, finish)
    monkeypatch.setattr(plan_worker, "build_runtime", lambda _settings: (steps, lambda c: True))

    async def go():
        task = asyncio.create_task(plan_run({"plan_id": plan_id}))
        await asyncio.to_thread(inside.wait, 10)
        task.cancel()  # the heartbeat lost the lease
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(go())
    assert ended.wait(10)
    time.sleep(0.3)  # the plan's thread ends on its own
    assert stubs.starts[3] == later_starts  # the step in progress finished; no step after it started
    assert store.get(plan_id)["status"] == "running"  # not done, not failed: attempt 2 decides


def test_the_cli_run_and_the_scan_start_each_step_once(store, pg, monkeypatch):
    from typer.testing import CliRunner

    from arp.cli import plan as plan_cli

    plan_id = _approved(store)
    stubs = P3Stubs()
    steps = stubs.steps()
    inner = steps["universe_build"]
    inside, release = threading.Event(), threading.Event()

    def start(launch_key, **params):
        inside.set()
        release.wait(10)
        return inner.start(launch_key, **params)

    steps["universe_build"] = Step(start, inner.finish)
    monkeypatch.setattr(plan_worker, "build_runtime", lambda _settings: (steps, lambda c: True))
    monkeypatch.setattr(plan_cli, "_runtime", lambda: (steps, lambda c: True))
    result = []
    thread = threading.Thread(target=lambda: result.append(CliRunner().invoke(plan_cli.plan_app, ["run", plan_id])))
    thread.start()
    assert inside.wait(10)
    assert scan(store, lambda c: True) == []  # the CLI's job is the plan's worker
    assert CliRunner().invoke(plan_cli.plan_app, ["run", plan_id]).exit_code == 1  # and a second run is refused
    release.set()
    thread.join(20)
    assert result[0].stdout.strip() == "done"
    assert dict(stubs.starts) == {1: 1, 2: 1, 3: 1}


def test_the_cli_waits_for_a_job_the_scan_queued_first(store, monkeypatch):
    from typer.testing import CliRunner

    from arp.cli import plan as plan_cli

    plan_id = _approved(store)
    stubs = P3Stubs()
    monkeypatch.setattr(plan_worker, "build_runtime", lambda _settings: (stubs.steps(), lambda c: True))
    monkeypatch.setattr(plan_cli, "_runtime", lambda: (stubs.steps(), lambda c: True))
    queue = plan_worker.enqueue_plan

    def scan_was_first(store, plan_id):
        queue(store, plan_id)  # the leader's scan queued the job between the CLI's claim and its own enqueue
        raise RunBusy(plan_id)

    monkeypatch.setattr(plan_worker, "enqueue_plan", scan_was_first)
    result = CliRunner().invoke(plan_cli.plan_app, ["run", plan_id])
    assert (result.exit_code, result.stdout.strip()) == (0, "done")
    assert dict(stubs.starts) == {1: 1, 2: 1, 3: 1}


def test_a_plan_cancelled_during_a_step_starts_no_later_step(store, pg):  # AC-10
    plan_id = _running(store)
    stubs = P3Stubs()
    steps = stubs.steps()
    first = steps["universe_build"].start

    def cancelling_start(launch_key, **kw):
        out = first(launch_key, **kw)
        cancel_plan(plan_id, store)  # the cancel lands while step 1 runs
        return out

    steps["universe_build"] = Step(cancelling_start, steps["universe_build"].finish)
    enqueue_plan(store, plan_id)
    scan_and_run(store, steps, lambda c: True)
    assert dict(stubs.starts) == {1: 1}
    assert store.get(plan_id)["status"] == "cancelled"
    assert [j["status"] for j in _jobs(pg, plan_id)] == ["done"]
