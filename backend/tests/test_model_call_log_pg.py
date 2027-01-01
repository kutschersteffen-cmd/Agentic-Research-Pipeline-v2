"""Spec model-call-log: every call of a client the factory builds is one row of `model_calls`, with its step, job and person;
only that person reads the text of a call outside an Argus run."""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import zipfile
from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from alembic import command
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import create_engine, pool, select, text
from sqlalchemy.exc import IntegrityError, OperationalError

from arp.api.auth import Principal, current_user
from arp.api.main import app
from arp.config import get_settings
from arp.core.errors import NotConfigured
from arp.db import trace_store
from arp.db.audit_package import run_package
from arp.db.migrations import alembic_config
from arp.db.models import ObservationCall
from arp.db.session import transaction
from arp.db.trace_models import ModelCall
from arp.job_runtime import jobs as jobs_module
from arp.job_runtime import run_trace
from arp.job_runtime.jobs import JobKind, enqueue, run_now
from arp.job_runtime.step_tally import on_company
from arp.llm.batching_client import BatchingLLMClient
from arp.llm.factory import batch_settings, build_llm_client
from arp.llm.fallback_client import FallbackLLMClient
from arp.orchestration.plan_executor import Step
from arp.orchestration.plan_store import PlanStore
from arp.orchestration.plan_worker import enqueue_plan
from arp.platform import call_log
from arp.platform.trace import get_trace_recorder, register_trace_recorder
from arp.run_review.facts import stage_costs
from arp.runtime.job_kinds import register_job_kinds
from arp.schemas.common import RunManifest
from tests import test_transition_alignment_plan_extraction as plans
from tests.test_audit_package import seeded  # noqa: F401  (fixture)
from tests.test_demo_pack_pg import _database, _settings, demo_pack
from tests.test_llm_gemini_fallback import call as ask
from tests.test_llm_gemini_fallback import credit_error, fakes  # noqa: F401  (fixture)
from tests.test_llm_gemini_fallback import settings as llm_settings
from tests.test_plan_worker_pg import _running
from tests.transition_alignment_helpers import ta_dirs  # noqa: F401  (fixture)

STEP = "tests.test_llm_gemini_fallback.Answer"
GOOGLE_KEY = "AIza" + "x" * 35  # gitleaks:allow


@pytest.fixture(autouse=True)
def recorder():
    before = get_trace_recorder()
    register_trace_recorder(trace_store.PostgresTraceRecorder())
    yield get_trace_recorder()
    register_trace_recorder(before)


def _rows() -> list[ModelCall]:
    with transaction() as s:
        rows = list(s.scalars(select(ModelCall).order_by(ModelCall.call_id)))
        s.expunge_all()
        return rows


def _insert(**over) -> int:
    with transaction() as s:
        row = ModelCall(**{"field_ids": [], "step": "x.Y", "system": "s", "prompt": "p", "answer": {"value": 1}, **over})
        s.add(row)
        s.flush()
        return row.call_id


def _as(user_id: str, role: str) -> TestClient:
    app.dependency_overrides[current_user] = lambda: Principal(user_id=user_id, name=user_id, role=role)
    return TestClient(app)


# --- what is stored ---


async def test_a_call_is_one_row_and_its_usage_names_no_call(pg, tmp_path, fakes):  # noqa: F811
    client = build_llm_client(llm_settings(tmp_path))
    assert isinstance(client, FallbackLLMClient)
    _, usage = await ask(client)
    (row,) = _rows()
    assert (row.step, row.model, row.prompt, row.answer, row.error) == (STEP, "claude-sonnet-5-5", "p", {"value": 1}, None)
    assert (row.run_id, row.attempt_no, row.company_key, row.stage, row.role, row.field_ids) == (None, None, None, None, None, [])
    assert (row.job_id, row.asked_by, usage.call_ids) == (None, None, [])


async def test_a_failed_call_stores_the_start_of_its_error_and_raises_it(pg, tmp_path, fakes):  # noqa: F811  AC-20
    fakes.ant_error = ValueError("e" * 600)
    with pytest.raises(ValueError, match="^e{600}$"):
        await ask(build_llm_client(llm_settings(tmp_path)))
    (row,) = _rows()
    assert (row.answer, row.error) == (None, "e" * 500)


async def test_a_failed_write_gives_the_answer_and_keeps_the_prompt_out_of_the_log(pg, tmp_path, fakes, recorder, monkeypatch, caplog):  # noqa: F811  AC-21
    def away(call):
        raise OperationalError("INSERT INTO model_calls", {"prompt": call.prompt, "answer": call.answer}, Exception("gone"))

    monkeypatch.setattr(recorder, "record_call", away)
    client = build_llm_client(llm_settings(tmp_path))
    answer, _ = await client.complete_structured(system="s", prompt="secret question", output_model=_answer_type())
    assert answer.value == 1
    (said,) = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert said.getMessage() == f"could not store a model call of step {STEP}: OperationalError" and said.exc_info is None


async def test_a_database_that_hangs_does_not_hold_up_the_answer(pg, tmp_path, fakes, recorder, monkeypatch, caplog):  # noqa: F811
    hang = threading.Event()
    monkeypatch.setattr(recorder, "record_call", lambda call: hang.wait(20))
    monkeypatch.setattr(call_log, "MAX_STORE_SECONDS", 0.05)
    try:
        answer, _ = await asyncio.wait_for(ask(build_llm_client(llm_settings(tmp_path))), 10)
    finally:
        hang.set()
    assert answer.value == 1 and f"could not store a model call of step {STEP}: TimeoutError" in caplog.text


def _answer_type() -> type[BaseModel]:
    from tests.test_llm_gemini_fallback import Answer

    return Answer


async def test_without_a_database_nothing_is_said(tmp_path, fakes, monkeypatch, caplog):  # noqa: F811  AC-22
    monkeypatch.setenv("ARP_POSTGRES_DSN", "")
    get_settings.cache_clear()
    try:
        with pytest.raises(NotConfigured), transaction():
            pass
        answer, _ = await ask(build_llm_client(llm_settings(tmp_path)))
    finally:
        get_settings.cache_clear()
    assert answer.value == 1 and not caplog.records


async def test_a_key_in_the_prompt_is_masked(pg, tmp_path, fakes):  # noqa: F811  AC-23
    await build_llm_client(llm_settings(tmp_path)).complete_structured(system="s", prompt=f"use {GOOGLE_KEY} now", output_model=_answer_type())
    assert _rows()[0].prompt == "use *** now"


def test_calls_outside_runs_are_deleted_after_the_retention(pg):  # AC-24
    now = datetime.now(UTC)
    _insert(created_at=now - timedelta(days=366))
    young = _insert(created_at=now - timedelta(days=364))
    assert trace_store.delete_expired_calls(365) == 1
    assert [r.call_id for r in _rows()] == [young]


async def test_a_call_gemini_answers_for_claude_is_one_row(pg, tmp_path, fakes):  # noqa: F811  AC-25
    fakes.ant_error = credit_error()
    await ask(build_llm_client(llm_settings(tmp_path)))
    (row,) = _rows()
    assert (row.fallback_from, row.provider, row.error) == ("claude-sonnet-5-5", "google", None)


async def test_a_call_of_a_batch_client_is_one_row(pg, tmp_path, fakes):  # noqa: F811  AC-26
    client = build_llm_client(batch_settings(llm_settings(tmp_path, gemini_key=None), True))
    assert isinstance(client, BatchingLLMClient)
    await ask(client)
    assert len(_rows()) == 1


async def test_the_run_trace_and_the_client_store_a_run_call_once(run_store, tmp_path, fakes):  # noqa: F811
    run_store.save_manifest(RunManifest(run_id="r1", run_type="extraction", created_at=datetime.now(UTC).isoformat()))
    client = run_trace.recording(build_llm_client(llm_settings(tmp_path)), "extractor", "m")
    with run_trace.attempt(run_store, "r1"), on_company("c1"):
        async with run_trace.field_scope(["f1"]):
            await ask(client)
        await ask(client)  # outside a field: the run trace leaves it out, so the client stores it
    assert [(r.run_id, r.role, r.step) for r in _rows()] == [("r1", "extractor", STEP), (None, None, STEP)]


# --- whose call it is ---


@pytest.fixture
def kinds(monkeypatch, tmp_path, fakes):  # noqa: F811
    """`log_child` asks the model; `log_parent` queues a child and then asks."""
    monkeypatch.setattr(jobs_module, "_KINDS", dict(jobs_module._KINDS))

    async def child(_params):
        await ask(build_llm_client(llm_settings(tmp_path)))

    async def parent(params):
        enqueue(get_settings().postgres_dsn, "log_child", {})
        await child(params)

    jobs_module.register_kind(JobKind("log_child", child))
    jobs_module.register_kind(JobKind("log_parent", parent))


def _jobs(pg) -> list[tuple]:
    with transaction() as s:
        return [tuple(r) for r in s.execute(text("SELECT id, kind, asked_by FROM jobs ORDER BY id"))]


def _queue_as(user_id: str, pg, kind: str) -> int:
    """What a request of that person does."""
    async def request() -> int:
        call_log.note_person(user_id)
        return enqueue(pg, kind, {})

    return asyncio.run(request())


def test_a_job_and_the_job_it_queues_keep_the_person(pg, kinds):  # AC-27
    first = _queue_as("ana", pg, "log_parent")
    asyncio.run(run_now(get_settings(), [first]))
    asyncio.run(run_now(get_settings(), [second := _jobs(pg)[1][0]]))
    assert _jobs(pg) == [(first, "log_parent", "ana"), (second, "log_child", "ana")]
    assert [(r.job_id, r.asked_by) for r in _rows()] == [(first, "ana"), (second, "ana")]


def test_a_job_of_a_clock_has_no_person_also_after_a_job_of_somebody(pg, kinds):  # AC-29
    async def worker():
        await run_now(get_settings(), [first])
        call_log.note_person("ana")  # also when the context that starts the job knows somebody
        await run_now(get_settings(), [second])

    first, second = _queue_as("ana", pg, "log_child"), enqueue(pg, "log_child", {})
    asyncio.run(worker())
    assert [(r.job_id, r.asked_by) for r in _rows()] == [(first, "ana"), (second, None)]


def test_the_steps_of_a_plan_keep_the_person(pg, kinds, tmp_path, monkeypatch):  # AC-28
    register_job_kinds()

    def report(_launch_key, **_):
        asyncio.run(ask(build_llm_client(llm_settings(tmp_path))))
        return "report"

    def run(_launch_key, **_):
        asyncio.run(run_now(get_settings(), [enqueue(pg, "log_child", {})]))
        return "run"

    def finish(result_id, **_):
        return {"id": result_id, "run_id": result_id, "companies": [], "gate": False}

    store = PlanStore(pg)
    plan_id = _running(store)
    steps = {"universe_build": Step(run, finish), "extraction": Step(run, finish)} | {"report_render": Step(report, finish)}
    monkeypatch.setattr("arp.orchestration.plan_worker.build_runtime", lambda _settings: (steps, lambda _c: True))

    async def request() -> int:
        call_log.note_person("ana")
        return enqueue_plan(store, plan_id)

    asyncio.run(run_now(get_settings(), [asyncio.run(request())]))
    assert store.get(plan_id)["status"] == "done"
    queued = _jobs(pg)
    assert {kind for _, kind, _ in queued} == {"plan_run", "log_child"} and {who for *_, who in queued} == {"ana"}
    assert {r.job_id for r in _rows()} == {job_id for job_id, *_ in queued} and {r.asked_by for r in _rows()} == {"ana"}


# --- who reads it ---


def test_a_request_is_made_by_the_signed_in_person(pg, monkeypatch):
    seen = []
    monkeypatch.setattr(trace_store, "step_totals", lambda *_: seen.append(call_log.asked_by()) or [])
    monkeypatch.setenv("ARP_AUTH_MODE", "dev")
    get_settings.cache_clear()
    app.dependency_overrides.clear()  # the real sign-in, not the tests' approver
    with TestClient(app, client=("127.0.0.1", 1)) as client:
        assert client.get("/api/model-calls/steps").status_code == 200
    assert seen == [get_settings().dev_user]


@pytest.mark.parametrize(("asked_by", "reader", "role", "redacted"), [
    ("ana", "ana", "analyst", False), ("ana", "ana", "viewer", False), ("ana", "ben", "approver", True), (None, "ben", "approver", True)])
def test_only_the_person_who_asked_reads_the_text(pg, asked_by, reader, role, redacted):
    call_id = _insert(asked_by=asked_by, error="no answer to p")
    body = _as(reader, role).get(f"/api/model-calls/{call_id}").json()
    assert body["redacted"] is redacted and body["step"] == "x.Y" and "asked_by" not in body
    texts = (body["system"], body["prompt"], body["answer"], body["error"])
    assert texts == ((None,) * 4 if redacted else ("s", "p", {"value": 1}, "no answer to p"))


def test_the_list_says_which_calls_are_mine_and_nothing_private(pg, run_store):
    older, newer = _insert(asked_by="ben", error="p failed"), _insert(asked_by="ana")
    run_store.save_manifest(RunManifest(run_id="r1", run_type="extraction", created_at=datetime.now(UTC).isoformat()))
    _insert(run_id="r1", attempt_no=1, company_key="c", stage="extract", role="extractor")
    found = _as("ana", "viewer").get("/api/model-calls").json()
    assert [(c["call_id"], c["mine"], c["failed"]) for c in found] == [(newer, True, False), (older, False, True)]
    assert not {"asked_by", "system", "prompt", "answer", "error"} & set(found[0])
    assert len(_as("ana", "viewer").get("/api/model-calls", params={"limit": 1}).json()) == 1


def test_the_totals_of_each_step(pg, run_store):
    run_store.save_manifest(RunManifest(run_id="r1", run_type="extraction", created_at=datetime.now(UTC).isoformat()))
    old = datetime.now(UTC) - timedelta(days=40)
    _insert(run_id="r1", attempt_no=1, company_key="c", stage="extract", role="extractor", step=None, created_at=old)
    for cost, error in ((0.1, None), (0.2, None), (None, "bad")):
        _insert(cost_usd=cost, error=error, input_tokens=10, output_tokens=2)
    client = _as("ana", "viewer")
    (own,) = client.get("/api/model-calls/steps").json()
    assert own.pop("last_at") and own == {"step": "x.Y", "calls": 3, "failed": 1, "input_tokens": 30, "output_tokens": 6, "cost_usd": 0.3}
    both = client.get("/api/model-calls/steps", params={"days": 60}).json()
    assert [(s["step"], s["cost_usd"]) for s in both] == [("x.Y", 0.3), ("extractor", None)]
    assert client.get("/api/model-calls/steps", params={"days": 0}).status_code == 422


# --- what an own call leaves alone ---


@pytest.mark.usefixtures("pg", "ta_dirs", "reads_passages")
async def test_no_stored_value_points_to_a_call_outside_the_run(tmp_path, fake_llm):  # AC-30
    await plans._record(tmp_path, lambda script: call_log.logged(fake_llm(script), "m"), plans._script(plans._plan(plans._a1())))
    with transaction() as s:
        linked = set(s.scalars(select(ObservationCall.call_id)))
    assert linked and linked <= {r.call_id for r in _rows() if r.run_id}


def test_a_runs_cost_and_audit_package_leave_an_own_call_out(pg, seeded, tmp_path):  # noqa: F811  AC-36, AC-37
    def seen():
        with transaction() as s:
            package = zipfile.ZipFile(BytesIO(run_package(s, "run_a", Principal(user_id="a", name="Ann", role="analyst"))))
            return stage_costs(pg, "run_a"), json.loads(package.read("package.json"))["model_calls"]

    before = seen()
    _insert(cost_usd=5, job_id=1)
    assert seen() == before


# --- the demo package and the migration ---

RUN_ROW = ("INSERT INTO runs (run_id, run_type, status) VALUES ('r1', 'extraction', 'completed')")


def _call_sql(columns: str, values: str) -> str:
    return f"INSERT INTO model_calls (field_ids, system, prompt, {columns}) VALUES ('[]', 'query_company_graph', 'a\tb', {values})"


RUN_CALL = ("run_id, attempt_no, company_key, stage, role", "'r1', 1, 'c', 'extract', 'extractor'")


def test_a_package_leaves_the_calls_outside_runs_out(tmp_path, monkeypatch):  # AC-31
    with _database("head") as dsn, _database(None) as target:
        demo_pack._psql(dsn, RUN_ROW)
        demo_pack._psql(dsn, _call_sql(*RUN_CALL).replace("query_company_graph", "s"))
        demo_pack._psql(dsn, _call_sql("step", "'x.Y'"))
        pack = tmp_path / "pack.tar.gz"
        assert demo_pack.export(_settings(dsn, tmp_path / "a"), pack) == 0
        monkeypatch.setenv("ARP_POSTGRES_DSN", target)
        get_settings.cache_clear()
        demo_pack.import_pack(_settings(target, tmp_path / "b"), pack)  # 1: this small database has none of the rows a demo needs
        assert demo_pack._psql(target, "SELECT run_id, prompt FROM model_calls") == "r1|a\tb"
    get_settings.cache_clear()


def test_the_revision_keeps_the_stored_calls_and_runs_twice():  # AC-32, AC-33, AC-34
    with _database("0057_company_logos") as dsn:
        demo_pack._psql(dsn, RUN_ROW)
        demo_pack._psql(dsn, _call_sql(*RUN_CALL))
        stored = demo_pack._psql(dsn, "SELECT * FROM model_calls")
        for _ in range(2):
            command.upgrade(alembic_config(dsn), "0058_model_call_log")
            assert demo_pack._psql(dsn, "SELECT * FROM model_calls") == stored + "|||"  # step, job_id and asked_by are null
            command.stamp(alembic_config(dsn), "0057_company_logos")
        engine = create_engine(dsn, poolclass=pool.NullPool)
        with pytest.raises(IntegrityError, match="ck_model_calls_run"), engine.begin() as conn:
            conn.execute(text(_call_sql("run_id, attempt_no, company_key, stage", "'r1', 1, 'c', 'extract'")))
