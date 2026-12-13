"""PostgresFactSource reads PortfolioStore data points in a fixed number of statements (spec stewardship-speed, slice 1)."""

from __future__ import annotations

from contextlib import contextmanager

import pytest
from sqlalchemy import event
from sqlalchemy.engine import Engine

from tests.test_semantic_layer import _seed_fields
from tests.test_semantic_query import _company, _datapoint

FIELD = "climate_carbon_intensity"


@pytest.fixture
def portfolio_store(pg, tmp_path):
    from arp.storage.portfolio_store import PortfolioStore
    from arp.storage.postgres_portfolio_store import PostgresPortfolioStore

    return PostgresPortfolioStore(pg, PortfolioStore(tmp_path / "portfolios"))


@contextmanager
def _counted():
    n = [0]

    def count(*_a, **_k):
        n[0] += 1

    event.listen(Engine, "before_cursor_execute", count)
    try:
        yield n
    finally:
        event.remove(Engine, "before_cursor_execute", count)


def _add_companies(pg, store, tag: str) -> list[str]:
    """3 companies keyed by UUID and 2 by a lower-case legacy key (UNIVERSE identifier)."""
    uuids = []
    for i in range(5):
        cid = _company(pg, f"{tag}{i}", f"{tag}{i}")
        uuids.append(cid)
        _datapoint(store, cid if i < 3 else f"{tag}{i}", FIELD, 10.0 + i, "internal_api")
    return uuids


def _facts(pg, store, uuids):
    from arp.domains.data_hub.public import PostgresFactSource

    src = PostgresFactSource(store=store)
    src.facts(uuids, [FIELD], period_end=None, as_of=None, include_citations=False, limit=5000)  # warm-up
    with _counted() as n:
        out = src.facts(uuids, [FIELD], period_end=None, as_of=None, include_citations=False, limit=5000)
    return out, n[0]


def test_every_company_read_costs_the_same_number_of_statements(pg, portfolio_store):  # AC-1
    _seed_fields(pg)
    _add_companies(pg, portfolio_store, "ka")
    first = _facts(pg, portfolio_store, None)
    _add_companies(pg, portfolio_store, "kb")
    second = _facts(pg, portfolio_store, None)
    assert (len(first[0]), len(second[0])) == (5, 10)
    assert first[1] == second[1] > 0


def test_a_listed_company_read_costs_the_same_number_of_statements(pg, portfolio_store):  # AC-2
    _seed_fields(pg)
    a = _add_companies(pg, portfolio_store, "ka")
    b = a + _add_companies(pg, portfolio_store, "kb")
    assert _facts(pg, portfolio_store, a)[1] == _facts(pg, portfolio_store, b)[1] > 0


def test_values_follow_source_priority_then_the_newest_observation(pg, portfolio_store):
    from arp.domains.data_hub.public import PostgresFactSource

    _seed_fields(pg)
    a = _company(pg, "kc1", "kc1")
    _datapoint(portfolio_store, a, FIELD, 10.0, "internal_api", "2026-01-01T00:00:00+00:00")
    _datapoint(portfolio_store, a, FIELD, 11.0, "internal_api", "2026-06-01T00:00:00+00:00")
    _datapoint(portfolio_store, a, FIELD, 99.0, "simulated", "2026-07-01T00:00:00+00:00")
    src = PostgresFactSource(store=portfolio_store)

    def values(as_of):
        return [f.value for f in src.facts([a], [FIELD], period_end=None, as_of=as_of, include_citations=False, limit=5000)]

    assert values(None) == [11.0]  # a real source beats a newer simulated one, then the newest wins
    assert values("2026-03-01") == [10.0]
    assert values("2025-01-01") == []


def test_an_observation_key_without_a_company_is_left_out(pg, portfolio_store):
    _seed_fields(pg)
    a = _add_companies(pg, portfolio_store, "kd")
    _datapoint(portfolio_store, "no_such_key", FIELD, 1.0, "internal_api")
    out, _n = _facts(pg, portfolio_store, None)
    assert sorted(f.company_uuid for f in out) == sorted(a)


def test_observation_keys_can_be_listed_for_some_fields_only(pg, portfolio_store, tmp_path):
    from arp.storage.portfolio_store import PortfolioStore

    _datapoint(portfolio_store, "a", "f1", 1.0, "internal_api")
    _datapoint(portfolio_store, "a", "f2", 1.0, "internal_api")
    _datapoint(portfolio_store, "b", "f2", 1.0, "internal_api")
    files = PortfolioStore(tmp_path / "files")
    _datapoint(files, "a", "f1", 1.0, "internal_api")
    _datapoint(files, "b", "f2", 1.0, "internal_api")
    assert portfolio_store.list_observation_keys(["f2"]) == [("a", "f2"), ("b", "f2")]
    assert files.list_observation_keys(["f2"]) == [("b", "f2")]
    assert files.list_observation_keys() == [("a", "f1"), ("b", "f2")]
