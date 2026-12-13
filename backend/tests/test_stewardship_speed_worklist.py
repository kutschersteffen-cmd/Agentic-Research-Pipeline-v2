"""Spec stewardship-speed, slice 4 (AC-15, AC-16, AC-30 and the one-input-check clause): the fund holdings come with
the house build, and the worklist body is served without a second validation. Store S is the one of
`test_house_universe_cache.py`."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.api.main import app
from arp.config import get_settings
from arp.schemas.worklist import Worklist
from arp.stewardship import house, universe, worklist
from arp.storage.portfolio_store_factory import build_portfolio_store
from tests.test_house_universe_cache import _sql, store_s  # noqa: F401 -- store_s is a fixture, used by name below

pytestmark = pytest.mark.usefixtures("store_s")


@pytest.fixture(autouse=True)
def _no_kept_build():
    universe.clear_kept_build()
    yield
    universe.clear_kept_build()


def _store():
    return build_portfolio_store(get_settings())


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def test_the_worklist_body_is_the_worklist_model_dumped(client):
    # AC-30
    body = client.get("/api/stewardship/worklist").json()
    assert Worklist.model_validate(body).model_dump(mode="json") == body


def test_the_house_build_carries_the_fund_holdings():
    build = house.house_build()
    assert build.funds == worklist.fund_holdings(_store()) and build.funds


def test_a_renamed_fund_shows_in_the_worklist_and_the_scopes(client):
    # AC-15, AC-16
    client.get("/api/stewardship/worklist")
    client.get("/api/stewardship/worklist/scopes")
    _sql("UPDATE portfolios SET name = 'Renamed Fund' WHERE portfolio_id = 'P1'")
    rows = client.get("/api/stewardship/worklist").json()["rows"]
    assert "Renamed Fund" in {h["name"] for r in rows for h in r["held_in"]}
    scopes = client.get("/api/stewardship/worklist/scopes").json()["scopes"]
    assert next(s for s in scopes if s["key"] == "portfolio:P1")["label"] == "Renamed Fund"


@pytest.mark.parametrize("url", ["/api/stewardship/worklist", "/api/stewardship/worklist/scopes"])
def test_one_request_checks_the_inputs_once(client, monkeypatch, url):
    calls = []
    real = universe.input_version
    monkeypatch.setattr(universe, "input_version", lambda settings: calls.append(1) or real(settings))
    assert client.get(url).status_code == 200
    assert len(calls) == 1


def test_fund_holdings_reads_the_securities_once(monkeypatch):
    calls = []
    store = _store()
    real = store.list_securities
    monkeypatch.setattr(store, "list_securities", lambda: calls.append(1) or real())
    worklist.fund_holdings(store)
    assert len(calls) == 1
