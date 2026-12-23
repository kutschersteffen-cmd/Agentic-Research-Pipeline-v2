"""A setting names a fixed model version: `-latest` is refused where it is set, what is stored still loads."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from arp.api.deps import get_run_store, settings_dep
from arp.api.main import app
from arp.argus.profiles import NAMESPACE, ProfileOverrides
from arp.config import Settings
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.postgres_models import ProjectModel
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.extraction.steps import StepSettings
from arp.schemas.common import RunManifest
from tests.test_argus_profiles import ALL
from tests.test_argus_projects_api import start_flow

LATEST = "gemini-flash-latest"
MESSAGE = f"Use a fixed model version, not {LATEST}."


@pytest.fixture
def settings(tmp_path, pg):
    return Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache", postgres_dsn=pg)


@pytest.fixture
def run_store(settings):
    return RunStore(settings.postgres_dsn, settings.runs_dir)


@pytest.fixture
def client(settings, run_store):
    app.dependency_overrides[settings_dep] = lambda: settings
    app.dependency_overrides[get_run_store] = lambda: run_store
    yield TestClient(app)
    app.dependency_overrides.pop(settings_dep, None)
    app.dependency_overrides.pop(get_run_store, None)


@pytest.mark.parametrize("name", ["ARP_LLM_MODEL", "ARP_LLM_VERIFIER_MODEL", "ARP_VISION_MODEL", "ARP_EVIDENCE_GATE_MODEL"])
def test_the_app_settings_refuse_it(monkeypatch, name):  # AC-10
    monkeypatch.setenv(name, LATEST)
    with pytest.raises(ValidationError, match=MESSAGE):
        Settings()


def test_the_step_settings_of_a_run_refuse_it():  # AC-10
    with pytest.raises(ValidationError, match=MESSAGE):
        StepSettings(llm_model=LATEST)


@pytest.mark.parametrize("key", ["model", "verifier_model", "adjudicator_model"])
def test_a_profile_with_it_is_neither_created_nor_changed(client, key):
    settings = {**ALL, key: LATEST}
    created = client.post("/api/argus/profiles", json={"name": "New", "settings": settings})
    changed = client.put("/api/argus/profiles/Standard", json={"settings": settings})
    assert (created.status_code, changed.status_code) == (422, 422)
    assert MESSAGE in created.text and MESSAGE in changed.text


def test_a_stored_profile_with_it_is_listed_but_starts_no_run(client, settings, tmp_path, monkeypatch):  # AC-11a
    client.get("/api/argus/profiles")
    JsonDocumentRepo(settings.postgres_dsn, NAMESPACE).put("Old", {"default": False, "settings": {**ALL, "model": LATEST}})
    listed = client.get("/api/argus/profiles").json()["profiles"]
    assert next(p for p in listed if p["name"] == "Old")["settings"]["model"] == LATEST
    response, created = start_flow(client, settings, tmp_path, monkeypatch, profile="Old")
    assert (response.status_code, response.json()["detail"], created) == (400, MESSAGE, [])


def test_a_projects_settings_refuse_it_when_saved_and_when_a_run_starts(client, settings, tmp_path, monkeypatch):  # AC-11f
    saved = client.patch("/api/argus/projects/esg", json={"settings": {"verifier_model": LATEST}})
    assert (saved.status_code, saved.json()["detail"]) == (422, MESSAGE)
    response, created = start_flow(client, settings, tmp_path, monkeypatch, project=True, overrides={"verifier_model": LATEST})
    assert (response.status_code, response.json()["detail"], created) == (400, MESSAGE, [])


def test_a_stored_project_with_it_still_loads(client, settings):
    client.get("/api/argus/projects")
    with transaction(settings.postgres_dsn) as session:
        session.get(ProjectModel, "esg").settings = ProfileOverrides(verifier_model=LATEST).model_dump(mode="json")
    assert client.get("/api/argus/projects/esg").json()["settings"]["verifier_model"] == LATEST


def test_a_stored_run_with_it_still_loads_but_is_not_restarted(client, run_store):
    run_store.save_manifest(RunManifest(run_id="extraction_old", run_type="extraction", company_count=1, status="completed"))
    steps = {"llm_model": LATEST}
    run_store.put_input("extraction_old", "step_settings", steps)
    run_store.put_input("extraction_old", "start_request", {
        "companies": [{"company_id": "c1", "name": "Acme"}], "step_settings": steps,
    })
    view = client.get("/api/extraction/runs/extraction_old/steps")
    assert (view.status_code, view.json()["settings"]["llm_model"]) == (200, LATEST)
    restarted = client.post("/api/extraction/runs/extraction_old/restart", json={"from_step": "start"})
    assert (restarted.status_code, restarted.json()["detail"]) == (400, MESSAGE)
    assert client.get("/api/extraction/runs/extraction_old/companies").status_code == 200
