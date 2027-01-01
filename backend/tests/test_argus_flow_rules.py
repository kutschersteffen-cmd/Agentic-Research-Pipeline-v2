"""The rules an extraction uses instead of its schema's own: saved on the flow, applied to its run only."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.api.deps import settings_dep
from arp.api.main import app
from arp.api.routers.argus import _run_rules
from arp.argus.flows import ArgusFlow, SchemaChoice
from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.db.runs import RunStore
from arp.extraction.pipeline import create_extraction_run, load_run_schema
from arp.schemas.common import CompanyRef
from arp.schemas.datapoints import CheckConfig, DataPointSchema, FieldDataType, FieldDefinition


def _field(field_id: str, **extra) -> FieldDefinition:
    return FieldDefinition(field_id=field_id, name=field_id, description="d", data_type=FieldDataType.NUMBER,
                           extraction_instructions="i", seed_keywords=["k"], **extra)


@pytest.fixture
def settings(tmp_path, pg):
    return Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache", postgres_dsn=pg)


@pytest.fixture
def client(settings):
    app.dependency_overrides[settings_dep] = lambda: settings
    yield TestClient(app)
    app.dependency_overrides.pop(settings_dep, None)


@pytest.fixture
def schema(pg):
    registry = SchemaRegistry()
    saved = registry.save(DataPointSchema(schema_id="fr", name="fr", fields=[
        _field("fr_a", check_config=CheckConfig(min_value=0, max_value=100)), _field("fr_b")]))
    return registry.release(saved.schema_id, saved.version)


@pytest.fixture
def flow_id(client, schema):
    fid = client.post("/api/argus/flows").json()["flow_id"]
    client.patch(f"/api/argus/flows/{fid}", json={"schema_choice": {"kind": "schema", "schema_id": "fr", "version": 1}})
    return fid


CHANGE = {"fields": {"fr_a": {"check_config": {"max_value": 80}, "auto_accept_min": 0.5}}, "review": {"sample_pct": 10, "always_review_fields": ["fr_b"]}}


def test_saved_rules_stay_on_the_flow_and_leave_the_schema_as_it_is(client, flow_id, schema):
    r = client.put(f"/api/argus/flows/{flow_id}/rules", json=CHANGE)
    assert r.status_code == 200
    assert r.json()["field_rules"]["fr_a"]["check_config"] == {"max_value": 80}
    assert r.json()["review_rules"] == {"sample_pct": 10, "always_review_fields": ["fr_b"]}
    assert SchemaRegistry().get("fr") == schema


def test_the_same_choice_keeps_the_rules_and_another_schema_clears_them(client, flow_id):
    client.put(f"/api/argus/flows/{flow_id}/rules", json=CHANGE)
    choice = client.get(f"/api/argus/flows/{flow_id}").json()["schema_choice"]
    assert client.patch(f"/api/argus/flows/{flow_id}", json={"schema_choice": choice}).json()["field_rules"]
    after = client.patch(f"/api/argus/flows/{flow_id}", json={"schema_choice": None}).json()
    assert (after["field_rules"], after["review_rules"]) == ({}, None)


def test_a_newer_version_keeps_the_rules_of_the_fields_it_still_has(client, flow_id):
    client.put(f"/api/argus/flows/{flow_id}/rules", json={**CHANGE, "fields": {**CHANGE["fields"], "fr_b": {"auto_accept_min": 0.7}}})
    newer = SchemaRegistry().save(DataPointSchema(schema_id="fr", name="fr", fields=[_field("fr_a", version=2, check_config=CheckConfig(min_value=0, max_value=90))]))
    after = client.patch(f"/api/argus/flows/{flow_id}", json={"schema_choice": {"kind": "schema", "schema_id": "fr", "version": newer.version}}).json()
    assert (list(after["field_rules"]), after["review_rules"]) == (["fr_a"], {"sample_pct": 10, "always_review_fields": []})
    gone = client.patch(f"/api/argus/flows/{flow_id}", json={"schema_choice": {"kind": "schema", "schema_id": "fr", "version": 99}}).json()
    assert (gone["field_rules"], gone["review_rules"]) == ({}, None)


def test_a_started_extraction_keeps_the_rules_it_began_with(client, flow_id, settings):
    from arp.api.deps import get_flow_store

    get_flow_store(settings).update(flow_id, lambda f: setattr(f, "run_id", "extraction_x"))
    r = client.put(f"/api/argus/flows/{flow_id}/rules", json=CHANGE)
    assert (r.status_code, r.json()["detail"]) == (409, "This extraction has started. Make a new one to use other rules.")


@pytest.mark.parametrize("body", [
    {"fields": {"other": {"auto_accept_min": 0.5}}},
    {"fields": {"fr_a": {"check_config": {"no_such_key": 1}}}},
    {"fields": {}, "review": {"always_review_fields": ["other"]}},
])
def test_rules_the_schema_cannot_take_are_refused(client, flow_id, body):
    assert client.put(f"/api/argus/flows/{flow_id}/rules", json=body).status_code == 400


def test_rules_need_a_schema_and_no_project(client, schema, settings):
    from arp.api.deps import get_flow_store

    fid = client.post("/api/argus/flows").json()["flow_id"]
    assert client.put(f"/api/argus/flows/{fid}/rules", json=CHANGE).status_code == 409
    get_flow_store(settings).update(fid, lambda f: setattr(f, "project_id", "esg"))
    assert "project" in client.put(f"/api/argus/flows/{fid}/rules", json=CHANGE).json()["detail"]
    assert client.put("/api/argus/flows/none/rules", json=CHANGE).status_code == 404


def _flow(**extra) -> ArgusFlow:
    return ArgusFlow(flow_id="f", created_at="", updated_at="", started_by="u", started_by_name="U",
                     schema_choice=SchemaChoice(kind="schema", schema_id="fr", version=1), **extra)


def test_a_run_uses_the_flows_rules_under_the_same_schema_version(settings, schema):
    rules = _run_rules(_flow(field_rules=CHANGE["fields"], review_rules=CHANGE["review"]), schema)
    store = RunStore(settings.postgres_dsn, settings.runs_dir)
    run_id = create_extraction_run(schema, [CompanyRef(company_id="c1", name="Acme")], settings, store, run_rules=rules)
    used = load_run_schema(store, run_id)
    a, b = used.fields
    assert (used.version, a.version) == (schema.version, schema.fields[0].version)
    assert (a.check_config.min_value, a.check_config.max_value, a.auto_accept_min) == (0, 80, 0.5)
    assert b == schema.fields[1]
    params = store.load_manifest(run_id).params
    assert params["project_review"] == CHANGE["review"] and list(params["field_rules"]) == ["fr_a"]
    assert SchemaRegistry().get("fr").version == 1


def test_a_flow_without_own_rules_sends_none(schema):
    assert _run_rules(_flow(), schema) is None


def test_app_settings_name_the_real_values_per_mode(client, settings):
    got = client.get("/api/argus/profiles/app-settings").json()
    assert got["normal"] == {"parser": "docling", "search": "words_and_meaning", "reranker": "off", "rerank_candidates": 30,
                             "model": "gemini-3.8-flash", "verifier_model": "gemini-helium", "adjudicator_model": "gemini-helium",
                             "reading": "checked", "pages_per_field": 6, "read_together": "all", "fields_per_call": 30, "ask_again": False, "second_model": None, "critical_review": False,
                             "quote_match": 0.92, "tagged_first": True, "vision_model": "gemini-helium"}
    assert got["max"]["reranker"] == "cross-encoder"
