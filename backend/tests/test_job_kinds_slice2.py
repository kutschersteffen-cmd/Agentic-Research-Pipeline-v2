"""Slice 2 of postgres-job-engine: the run starters that used to launch a closure queue a job of their own kind
(AC-40, AC-46, AC-47, AC-47b), and a job whose worker is lost is retried or given up as its kind says."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from arp.api import deps, run_scheduling
from arp.api.auth import Principal, current_user
from arp.api.routers import taxonomy_researcher, themes
from arp.config import Settings, get_settings
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import _KINDS, enqueue_other, recover
from arp.orchestration import resume
from arp.runtime.job_kinds import REFINE_TIMEOUT_S
from arp.schemas.common import CompanyRef
from arp.storage.run_store import RunStore
from arp.storage.taxonomy_store import TaxonomyStore
from tests.job_helpers import jobs, run_queued

ONE_ATTEMPT = ["risk_theme_run", "taxonomy_research_run", "presentation", "dossier_research", "rfp_detect", "rfp_draft",
               "refine_turn", "authority_taxonomy", "calibration_run", "emerging_themes_run", "transition_refresh_run"]


def test_resumable_run_kinds_get_three_attempts_and_the_others_one():
    assert {k: _KINDS[k].max_attempts for k in ("run", "theme_run", "identity_run")} == {"run": 3, "theme_run": 3, "identity_run": 3}
    assert {k: _KINDS[k].max_attempts for k in ONE_ATTEMPT} == dict.fromkeys(ONE_ATTEMPT, 1)
    assert _KINDS["refine_turn"].timeout_s == REFINE_TIMEOUT_S == 30 * 60


def _expire(dsn: str, job_id: int, attempts: int) -> None:
    """The row a worker that died leaves behind: `running`, its lease gone a minute ago."""
    with create_engine(dsn).begin() as conn:
        conn.execute(text("UPDATE jobs SET status = 'running', attempts = :a, lease_owner = 'gone:1:00000000', "
                          "lease_expires_at = now() - interval '1 minute' WHERE id = :id"), {"a": attempts, "id": job_id})


def _settings(tmp_path) -> Settings:
    return Settings(anthropic_api_key="unused", gemini_api_key="unused", runs_dir=tmp_path / "runs")  # the job then writes where the test reads


def _run(pg, tmp_path, run_type, params=None, **kwargs):
    store = RunStore(pg, tmp_path / "runs")
    return store, JobManager(store).create_run(run_type, params or {}, 2, **kwargs).run_id


def test_a_lost_theme_run_job_is_retried_as_a_resume(pg, tmp_path, monkeypatch):  # AC-46
    store, run_id = _run(pg, tmp_path, "theme", {"extraction_schema_id": "s", "extraction_schema_version": 1},
                         companies=[CompanyRef(company_id="c1", name="A"), CompanyRef(company_id="c2", name="B")])
    called = []
    monkeypatch.setenv("ARP_ANTHROPIC_API_KEY", "unused")  # keys are never stored in a job: the worker uses its own
    monkeypatch.setenv("ARP_GEMINI_API_KEY", "unused")

    async def fake_theme(run_id, _manifest, companies, **_kwargs):
        called.append([c.company_id for c in companies])
        JobManager(store).finish_run(run_id)

    monkeypatch.setitem(resume._RESUME, "theme", fake_theme)
    job_id = enqueue_other(store, "theme_run", run_id, _settings(tmp_path))
    _expire(pg, job_id, attempts=1)
    recover(pg)
    (job,) = jobs(pg)
    assert (job["status"], job["attempts"]) == ("queued", 1)
    (job,) = run_queued(pg)
    assert (job["status"], job["attempts"]) == ("done", 2)
    assert called == [["c1", "c2"]]  # run_company_batch skips the companies that have a result
    manifest = store.load_manifest(run_id)
    assert manifest.status == "completed"
    assert "restarted_at" in manifest.params  # attempt 2 resumed the run, it did not start it again


@pytest.mark.parametrize(("kind", "run_type"), [("calibration_run", "calibration"), ("risk_theme_run", "theme")])
def test_a_lost_one_attempt_job_fails_the_run_as_interrupted(pg, tmp_path, kind, run_type):  # AC-47, AC-47b
    store, run_id = _run(pg, tmp_path, run_type)
    job_id = enqueue_other(store, kind, run_id, _settings(tmp_path))
    _expire(pg, job_id, attempts=1)
    recover(pg)
    (job,) = jobs(pg)
    assert (job["status"], job["error"]) == ("failed", "interrupted")
    manifest = store.load_manifest(run_id)
    assert (manifest.status, manifest.error) == ("failed", "interrupted")
    assert [e["type"] for e in store.read_events(run_id)] == ["run_failed"]


def test_a_job_given_up_after_its_run_completed_leaves_the_run_completed(pg, tmp_path):  # B2-D04
    store, run_id = _run(pg, tmp_path, "theme")
    job_id = enqueue_other(store, "risk_theme_run", run_id, _settings(tmp_path))
    JobManager(store).finish_run(run_id)  # the handler finished the run, then the worker died before it marked the job done
    _expire(pg, job_id, attempts=1)
    recover(pg)
    assert jobs(pg)[0]["status"] == "failed"
    manifest = store.load_manifest(run_id)
    assert (manifest.status, manifest.error) == ("completed", None)


def test_a_second_job_for_a_run_with_an_active_job_is_refused(pg, tmp_path):
    from arp.job_runtime.jobs import RunBusy

    store, run_id = _run(pg, tmp_path, "calibration")
    enqueue_other(store, "calibration_run", run_id, get_settings())
    with pytest.raises(RunBusy, match=f"Run {run_id} already has a worker"):
        enqueue_other(store, "calibration_run", run_id, get_settings())
    assert [j["status"] for j in jobs(pg)] == ["queued"]
    assert store.load_manifest(run_id).status == "running"  # the job it has ends it


@pytest.fixture
def app_client(tmp_path, pg, monkeypatch):
    settings = Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache",
                        taxonomies_dir=tmp_path / "tax")
    store = RunStore(pg, settings.runs_dir)
    for name in ("build_llm_client", "build_verifier_llm_client"):  # the request's key check
        monkeypatch.setattr(run_scheduling, name, lambda _settings: None)
    app = FastAPI()
    app.include_router(themes.router)
    app.include_router(taxonomy_researcher.router)
    app.dependency_overrides.update({
        deps.settings_dep: lambda: settings, deps.get_run_store: lambda: store, deps.get_registry: lambda: None,
        taxonomy_researcher._run_store: lambda: store, deps.get_taxonomy_store: lambda: TaxonomyStore(settings.taxonomies_dir),
        current_user: lambda: Principal(user_id="u", name="U", role="analyst"),
    })
    return TestClient(app), store, settings


def test_risk_theme_and_taxonomy_research_runs_queue_their_own_kind(app_client, pg):  # AC-40
    client, store, settings = app_client
    risk = client.post("/api/themes/risk-runs", json={"topic": "Tariffs", "search_terms": ["tariff"],
                                                      "companies": [{"company_id": "c1", "name": "Acme"}]})
    assert risk.status_code == 200, risk.text
    research = client.post("/api/taxonomy-researcher/runs", json={"taxonomy_ids": ["t1"]})
    assert research.status_code == 200, research.text
    risk_job, research_job = jobs(pg)
    assert (risk_job["kind"], risk_job["status"], risk_job["run_id"]) == ("risk_theme_run", "queued", risk.json()["run_id"])
    assert (research_job["kind"], research_job["run_id"]) == ("taxonomy_research_run", research.json()["run_id"])
    assert research_job["params"]["taxonomy_ids"] == ["t1"]
    assert research_job["params"]["settings"]["runs_dir"] == str(settings.runs_dir)  # what the worker runs with
