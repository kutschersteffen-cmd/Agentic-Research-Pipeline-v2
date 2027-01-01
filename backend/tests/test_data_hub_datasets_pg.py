"""Versions of Argus projects in the Data Hub (spec `data-hub`, decision 27)."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

from datetime import date, timedelta
from uuid import UUID

import pytest
from sqlalchemy import text

from arp.api.auth import current_user
from arp.api.main import app
from arp.db.models import Company
from arp.db.session import transaction
from arp.domains.data_hub.changes import merge_companies
from arp.domains.data_hub.states import released_values
from arp.domains.data_hub.states.store import Refused
from tests.data_hub_helpers import ALONE, ANALYST, Hub
from tests.test_argus_project_setup import ESG, NOW, _decide, _field, _hold, _ready, _run
from tests.test_argus_projects_api import client, run_store, settings  # noqa: F401 - fixtures

HUB = "/api/data-hub"


@pytest.fixture
def approved(client, settings, run_store) -> str:
    """A company with one approved value, ready to be handed over."""
    [company] = _ready(client, settings, ("Alpha",))
    cited = {"citations": [{"doc_id": "d", "doc_type": "annual_report", "quote": "ten", "page": 4, "grounded": True}]}
    _run(run_store, "extraction_1", [company], {company: [_field("f1", 10, **cited)]})
    _decide(run_store, "extraction_1", company, "f1")
    before = app.dependency_overrides.get(current_user)
    app.dependency_overrides[current_user] = lambda: ALONE
    yield company
    app.dependency_overrides[current_user] = before


def values(client, **params) -> list[dict]:
    return client.get(f"{HUB}/datasets/values", params=params).json()["values"]


def release(client, settings) -> str:
    state_id = client.get(f"{HUB}/state").json()["new"]["state_id"]
    for step in ("send", "release"):
        answer = client.post(f"{HUB}/states/{state_id}/{step}", json={})
        assert answer.status_code == 200, answer.text
    Hub.work(type("Dsn", (), {"dsn": settings.postgres_dsn}))
    assert client.get(f"{HUB}/states/{state_id}").json()["status"] == "in_use"
    return state_id


def test_a_version_counts_from_its_release_until_going_back(client, settings, run_store, approved):
    first = client.post(f"{ESG}/datasets", json={}).json()
    assert first["data_hub"] == {"state_name": "New state"}
    [load] = client.get(f"{HUB}/state").json()["new"]["loads"]
    assert (load["feed"], load["source_id"], load["as_of"], load["rows"]) == ("dataset", "esg", "2025-12-31", 1)
    assert values(client, company=approved) == []
    released = release(client, settings)
    today = f"{date.today():%-d %b %Y}"  # it has no holdings, so it is named after the day of its release
    assert client.get(f"{HUB}/states/{released}").json()["name"] == f"State of {today}"
    [value] = values(client, company=approved)
    assert {k: value[k] for k in ("project_id", "version", "value", "unit", "year", "page", "quote", "run_id")} == {
        "project_id": "esg", "version": 1, "value": 10, "unit": "t", "year": 2025, "page": 4, "quote": "ten", "run_id": "extraction_1"}

    _decide(run_store, "extraction_1", approved, "f1", decision="correct", corrected_value={"value": 11}, at=NOW + timedelta(minutes=1), step="resolution")
    client.post(f"{ESG}/datasets", json={})
    [row] = client.get(f"{HUB}/datasets").json()["datasets"]
    assert (row["project_id"], row["in_use"], row["newest"], row["approved"], row["companies"], row["unknown_companies"]) == ("esg", 1, 2, 1, 1, 0)
    second = release(client, settings)
    assert [v["value"] for v in values(client, company=approved)] == [11]
    client.post(f"{HUB}/states/{second}/go-back", json={"reason": "No"})
    assert client.post(f"{HUB}/states/{second}/go-back/approve").status_code == 200
    assert [v["value"] for v in values(client, company=approved)] == [10]


def test_the_rows_of_a_field_are_released_with_their_object(client, settings, run_store, approved):  # gaps-and-handover-of-rows, AC-23, AC-33
    row = _field("f2", 3, basis="object:bias", object_name="Bias")
    _run(run_store, "extraction_2", [approved], {approved: [row]}, started=NOW + timedelta(minutes=1))
    _decide(run_store, "extraction_2", approved, "f2", item_key=f"{approved}:esg__f2:2025-12-31|object|bias")
    client.post(f"{ESG}/datasets", json={})
    release(client, settings)
    assert [(v["field_id"], v["item"], v["basis"]) for v in values(client, company=approved)] == [("esg__f1", None, None), ("esg__f2", "Bias", "object:bias")]
    with transaction(settings.postgres_dsn) as s:  # as a load released before the two keys looked
        s.execute(text("UPDATE app_documents SET payload = jsonb_set(payload, '{rows}', (SELECT jsonb_agg(r - 'item' - 'basis') FROM jsonb_array_elements(payload->'rows') r))"
                       " WHERE namespace = 'data_hub_datasets'"))
    assert [(v["item"], v["basis"]) for v in values(client, company=approved)] == [(None, None)] * 2


def test_released_values_follow_their_company_through_a_merge(client, settings, approved):
    client.post(f"{ESG}/datasets", json={})
    release(client, settings)
    with transaction(settings.postgres_dsn) as s:
        kept = Company(name="Kept")
        s.add(kept)
        s.flush()
        kept_id, dropped_id = kept.id, UUID(values(client, company=approved)[0]["company_id"])
        merge_companies(s, kept_id, dropped_id, ALONE)
    assert [v["company_id"] for v in values(client, company=str(kept_id))] == [str(kept_id)]


def test_the_inbox_names_a_dataset_that_waits(client, settings, approved, monkeypatch):
    client.post(f"{ESG}/datasets", json={})
    client.post(f"{HUB}/states/{client.get(f'{HUB}/state').json()['new']['state_id']}/send", json={})
    [task] = [t for t in client.get("/api/inbox").json()["you"] if t["workspace"] == "Data Hub"]
    assert task["title"] == "Release the new data state"
    [part] = client.get("/api/inbox/task", params={"id": task["id"]}).json()["parts"]
    shown = client.get("/api/inbox/part", params={"task": task["id"], "key": part["key"]}).json()
    assert shown["sections"][0] == {"title": "What it brings", "lines": ["ESG, 31 Dec 2025, version 1"]}


def test_a_refused_version_is_stored_and_can_be_taken_in_later(client, settings, approved, monkeypatch):
    def refuse(*args):
        raise Refused("No")

    with monkeypatch.context() as patched:
        patched.setattr(released_values, "take", refuse)
        answer = client.post(f"{ESG}/datasets", json={})
    assert (answer.status_code, answer.json()["data_hub"]) == (201, None)
    assert client.get(f"{HUB}/state").json()["new"] is None
    taken = client.post(f"{HUB}/feeds/datasets/take", json={"project_id": "esg", "version": 1})
    assert taken.status_code == 201 and taken.json()["loads"][0]["status"] == "new"
    assert client.post(f"{HUB}/feeds/datasets/take", json={"project_id": "esg", "version": 9}).status_code == 404


def test_only_the_values_of_a_portfolio_need_access_to_holdings(client, settings, approved):
    _hold("P", "2026-11-30", [approved])
    client.post(f"{ESG}/datasets", json={})
    release(client, settings)
    assert [v["value"] for v in values(client, portfolio="P")] == [10]
    app.dependency_overrides[current_user] = lambda: ANALYST.model_copy(update={"roles": []})
    assert [v["value"] for v in values(client, company=approved)] == [10]
    assert client.get(f"{HUB}/datasets/values", params={"portfolio": "P"}).status_code == 403
    assert client.get(f"{HUB}/datasets/values").status_code == 422
    with transaction(settings.postgres_dsn) as s:
        assert s.scalar(text("SELECT COUNT(*) FROM app_documents WHERE namespace = 'data_hub_datasets'")) == 1
