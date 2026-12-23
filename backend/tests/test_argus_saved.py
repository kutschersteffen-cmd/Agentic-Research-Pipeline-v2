"""Save study and Save profile: what another extraction gets from them."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.api.deps import get_flow_store, settings_dep
from arp.api.main import app
from arp.argus.flows import SchemaChoice
from arp.config import Settings
from arp.schemas.common import CompanyRef

CHOICE = {"kind": "schema", "schema_id": "s1", "version": 2, "profile": None, "pinned": False}
RULES = {"f1": {"auto_accept_min": 0.5}}


@pytest.fixture
def settings(tmp_path, pg):
    return Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache", postgres_dsn=pg)


@pytest.fixture
def client(settings):
    app.dependency_overrides[settings_dep] = lambda: settings
    yield TestClient(app)
    app.dependency_overrides.pop(settings_dep, None)


@pytest.fixture
def study(client, settings):
    """A study with two companies, a kept file, a schema, a changed setting and changed rules."""
    fid = client.post("/api/argus/flows").json()["flow_id"]

    def fill(f):
        f.companies = [CompanyRef(company_id="a", name="Acme"), CompanyRef(company_id="b", name="Beta")]
        f.reporting_year, f.source, f.decisions = 2024, "upload", {"a/x.pdf": "kept"}
        f.schema_choice, f.field_rules, f.review_rules = SchemaChoice(**CHOICE), RULES, {"sample_pct": 10, "always_review_fields": []}
        f.settings.profile, f.settings.overrides.cost_limit_usd = "Standard", 50

    get_flow_store(settings).update(fid, fill)
    return fid


def _new(client) -> str:
    return client.post("/api/argus/flows").json()["flow_id"]


def _profile_of(flow: dict) -> tuple:
    return flow["schema_choice"], flow["field_rules"], flow["review_rules"], flow["settings"]["overrides"]["cost_limit_usd"]


WANT = (CHOICE, RULES, {"sample_pct": 10, "always_review_fields": []}, 50)


def test_a_study_keeps_its_name_and_an_empty_one_removes_it(client, study):
    assert client.patch(f"/api/argus/flows/{study}", json={"name": " Utilities 2024 "}).json()["name"] == "Utilities 2024"
    assert [f["name"] for f in client.get("/api/argus/flows").json()["flows"]] == ["Utilities 2024"]
    assert client.patch(f"/api/argus/flows/{study}", json={"name": " "}).json()["name"] is None


def test_a_saved_study_brings_everything_and_each_company_once(client, settings, study):
    fid = _new(client)
    get_flow_store(settings).update(fid, lambda f: f.companies.append(CompanyRef(company_id="a", name="Acme")))
    flow = client.post(f"/api/argus/flows/{fid}/use-study", json={"flow_id": study}).json()
    assert [c["company_id"] for c in flow["companies"]] == ["a", "b"]
    assert _profile_of(flow) == WANT
    assert (flow["reporting_year"], flow["decisions"], flow["companies_confirmed"], flow["name"]) == (2024, {"a/x.pdf": "kept"}, False, None)


def test_a_saved_profile_brings_schema_settings_and_rules_but_no_company(client, study):
    assert client.post(f"/api/argus/flows/{study}/save-profile", json={"name": "Capex, strict"}).status_code == 200
    [saved] = client.get("/api/argus/extraction-profiles").json()
    assert (saved["name"], saved["schema_choice"]) == ("Capex, strict", CHOICE)
    flow = client.post(f"/api/argus/flows/{_new(client)}/use-profile", json={"name": "Capex, strict"}).json()
    assert _profile_of(flow) == WANT and flow["companies"] == []


def test_a_taken_name_is_replaced_only_when_asked(client, study):
    url = f"/api/argus/flows/{study}/save-profile"
    client.post(url, json={"name": "P"})
    client.patch(f"/api/argus/flows/{study}", json={"schema_choice": {**CHOICE, "version": 3}})
    assert client.post(url, json={"name": "P"}).status_code == 409
    assert client.get("/api/argus/extraction-profiles").json()[0]["schema_choice"]["version"] == 2
    assert client.post(url, json={"name": "P", "replace": True}).json()["schema_choice"]["version"] == 3


def test_what_cannot_be_saved_or_used_says_why(client, settings, study):
    fid = _new(client)
    assert client.post(f"/api/argus/flows/{fid}/save-profile", json={"name": "P"}).json()["detail"] == "Choose a schema first."
    assert client.post(f"/api/argus/flows/{fid}/save-profile", json={"name": "a/b"}).status_code == 422
    assert client.post(f"/api/argus/flows/{fid}/use-profile", json={"name": "none"}).status_code == 404
    assert client.post(f"/api/argus/flows/{fid}/use-study", json={"flow_id": "none"}).status_code == 404
    get_flow_store(settings).update(fid, lambda f: setattr(f, "run_id", "r1"))
    assert client.post(f"/api/argus/flows/{fid}/use-study", json={"flow_id": study}).status_code == 409
