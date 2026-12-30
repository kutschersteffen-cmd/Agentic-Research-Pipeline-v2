"""The house program can cover the companies held in the portfolios instead
of the synthetic sample, so stewardship shares company ids with Risk
Monitoring so their handoffs match."""

from __future__ import annotations

import asyncio
import json

import pytest

from arp.portfolio.mock_data import generate_demo_dataset
from arp.schemas.common import CompanyRef
from arp.schemas.portfolio import Holding, Portfolio, SecurityRef
from arp.schemas.portfolio_monitoring import Alert, AlertCategory
from arp.stewardship import house, monitoring, sample
from arp.stewardship.universe import HouseUniverseSetting, from_portfolio, held_isins, latest_observations, placeholder_clti
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore
from tests.postgres_helpers import registry_id


@pytest.fixture
def universe(pg):
    store = PostgresPortfolioStore(pg)
    asyncio.run(generate_demo_dataset(store))
    return from_portfolio(store)


def test_held_companies_in_the_sample_shape(universe, pg):
    assert universe["source"] == "portfolio"
    ids = {i["issuer_id"] for i in universe["issuers"]}
    assert registry_id(pg, "isin_DE0005190003") in ids and not any(i.startswith("SYN") for i in ids)
    weights = [i["holding"]["index_weight_pct"] for i in universe["issuers"]]
    assert sum(weights) == pytest.approx(100, abs=0.1)
    assert all("score.clti" in i["fields"] for i in universe["issuers"])  # placeholder, labelled in the note
    assert "placeholders" in universe["note"]


def test_observations_read_once_by_the_caller_give_the_same_universe(tmp_path, pg):
    """The worklist reads the observations once and hands them in; the universe must not change."""
    store = PostgresPortfolioStore(pg)
    asyncio.run(generate_demo_dataset(store))
    observations = latest_observations(store)
    assert observations, "the demo dataset has observations"
    assert from_portfolio(store, observations=observations) == from_portfolio(store)
    held: dict = {}
    from_portfolio(store, observations=observations, held_isins_out=held)
    assert held == held_isins(store)  # the vote ledger's ISIN map, built from the same reads


def test_cash_funds_and_futures_are_no_companies(pg):
    """The constituent import registers a company for every line of the file, "US DOLLAR" included."""
    store = PostgresPortfolioStore(pg)
    store.save_portfolio(Portfolio(portfolio_id="p", name="P"))
    held = {"SAP": "equity", "US DOLLAR": "cash", "LIQUIDITY FUND": "fund", "INDEX DEC26": "derivative"}
    for name, asset_class in held.items():
        store.save_company(CompanyRef(company_id=name, name=name))
        store.save_security(SecurityRef(security_id=name, name=name, asset_class=asset_class, currency="EUR", company_id=name))
    store.save_snapshot("p", "2026-11-12", [
        Holding(holder_id="p", security_id=name, as_of_date="2026-11-12", market_value_eur=25.0) for name in held])
    issuers = from_portfolio(store)["issuers"]
    assert [(i["name"], i["holding"]["index_weight_pct"]) for i in issuers] == [("SAP", 100.0)]


def test_a_portfolio_alert_reaches_stewardship_on_held_companies(universe, tmp_path, pg):
    bmw = registry_id(pg, "isin_DE0005190003")
    alert = Alert(category=AlertCategory.NEWS_CONTROVERSY, scope_id=bmw, company_id=bmw)
    loaded = sample.load_sample(tmp_path / "fw", votes=[], alerts=[alert], base=json.loads(json.dumps(universe)))
    raised = [t for t in monitoring.evaluate(monitoring.load_graph(), loaded, []) if t["rule"] == "portfolio_news_controversy"]
    assert [t["issuer_id"] for t in raised] == [bmw]


def test_the_setting_needs_a_known_source_and_a_name(pg):
    setting = HouseUniverseSetting(pg)
    assert setting.get()["source"] == "portfolio"
    with pytest.raises(ValueError):
        setting.set("benchmark", "A. Reviewer")
    with pytest.raises(ValueError):
        setting.set("portfolio", " ")
    assert setting.set("portfolio", "A. Reviewer")["source"] == "portfolio"
    assert setting.get()["set_by"] == "A. Reviewer"


def test_default_source_is_portfolio(pg):
    assert HouseUniverseSetting(pg).get() == {"source": "portfolio", "set_by": None, "set_at": None}
    assert HouseUniverseSetting(pg).set("sample", "A. Reviewer")["source"] == "sample"  # still selectable


def test_empty_portfolio_returns_note_and_no_triggers(tmp_path, monkeypatch, pg):
    from arp.config import get_settings

    monkeypatch.setenv("ARP_STEWARDSHIP_STREAMS_DIR", str(tmp_path / "streams"))
    monkeypatch.setenv("ARP_PORTFOLIOS_DIR", str(tmp_path / "portfolios"))
    get_settings.cache_clear()
    try:
        uni = house.house_universe()
        loaded = sample.load_sample(tmp_path / "fw", votes=[], alerts=[])
    finally:
        get_settings.cache_clear()
    assert uni["note"] == "No portfolio holdings loaded." and uni["source"] == "portfolio"
    assert loaded["issuers"] == [] and loaded["meetings"] == []  # not the synthetic sample
    assert monitoring.evaluate(monitoring.load_graph(), loaded, []) == []


def test_the_identifier_is_the_isin_a_company_is_filed_under(pg):
    """The securities name the company themselves (no resolution), as the showcase portfolios do."""
    store = PostgresPortfolioStore(pg)
    store.save_portfolio(Portfolio(portfolio_id="p", name="P"))
    store.save_company(CompanyRef(company_id="isin_DE0007164600", name="SAP SE", isin="DE0007164600"))
    store.save_company(CompanyRef(company_id="nel", name="Nel ASA"))
    named = {"SAP": ("isin_DE0007164600", "DE0007164600"), "MOCK": ("isin_DE0007164600", "DE0MOCK00012"), "NEL": ("nel", "NO0010081235")}
    for security_id, (company, isin) in named.items():
        store.save_security(SecurityRef(security_id=security_id, name=security_id, asset_class="equity", currency="EUR", company_id=company, isin=isin))
    store.save_snapshot("p", "2026-11-12", [
        Holding(holder_id="p", security_id=s, as_of_date="2026-11-12", market_value_eur=25.0) for s in named])
    issuers = {i["name"]: i for i in from_portfolio(store)["issuers"]}
    assert {name: i["identifier"] for name, i in issuers.items()} == {"SAP SE": "DE0007164600", "Nel ASA": "nel"}
    assert issuers["SAP SE"]["fields"]["score.clti"] == placeholder_clti("isin_DE0007164600")
