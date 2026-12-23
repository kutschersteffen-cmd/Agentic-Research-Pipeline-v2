"""R8 (S7-03, S1-12 API side): a paging value the database cannot take, or a NUL character, is a 422 on every route,
not a 500 "Internal error"."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.api.main import app
from arp.schemas.common import RunManifest

RUN = "ext_bad_input"
PAGED = ["extraction", "themes", "discovery", "calibration", "taxonomy-researcher", "transition-plan", "identity"]


@pytest.fixture
def client(run_store):
    run_store.save_manifest(RunManifest(run_id=RUN, run_type="extraction"))
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize("params", [{"limit": -1}, {"offset": -1}, {"limit": 10**20}, {"offset": 10**20}])
def test_bad_paging_values_are_422(client, params):
    assert client.get(f"/api/extraction/runs/{RUN}/results", params=params).status_code == 422


def test_zero_and_normal_paging_still_work(client):
    for params in ({"limit": 0}, {"offset": 0, "limit": 200}):
        assert client.get(f"/api/extraction/runs/{RUN}/results", params=params).status_code == 200


@pytest.mark.parametrize("prefix", PAGED)
def test_every_paged_results_route_bounds_its_paging(client, prefix):
    """The routes that page a run's results share one bound (arp.api.deps.Offset / Limit)."""
    for params in ({"limit": -1}, {"offset": -1}, {"limit": 10**20}):
        assert client.get(f"/api/{prefix}/runs/{RUN}/results", params=params).status_code == 422, (prefix, params)


def test_the_cached_documents_list_bounds_its_paging(client):
    assert client.get("/api/documents/cache", params={"offset": -1}).status_code == 422


def test_a_nul_character_the_database_refuses_is_422(client):
    """`company_id` is compared in SQL: Postgres refuses NUL in text, which used to answer 500."""
    r = client.get(f"/api/extraction/runs/{RUN}/results", params={"company_id": "a\x00b"})
    assert r.status_code == 422
    assert "a\x00b" not in r.text
