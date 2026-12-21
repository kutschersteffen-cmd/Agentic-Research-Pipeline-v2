"""Barrier derivations run as `barrier_derivation` jobs (spec job-engine-completion slice 3): `POST /derive` and
`POST /cells/{code}/{region}/choices` answer at once with the run's id, the job runs the derivation, and a job given up
fails its run (AC-18 to AC-21)."""
from __future__ import annotations

import time

import pytest
from sqlalchemy import text

from arp.config import get_settings
from arp.db.engine import get_engine
from arp.job_runtime.jobs import _Runner, recover
from arp.runtime.job_kinds import register_job_kinds
from tests import test_tb_derivation as tb
from tests.postgres_helpers import pg_dsn
from tests.transition_barrier_helpers import A_ANALYST, CELL, derive, run_derivations

pytestmark = pytest.mark.usefixtures("pg")
env, client = tb.env, tb.client  # the fixtures of the derivation tests
API = tb.API


def _jobs() -> list[dict]:
    with get_engine(pg_dsn()).connect() as conn:
        return [dict(r._mapping) for r in conn.execute(text(
            "SELECT id, status, error, run_id FROM jobs WHERE kind = 'barrier_derivation' ORDER BY id"))]


def _run(env, run_id):
    return env[0].load_manifest(run_id)


def _start(client):
    register_job_kinds()
    started = time.monotonic()
    res = tb.as_user(client, A_ANALYST).post(f"{API}/derive", json={"cells": [{"code": "STL-R1", "region": "European Union"}]})
    return res, time.monotonic() - started


def test_derive_answers_at_once_with_a_running_run_and_one_queued_job(client, env):  # AC-18
    res, seconds = _start(client)
    assert res.status_code == 200 and seconds < 2
    run_id = res.json()["run_id"]
    assert _run(env, run_id).status.value in ("pending", "running")
    [job] = _jobs()
    assert (job["status"], job["run_id"]) == ("queued", run_id)
    assert tb.as_user(client, A_ANALYST).get(CELL).json()["latest_result"] is None  # nothing derived until a worker runs it


def test_the_job_derives_the_cell_and_completes_the_run(client, env):  # AC-19
    tb.conflict(client)
    run_id = derive(tb.as_user(client, A_ANALYST))
    assert _run(env, run_id).status.value == "completed"
    assert tb.as_user(client, A_ANALYST).get(CELL).json()["latest_result"]["run_id"] == run_id
    assert [j["status"] for j in _jobs()][-1] == "done"


def test_a_job_given_up_fails_its_run(client, env):  # AC-20
    res, _ = _start(client)
    run_id = res.json()["run_id"]
    [job] = _jobs()
    assert _Runner(get_settings()).claim(job["id"]) is not None
    with get_engine(pg_dsn()).begin() as conn:  # the worker is lost
        conn.execute(text("UPDATE jobs SET lease_expires_at = now() - interval '1 second' WHERE id = :id"), {"id": job["id"]})
    recover(pg_dsn())
    manifest = _run(env, run_id)
    assert (manifest.status.value, manifest.error) == ("failed", "interrupted")


def test_a_choice_answers_at_once_and_its_job_re_derives_the_cell(client, env):  # AC-21
    d1_id = tb.conflict(client)
    derive(tb.as_user(client, A_ANALYST))
    started = time.monotonic()
    res = tb.as_user(client, A_ANALYST).post(f"{CELL}/choices", json={"fact": "price", "value_id": d1_id, "reason": "newer data"})
    assert res.status_code == 201 and time.monotonic() - started < 2
    out = res.json()
    assert set(out) == {"id", "run_id"} and _run(env, out["run_id"]).status.value in ("pending", "running")
    assert tb.as_user(client, A_ANALYST).get(CELL).json()["latest_result"]["rating"] == "conflict"
    run_derivations()
    assert _run(env, out["run_id"]).status.value == "completed"
    latest = tb.as_user(client, A_ANALYST).get(CELL).json()["latest_result"]
    assert (latest["run_id"], latest["rating"]) == (out["run_id"], "H")
