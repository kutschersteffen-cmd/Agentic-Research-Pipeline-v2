import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from typer.testing import CliRunner

import arp.research.pipeline as research_pipeline
from arp.api.auth import current_user
from arp.api.deps import get_run_store, settings_dep
from arp.api.main import app
from arp.cli.extraction import extract_app
from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.db.session import transaction
from arp.discovery.identity_pipeline import create_identity_run
from arp.ingestion.registry import DocumentSourceRegistry
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import RunBusy, enqueue_run, run_lease
from arp.llm.batching_client import BatchingLLMClient
from arp.orchestration.resume import NotResumable, resume_run
from arp.platform.llm.base import LLMUsage
from arp.research.pipeline import CompanyMatchesResult, create_theme_run
from arp.research.taxonomy_schema import build_taxonomy_schema
from arp.schemas.common import CompanyRef, JobStatus
from arp.schemas.taxonomy import DerivationMethod
from arp.schemas.thematic import ActivityDefinition, ThemeDefinition
from arp.storage.run_store import RunStore
from arp.storage.taxonomy_store import TaxonomyStore
from tests.job_helpers import jobs, run_queued
from tests.postgres_helpers import forget_companies, pg_dsn
from tests.taxonomy_schema_helpers import registered_schema

COMPANIES = [CompanyRef(company_id=f"c{i}", name=f"Co {i}") for i in range(1, 7)]
LLM = object()  # never called: the fake assessor stands in for every LLM step
THEME = ThemeDefinition(name="T", description="")


def _settings(tmp_path) -> Settings:
    return Settings(anthropic_api_key="unused", gemini_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache")


def _theme_run(companies, settings, store) -> str:
    return create_theme_run(THEME, companies, settings, store, extraction_schema=registered_schema())


class FakeAssessor:
    """Stands in for the theme pipeline's _match_company: records each call; once
    `block_after` companies have returned, every further call waits on `release`."""

    def __init__(self, block_after: int | None = None) -> None:
        self.calls: list[str] = []
        self.returned = 0
        self.block_after = block_after
        self.release = asyncio.Event()

    async def __call__(self, company, theme, *, registry, llm, verifier_llm=None, settings, **_kwargs):
        self.calls.append(company.company_id)
        if self.block_after is not None and self.returned >= self.block_after:
            await self.release.wait()
        self.returned += 1
        # A model-chosen sector code: one review item per company.
        return CompanyMatchesResult([], LLMUsage(), 0.0, isic_code="X", isic_from_model=True)


@pytest.fixture
def fake(monkeypatch):
    assessor = FakeAssessor()
    monkeypatch.setattr(research_pipeline, "_match_company", assessor)
    return assessor


def _resume(run_id, settings, store, **kwargs):
    return resume_run(
        run_id, settings=settings, run_store=store, registry=DocumentSourceRegistry([]), llm=LLM, verifier_llm=LLM, **kwargs
    )


async def test_killed_worker_resumes_without_repeats(tmp_path, fake, pg):
    settings = _settings(tmp_path)
    store = RunStore(pg, settings.runs_dir)
    run_id = _theme_run(COMPANIES, settings, store)
    fake.block_after = 3

    task = asyncio.create_task(
        research_pipeline.execute_theme_run(
            run_id, THEME, COMPANIES, llm=LLM, verifier_llm=LLM, registry=DocumentSourceRegistry([]), settings=settings, run_store=store
        )
    )
    while len(store.read_results(run_id)) < 3:
        await asyncio.sleep(0.01)
    task.cancel()  # the kill
    with pytest.raises(asyncio.CancelledError):
        await task
    done_before = {r["_key"] for r in store.read_results(run_id)}
    fake.release.set()

    assert await _resume(run_id, settings, store) == run_id

    ids = [r["_key"] for r in store.read_results(run_id)]
    assert sorted(ids) == sorted(c.company_id for c in COMPANIES)
    assert all(fake.calls.count(cid) == 1 for cid in done_before)
    manifest = store.load_manifest(run_id)
    assert manifest.completed_count == 6 and manifest.status == JobStatus.COMPLETED
    keys = [r["item_key"] for r in store.read_review_queue(run_id)]
    assert len(keys) == len(set(keys)) == 6
    assert manifest.review_count == 6


async def test_resume_refuses_completed_run(tmp_path, fake, pg):
    settings = _settings(tmp_path)
    store = RunStore(pg, settings.runs_dir)
    run_id = _theme_run(COMPANIES[:1], settings, store)
    store.append_result(run_id, {"_key": "c1"})  # every company reached
    JobManager(store).finish_run(run_id)
    before = store.load_manifest(run_id)
    with pytest.raises(NotResumable, match="already completed"):
        await _resume(run_id, settings, store)
    assert store.load_manifest(run_id) == before


@pytest.mark.parametrize("run_type", ["voting", "calibration", "emerging_themes"])
async def test_resume_refuses_non_resumable_types(tmp_path, run_type, pg):
    settings = _settings(tmp_path)
    store = RunStore(pg, settings.runs_dir)
    run_id = JobManager(store).create_run(run_type, {}, 1, companies=COMPANIES[:1]).run_id
    with pytest.raises(NotResumable, match="not resumable"):
        await _resume(run_id, settings, store)


async def test_resume_refuses_unknown_run(tmp_path, pg):
    settings = _settings(tmp_path)
    with pytest.raises(NotResumable, match="Unknown run_id"):
        await _resume("nope", settings, RunStore(pg, settings.runs_dir))


async def test_resume_refuses_run_without_inputs(tmp_path, pg):
    settings = _settings(tmp_path)
    store = RunStore(pg, settings.runs_dir)
    run_id = create_identity_run(COMPANIES[:1], store)
    forget_companies(store, run_id)  # a run from before stored inputs
    with pytest.raises(NotResumable, match="run has no stored inputs"):
        await _resume(run_id, settings, store)


async def test_resume_theme_falls_back_to_companies_json(tmp_path, monkeypatch, pg):
    settings = _settings(tmp_path)
    store = RunStore(pg, settings.runs_dir)
    activity = ActivityDefinition(name="EV", in_scope_description="EVs.", out_of_scope_description="ICE.")
    theme = ThemeDefinition(name="Electrification", description="", activities=[activity])
    run_id = create_theme_run(theme, COMPANIES[:2], settings, store, extraction_schema=registered_schema(*theme.activities))  # universe_path=None
    seen = []

    async def _capture(run_id, theme, companies, **_kwargs):
        seen.extend(c.company_id for c in companies)
        return run_id

    monkeypatch.setattr(research_pipeline, "execute_theme_run", _capture)
    await _resume(run_id, settings, store)
    assert seen == ["c1", "c2"]


async def test_resume_theme_prefers_companies_json(tmp_path, monkeypatch, pg):
    settings = _settings(tmp_path)
    store = RunStore(pg, settings.runs_dir)
    activity = ActivityDefinition(name="EV", in_scope_description="EVs.", out_of_scope_description="ICE.")
    theme = ThemeDefinition(name="Electrification", description="", activities=[activity])
    universe = tmp_path / "universe.json"  # edited since the run started
    universe.write_text(json.dumps([{"company_id": "c9", "name": "Co 9"}]))
    run_id = create_theme_run(theme, COMPANIES[:2], settings, store, universe_path=str(universe), extraction_schema=registered_schema(*theme.activities))
    seen = []

    async def _capture(run_id, theme, companies, **_kwargs):
        seen.extend(c.company_id for c in companies)
        return run_id

    monkeypatch.setattr(research_pipeline, "execute_theme_run", _capture)
    await _resume(run_id, settings, store)
    assert seen == ["c1", "c2"]


def test_a_busy_run_takes_no_second_job_and_keeps_its_cancel_request(tmp_path, pg):
    settings = _settings(tmp_path)
    store = RunStore(pg, settings.runs_dir)
    activity = ActivityDefinition(name="EV", in_scope_description="EVs.", out_of_scope_description="ICE.")
    theme = ThemeDefinition(name="Electrification", description="", activities=[activity])
    run_id = create_theme_run(theme, COMPANIES[:2], settings, store, extraction_schema=registered_schema(*theme.activities))
    JobManager(store).request_cancel(run_id)
    enqueue_run(store, run_id, settings)  # a live job
    with pytest.raises(RunBusy):
        enqueue_run(store, run_id, settings, mode="resume")
    assert store.load_manifest(run_id).cancel_requested is True


async def test_resume_resets_failed_and_retries(tmp_path, fake, pg):
    settings = _settings(tmp_path)
    store = RunStore(pg, settings.runs_dir)
    run_id = _theme_run(COMPANIES[:2], settings, store)
    store.append_error(run_id, {"key": "c1", "error": "boom"})
    # review_delta with no review_queue row, as discovery records it: resume keeps it.
    JobManager(store).record_progress(run_id, failed_delta=1, review_delta=1, usage=LLMUsage(input_tokens=7), cost_delta_usd=0.5)
    JobManager(store).finish_run(run_id)
    assert store.load_manifest(run_id).status == JobStatus.PARTIALLY_COMPLETED

    await _resume(run_id, settings, store)
    manifest = store.load_manifest(run_id)
    assert manifest.failed_count == 0 and manifest.completed_count == 2
    assert manifest.review_count == 3  # the kept 1 plus the 2 new review items
    assert manifest.status == JobStatus.COMPLETED
    assert manifest.input_tokens == 7 and manifest.estimated_cost_usd == 0.5  # spent money is kept


def _execute(run_id, settings, store):
    return research_pipeline.execute_theme_run(
        run_id, THEME, COMPANIES, llm=LLM, verifier_llm=LLM, registry=DocumentSourceRegistry([]), settings=settings, run_store=store
    )


async def test_a_running_job_holds_the_run(tmp_path, fake, pg, monkeypatch):
    """A run executed by its job (CLI, scheduler, plan step, API) refuses a second job or a resume while it runs."""
    from arp.job_runtime.jobs import run_now

    monkeypatch.setenv("ARP_ANTHROPIC_API_KEY", "unused")
    monkeypatch.setenv("ARP_GEMINI_API_KEY", "unused")  # keys are never stored in a job: the worker uses its own
    settings = _settings(tmp_path)
    store = RunStore(pg, settings.runs_dir)
    run_id = _theme_run(COMPANIES, settings, store)
    fake.block_after = 1
    job_id = enqueue_run(store, run_id, settings)
    task = asyncio.create_task(run_now(settings, [job_id]))
    while not fake.calls:
        await asyncio.sleep(0.01)
    with pytest.raises(RunBusy):
        enqueue_run(store, run_id, settings)
    with pytest.raises(RunBusy):
        enqueue_run(store, run_id, settings, mode="resume")
    fake.release.set()
    await task
    assert all(fake.calls.count(c.company_id) == 1 for c in COMPANIES)
    assert store.load_manifest(run_id).status == JobStatus.COMPLETED


@pytest.fixture
def api(tmp_path, pg):
    settings = _settings(tmp_path)
    store = RunStore(pg, settings.runs_dir)
    app.dependency_overrides[get_run_store] = lambda: store
    app.dependency_overrides[settings_dep] = lambda: settings
    yield settings, store
    for dep in (get_run_store, settings_dep):
        app.dependency_overrides.pop(dep, None)


async def test_resume_busy_run_refused(tmp_path, fake, api):
    settings, store = api
    run_id = _theme_run(COMPANIES[:1], settings, store)
    enqueue_run(store, run_id, settings)  # the run's job is queued or running
    res = TestClient(app).post(f"/api/runs/{run_id}/resume")
    assert res.status_code == 409
    assert res.json()["detail"] == f"Run {run_id} already has a worker"
    assert TestClient(app).post("/api/runs/nope/resume").status_code == 404
    store.append_result(run_id, {"_key": "c1"})  # every company reached
    JobManager(store).finish_run(run_id)
    assert TestClient(app).post(f"/api/runs/{run_id}/resume").status_code == 400


def test_resume_endpoint_requires_analyst(tmp_path, api):
    settings, store = api
    users = tmp_path / "users.json"
    users.write_text(json.dumps({"users": [{"token": "tv", "user_id": "u_v", "name": "V", "role": "viewer"}]}))
    app.dependency_overrides[settings_dep] = lambda: settings.model_copy(update={"auth_mode": "local", "users_file": users})
    # Real sign-in; the router-level authorize stays overridden, so the 403
    # can only come from the endpoint's own require_role("analyst").
    app.dependency_overrides.pop(current_user, None)
    run_id = _theme_run(COMPANIES[:1], settings, store)
    res = TestClient(app).post(f"/api/runs/{run_id}/resume", headers={"Authorization": "Bearer tv"})
    assert res.status_code == 403


def test_cli_extract_run_resumes(tmp_path, fake, monkeypatch, pg):
    import arp.cli.extraction as cli
    import arp.orchestration.resume as resume

    settings = _settings(tmp_path)
    store = RunStore(pg, settings.runs_dir)
    run_id = _theme_run(COMPANIES[:2], settings, store)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    monkeypatch.setattr(cli, "_run_store", lambda: store)
    monkeypatch.setattr(resume, "build_llm_client", lambda s: LLM)
    monkeypatch.setattr(resume, "build_verifier_llm_client", lambda s: LLM)

    res = CliRunner().invoke(extract_app, ["run", "--run-id", run_id])
    assert res.exit_code == 0, res.output
    assert store.load_manifest(run_id).status == JobStatus.COMPLETED

    res = CliRunner().invoke(extract_app, ["run", "--run-id", run_id])
    assert res.exit_code == 1 and "already completed" in res.output


def test_resume_endpoint_queues_a_job_that_finishes_the_run(tmp_path, fake, api, pg, monkeypatch):
    monkeypatch.setenv("ARP_ANTHROPIC_API_KEY", "unused")
    monkeypatch.setenv("ARP_GEMINI_API_KEY", "unused")  # the job builds its clients from the worker's own key
    settings, store = api
    run_id = _theme_run(COMPANIES[:2], settings, store)
    with TestClient(app) as client:
        res = client.post(f"/api/runs/{run_id}/resume")
    assert res.json() == {"run_id": run_id, "status": "resumed"}
    [queued] = jobs(pg)
    assert (queued["kind"], queued["status"], queued["run_id"], queued["params"]["mode"]) == ("run", "queued", run_id, "resume")
    assert store.load_manifest(run_id).status != JobStatus.COMPLETED  # nothing ran in the request
    [done] = run_queued(pg)
    assert done["status"] == "done"
    assert store.load_manifest(run_id).status == JobStatus.COMPLETED


async def test_resume_keeps_batch_mode(tmp_path, monkeypatch, pg):
    from arp.llm.batching_client import BatchingLLMClient

    settings = Settings(
        anthropic_api_key="unused",
        llm_model="claude-sonnet-5-5",
        llm_verifier_model="claude-opus-5-5",
        runs_dir=tmp_path / "runs",
        cache_dir=tmp_path / "cache",
    )
    store = RunStore(pg, settings.runs_dir)
    run_id = _theme_run(COMPANIES[:1], settings, store)
    JobManager(store)._update(run_id, lambda m: m.params.__setitem__("batch", True))
    seen = {}

    async def _execute(run_id, theme, companies, *, llm, verifier_llm, settings, **_kwargs):
        seen.update(llm=llm, verifier_llm=verifier_llm, settings=settings)
        return run_id

    monkeypatch.setattr(research_pipeline, "execute_theme_run", _execute)
    await resume_run(run_id, settings=settings, run_store=store, registry=DocumentSourceRegistry([]))
    assert isinstance(seen["llm"], BatchingLLMClient) and isinstance(seen["verifier_llm"], BatchingLLMClient)
    assert seen["settings"].llm_batch is True


def test_cli_theme_resume_keeps_batch_mode(tmp_path, monkeypatch, pg):
    """`theme resume` hands resume_run pre-built real-time clients; a batch run must still resume in batch mode."""
    import arp.cli.theme as cli_theme
    from arp.llm.batching_client import BatchingLLMClient

    settings = Settings(
        anthropic_api_key="unused",
        llm_model="claude-sonnet-5-5",
        llm_verifier_model="claude-opus-5-5",
        runs_dir=tmp_path / "runs",
        cache_dir=tmp_path / "cache",
    )
    store = RunStore(pg, settings.runs_dir)
    activity = ActivityDefinition(name="EV", in_scope_description="EVs.", out_of_scope_description="ICE.")
    run_id = create_theme_run(
        ThemeDefinition(name="E", description="", activities=[activity]), COMPANIES[:1], settings, store,
        extraction_schema=registered_schema(activity),
    )
    JobManager(store)._update(run_id, lambda m: m.params.__setitem__("batch", True))
    seen = {}

    async def _capture(run_id, theme, companies, *, llm, verifier_llm, settings, **_kwargs):
        seen.update(llm=llm, verifier_llm=verifier_llm, settings=settings)
        return run_id

    monkeypatch.setattr(research_pipeline, "execute_theme_run", _capture)
    monkeypatch.setattr(cli_theme, "get_settings", lambda: settings)
    monkeypatch.setattr(cli_theme, "_run_store", lambda: store)
    monkeypatch.setenv("ARP_ANTHROPIC_API_KEY", "unused")  # keys are never stored in a job: the worker uses its own
    monkeypatch.setenv("ARP_LLM_MODEL", "claude-sonnet-5-5")
    monkeypatch.setenv("ARP_LLM_VERIFIER_MODEL", "claude-opus-5-5")
    res = CliRunner().invoke(cli_theme.theme_app, ["resume", run_id])
    assert res.exit_code == 0, res.output
    assert isinstance(seen["llm"], BatchingLLMClient) and isinstance(seen["verifier_llm"], BatchingLLMClient)
    assert seen["settings"].llm_batch is True


def _theme_cli(tmp_path, monkeypatch, *extras):
    """Runs `arp theme run` once per `extras` list, with the theme execution faked (the run's job calls it in this
    process); returns what each call was given and the manifests' params."""
    import arp.cli.theme as cli_theme

    taxonomies = TaxonomyStore(tmp_path / "taxonomies")  # theme runs start from a ratified version with a released schema
    tax = taxonomies.create("T", ThemeDefinition(name="T", description=""), DerivationMethod.MANUAL)
    taxonomies.ratify(tax.taxonomy_id, 1, "own")
    registry = SchemaRegistry(pg_dsn())
    saved = registry.save(build_taxonomy_schema(taxonomies.get(tax.taxonomy_id)))
    registry.release(saved.schema_id, saved.version, released_by="own")
    monkeypatch.setattr(cli_theme, "_taxonomy_store", lambda: taxonomies)
    settings = Settings(
        anthropic_api_key="unused",
        llm_model="claude-sonnet-5-5",
        llm_verifier_model="claude-opus-5-5",
        runs_dir=tmp_path / "runs",
        cache_dir=tmp_path / "cache",
    )
    store = RunStore(pg_dsn(), settings.runs_dir)
    seen = []

    async def _capture(run_id, theme, companies, **kwargs):
        seen.append(kwargs)
        JobManager(store).finish_run(run_id)
        return run_id

    monkeypatch.setenv("ARP_ANTHROPIC_API_KEY", "unused")  # keys are never stored in a job: the worker uses its own
    monkeypatch.setenv("ARP_LLM_MODEL", "claude-sonnet-5-5")
    monkeypatch.setenv("ARP_LLM_VERIFIER_MODEL", "claude-opus-5-5")
    monkeypatch.setattr(research_pipeline, "execute_theme_run", _capture)
    monkeypatch.setattr(cli_theme, "get_settings", lambda: settings)
    monkeypatch.setattr(cli_theme, "_run_store", lambda: store)
    monkeypatch.setattr(cli_theme, "_engagement_store", lambda: None, raising=False)
    universe = tmp_path / "u.csv"
    universe.write_text("company_id,name\nAAA,Alpha Inc\n")
    for extra in extras:
        res = CliRunner().invoke(cli_theme.theme_app, ["run", "--taxonomy", tax.taxonomy_id, "--universe", str(universe), *extra])
        assert res.exit_code == 0, res.output
    return seen, [m.params for m in sorted(store.list_runs(), key=lambda m: m.created_at)]


def test_theme_cli_batch_flag(tmp_path, monkeypatch, pg):
    seen, params = _theme_cli(tmp_path, monkeypatch, [], ["--batch"])
    plain, batched = seen[0]["llm"], seen[1]["llm"]
    assert not isinstance(plain, BatchingLLMClient) and isinstance(batched, BatchingLLMClient)
    assert [p.get("batch") for p in params] == [None, True]


def test_theme_cli_rd_exposure_lets_the_resolver_ask_the_model(tmp_path, monkeypatch, pg):  # AC-68h
    seen, (params,) = _theme_cli(tmp_path, monkeypatch, ["--enable-rd-exposure"])
    assert params["resolver_extract"] is True
    assert seen[0]["rd_resolver"].extract_enabled is True


def _run(tmp_path, pg, n=1):
    settings = _settings(tmp_path)
    store = RunStore(pg, settings.runs_dir)
    return store, _theme_run(COMPANIES[:n], settings, store)


def _crash_in_job(store, run_id, monkeypatch, exc):
    """Runs a job body that raises `exc` the way a `run` job does (restored settings, run store, failure marking)."""
    from arp.runtime import job_handlers

    monkeypatch.setattr(job_handlers, "run_store_for", lambda settings: store)

    async def body(params, settings, run_store):
        raise exc

    asyncio.run(job_handlers._in_run({"_run_id": run_id, "settings": {}}, body))


def test_crash_inside_a_job_marks_the_run_failed(tmp_path, pg, monkeypatch):
    store, run_id = _run(tmp_path, pg)
    with pytest.raises(RuntimeError):
        _crash_in_job(store, run_id, monkeypatch, RuntimeError("boom"))
    manifest = store.load_manifest(run_id)
    assert (manifest.status, manifest.error) == (JobStatus.FAILED, "RuntimeError: boom")


def test_a_crash_marks_failed_once(tmp_path, pg, monkeypatch):
    store, run_id = _run(tmp_path, pg)
    calls = []
    finish = JobManager.finish_run
    monkeypatch.setattr(JobManager, "finish_run", lambda self, *a, **kw: calls.append(a) or finish(self, *a, **kw))
    with pytest.raises(RuntimeError):
        _crash_in_job(store, run_id, monkeypatch, RuntimeError("boom"))
    assert len(calls) == 1


def test_a_second_job_for_a_busy_run_and_cancellation_are_not_failures(tmp_path, pg, monkeypatch):
    store, run_id = _run(tmp_path, pg)
    before = store.load_manifest(run_id)
    enqueue_run(store, run_id, _settings(tmp_path))
    with pytest.raises(RunBusy):
        enqueue_run(store, run_id, _settings(tmp_path))
    with pytest.raises(asyncio.CancelledError):
        _crash_in_job(store, run_id, monkeypatch, asyncio.CancelledError())
    assert store.load_manifest(run_id).status == before.status == JobStatus.RUNNING


def test_finish_run_failure_keeps_the_original_error(tmp_path, pg, monkeypatch):
    store, run_id = _run(tmp_path, pg)

    def broken(self, *a, **kw):
        raise OSError("db down")

    monkeypatch.setattr(JobManager, "finish_run", broken)
    with pytest.raises(RuntimeError, match="boom"):
        _crash_in_job(store, run_id, monkeypatch, RuntimeError("boom"))


def test_completed_run_that_missed_companies_is_resumable(tmp_path, pg):
    from arp.orchestration.resume import check_resumable

    store, run_id = _run(tmp_path, pg, n=2)
    JobManager(store).record_progress(run_id, completed_delta=1)
    JobManager(store).finish_run(run_id)
    assert check_resumable(store, run_id).run_id == run_id


def test_completed_run_whose_rest_stopped_for_review_is_refused(tmp_path, pg):
    from arp.orchestration.resume import check_resumable

    store, run_id = _run(tmp_path, pg, n=2)
    store.append_result(run_id, {"_key": "c1"})
    store.append_error(run_id, {"key": "c2", "review": True})  # stopped for a person
    JobManager(store).finish_run(run_id)
    with pytest.raises(NotResumable, match="already completed"):
        check_resumable(store, run_id)


def test_resume_job_crash_marks_theme_run_failed(tmp_path, monkeypatch, api, pg):
    from arp.runtime import job_kinds

    monkeypatch.setenv("ARP_ANTHROPIC_API_KEY", "unused")
    monkeypatch.setenv("ARP_GEMINI_API_KEY", "unused")
    settings, store = api
    activity = ActivityDefinition(name="EV", in_scope_description="EVs.", out_of_scope_description="ICE.")
    run_id = create_theme_run(
        ThemeDefinition(name="E", description="", activities=[activity]), COMPANIES[:1], settings, store,
        extraction_schema=registered_schema(activity),
    )
    JobManager(store).finish_run(run_id, error="killed")

    async def boom(*_a, **_kw):
        raise RuntimeError("boom")

    monkeypatch.setattr(job_kinds, "resume_run", boom)
    with TestClient(app) as client:
        res = client.post(f"/api/runs/{run_id}/resume")
        assert res.json() == {"run_id": run_id, "status": "resumed"}
    [failed] = run_queued(pg)
    assert (failed["status"], failed["error"]) == ("failed", "RuntimeError: boom")
    manifest = store.load_manifest(run_id)
    assert (manifest.status, manifest.error) == (JobStatus.FAILED, "RuntimeError: boom")


def test_completed_run_with_every_stored_company_done_is_refused_whatever_the_counts(tmp_path, pg):
    """company_count counts refs save_companies may drop (duplicates, identity conflicts); the stored companies decide."""
    from arp.orchestration.resume import check_resumable

    store, run_id = _run(tmp_path, pg, n=2)
    for c in COMPANIES[:2]:
        store.append_result(run_id, {"_key": c.company_id, "company_id": c.company_id})
    JobManager(store).record_progress(run_id, completed_delta=1)  # counts under-report what was done
    JobManager(store).finish_run(run_id)
    with pytest.raises(NotResumable, match="already completed"):
        check_resumable(store, run_id)


def test_lease_leaves_no_worker_file(tmp_path, pg):
    store, run_id = _run(tmp_path, pg)
    with run_lease(store, run_id):
        pass
    assert not (store.runs_dir / run_id / ".worker").exists()


def test_lease_conflicts_per_run_and_is_released(tmp_path, pg):
    store = RunStore(pg, tmp_path / "runs")
    with run_lease(store, "r1"):
        with pytest.raises(RunBusy), run_lease(store, "r1"):
            pass
        with run_lease(store, "r2"):
            pass
    with run_lease(store, "r1"):
        pass
    with pytest.raises(RuntimeError), run_lease(store, "r1"):
        raise RuntimeError
    with run_lease(store, "r1"):
        pass


def test_lease_is_held_in_postgres(tmp_path, pg):
    from sqlalchemy import text

    from arp.db.session import transaction
    from arp.job_runtime.jobs import _LEASE_NS

    store, run_id = _run(tmp_path, pg)
    held = text("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND classid = :ns")
    with run_lease(store, run_id), transaction(pg) as s:
        assert s.scalar(held, {"ns": _LEASE_NS}) == 1


def test_lease_cycles_leak_no_connections(tmp_path, pg):
    from sqlalchemy import text

    from arp.db.session import transaction

    store, run_id = _run(tmp_path, pg)

    def connections():
        with transaction(pg) as s:
            return s.scalar(text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"))

    before = connections()
    for _ in range(50):
        with run_lease(store, run_id):
            pass
    assert connections() <= before


def test_dead_lease_connection_keeps_the_runs_outcome(tmp_path, pg):
    """The lease connection dropped mid-run (failover, idle NAT): the run's own result or error stands."""
    from sqlalchemy import text

    from arp.db.session import transaction
    from arp.job_runtime.jobs import _LEASE_NS

    store, run_id = _run(tmp_path, pg)

    def kill_lease():
        with transaction(pg) as s:
            s.execute(text("SELECT pg_terminate_backend(pid) FROM pg_locks WHERE locktype = 'advisory' AND classid = :ns"
                           " AND database = (SELECT oid FROM pg_database WHERE datname = current_database())"),
                      {"ns": _LEASE_NS})

    with run_lease(store, run_id):
        kill_lease()  # completes normally: no error
    with pytest.raises(ValueError, match="real"), run_lease(store, run_id):
        kill_lease()
        raise ValueError("real")
    with run_lease(store, run_id):  # and the lease is free again
        pass


async def test_a_plan_step_waits_for_a_crashed_workers_job_to_be_requeued_and_run(tmp_path, fake, pg, monkeypatch):  # AC-68
    """`run_as_job` on a run whose worker died returns only when the run has ended, not when the lease runs out."""
    from arp.job_runtime.jobs import run_as_job

    monkeypatch.setenv("ARP_ANTHROPIC_API_KEY", "unused")
    monkeypatch.setenv("ARP_GEMINI_API_KEY", "unused")
    settings = _settings(tmp_path)
    store = RunStore(pg, settings.runs_dir)
    run_id = _theme_run(COMPANIES[:2], settings, store)
    enqueue_run(store, run_id, settings)
    with transaction() as s:  # attempt 1 of 3 is held by a worker that is gone; its lease ends in 1 s
        s.execute(text("UPDATE jobs SET status = 'running', attempts = 1, lease_owner = 'dead', "
                       "lease_expires_at = now() + interval '1 second' WHERE run_id = :r"), {"r": run_id})
    await asyncio.wait_for(run_as_job(store, run_id, settings), timeout=60)
    assert store.load_manifest(run_id).status == JobStatus.COMPLETED
    assert [(j["status"], j["attempts"]) for j in jobs(pg)] == [("done", 2)]


async def test_a_running_plan_step_blocks_a_resume_and_keeps_its_attempt(tmp_path, fake, api, pg, monkeypatch):  # AC-68d, AC-68e
    from arp.db import trace_store
    from arp.job_runtime.jobs import run_as_job
    from arp.worker.trace_attempts import interrupt_dead_attempts

    monkeypatch.setenv("ARP_ANTHROPIC_API_KEY", "unused")
    monkeypatch.setenv("ARP_GEMINI_API_KEY", "unused")
    settings, store = api
    run_id = _theme_run(COMPANIES[:2], settings, store)
    trace_store.PostgresTraceRecorder().start_attempt(run_id)
    fake.block_after = 1
    task = asyncio.create_task(run_as_job(store, run_id, settings))
    while not fake.calls:
        await asyncio.sleep(0.01)
    assert interrupt_dead_attempts(store) == 0  # the run has a running job: its attempt stays `running`
    assert [j["status"] for j in jobs(pg, f"run_id = '{run_id}'")] == ["running"]
    res = await asyncio.to_thread(TestClient(app).post, f"/api/runs/{run_id}/resume")
    assert (res.status_code, res.json()["detail"]) == (409, f"Run {run_id} already has a worker")
    fake.release.set()
    await task
    assert store.load_manifest(run_id).status == JobStatus.COMPLETED


async def test_a_scheduled_discovery_run_holds_the_run_against_a_resume(tmp_path, api, pg, monkeypatch):  # AC-68f
    import arp.discovery.pipeline as discovery_pipeline
    import arp.discovery.scheduler as scheduler
    from arp.schemas.discovery import DiscoveryScheduleConfig
    from tests.schedule_store import FakeScheduleStore

    monkeypatch.setenv("ARP_ANTHROPIC_API_KEY", "unused")
    monkeypatch.setenv("ARP_GEMINI_API_KEY", "unused")
    settings, store = api
    release, started = asyncio.Event(), asyncio.Event()

    async def blocked_source(run_id, *args, **kwargs):
        started.set()
        await release.wait()
        JobManager(kwargs.get("run_store") or store).finish_run(run_id)
        return run_id

    monkeypatch.setattr(discovery_pipeline, "execute_discovery_run", blocked_source)
    monkeypatch.setattr(scheduler, "load_company_universe", lambda path: COMPANIES[:1])
    sched = scheduler.DiscoveryScheduler(settings, store, config_store=FakeScheduleStore())
    task = asyncio.create_task(sched._run(DiscoveryScheduleConfig(enabled=True, universe_path="u.csv")))
    await asyncio.wait_for(started.wait(), timeout=30)
    rows = jobs(pg)
    assert [j["status"] for j in rows] == ["running"]
    res = await asyncio.to_thread(TestClient(app).post, f"/api/runs/{rows[0]['run_id']}/resume")
    assert (res.status_code, res.json()["detail"]) == (409, f"Run {rows[0]['run_id']} already has a worker")
    assert len(jobs(pg)) == 1
    release.set()
    await task
