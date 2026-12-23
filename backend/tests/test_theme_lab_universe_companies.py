"""GET /api/rd-lab/universe-sources/{source_id}/companies: the companies behind each source id (spec theme-lab-real-data, slice 1)."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api.deps import get_portfolio_store, settings_dep
from arp.api.routers import rd_lab_workspace
from arp.domains.rd_lab.prefilter_cascade import CascadeCompany, PreFilterCascadeRequest, evaluate_prefilter_cascade
from arp.domains.rd_lab.universe_companies import country_region
from arp.domains.rd_lab.workspace_store import ThemeWorkspace
from arp.schemas.common import CompanyRef
from arp.schemas.portfolio import HolderConfig, Holding, Portfolio, SecurityRef, SecurityResolution
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore


def _holding(holder_id: str, security_id: str, kind: str = "portfolio") -> Holding:
    return Holding(
        holder_id=holder_id, kind=kind, security_id=security_id, as_of_date="2026-12-01", market_value_eur=10.0,
    )


@pytest.fixture
def client(tmp_path, pg):
    universes = tmp_path / "_universes"
    universes.mkdir()
    (universes / "hydrogen.json").write_text(
        json.dumps([{"company_id": "u1", "name": "Nel", "country": "NO", "sector": "Industrials"}]), encoding="utf-8"
    )
    store = PostgresPortfolioStore(pg)
    for company in (
        CompanyRef(company_id="c1", name="Siemens Energy", country="DE", sector="Industrials"),
        CompanyRef(company_id="c2", name="Plug Power", country="US", sector="Industrials"),
    ):
        store.save_company(company)
    for sec_id, name, company_id in (("s1", "Siemens Energy", "c1"), ("s2", "Plug Power", "c2"), ("s3", "Cash", None)):
        store.save_security(SecurityRef(security_id=sec_id, name=name, asset_class="equity", currency="EUR", company_id=company_id))
    store.save_company(CompanyRef(company_id="isin__CURRENCYUSD", name="US DOLLAR", country="US"))  # a fund's cash line, as the import writes it
    store.save_security(SecurityRef(security_id="_CURRENCYUSD", name="US DOLLAR", asset_class="cash", currency="USD", company_id="isin__CURRENCYUSD"))
    store.save_resolution(SecurityResolution(security_id="s2", company_id="c2", confidence=1.0))
    store.save_holder(HolderConfig(holder_id="p1", kind="portfolio", name="P1"))
    store.save_holder(HolderConfig(holder_id="idx", kind="index", name="Index"))
    store.save_portfolio(Portfolio(portfolio_id="p1", name="P1"))
    store.save_portfolio(Portfolio(portfolio_id="p2", name="P2"))
    store.save_snapshot("p1", "2026-12-01", [_holding("p1", "s1"), _holding("p1", "s2"), _holding("p1", "s3"), _holding("p1", "_CURRENCYUSD")])
    store.save_snapshot("p2", "2026-12-01", [_holding("p2", "s2")])
    store.save_snapshot("idx", "2026-12-01", [_holding("idx", "s1", kind="index")], kind="index")

    app = FastAPI()
    app.include_router(rd_lab_workspace.router)
    app.dependency_overrides[get_portfolio_store] = lambda: store
    app.dependency_overrides[settings_dep] = lambda: SimpleNamespace(runs_dir=tmp_path)
    return TestClient(app)


def _ids(response) -> list[str]:
    assert response.status_code == 200, response.text
    return [c["company_id"] for c in response.json()]


def test_portfolio_companies_come_from_its_latest_snapshot_resolved_once(client):
    response = client.get("/api/rd-lab/universe-sources/portfolio:p1/companies")
    assert _ids(response) == ["c1", "c2"]  # the cash line has no company
    assert response.json()[0] == {
        "company_id": "c1", "name": "Siemens Energy", "region": "Europe", "sector": "Industrials", "market_cap_usd_m": None,
        "fields": {}, "rev_coverage_pct": None, "capex_coverage_pct": None, "activity_codes": [], "capex_activity_codes": [],
    }


def test_index_union_and_saved_universe_sources(client):
    assert _ids(client.get("/api/rd-lab/universe-sources/index:idx/companies")) == ["c1"]
    assert _ids(client.get("/api/rd-lab/universe-sources/portfolio_union:all/companies")) == ["c1", "c2"]
    assert _ids(client.get("/api/rd-lab/universe-sources/universe:hydrogen.json/companies")) == ["u1"]


@pytest.mark.parametrize("source_id", ["portfolio:nope", "universe:missing.csv", "universe:..%2Fsecret.json", "bogus", "index:"])
def test_unknown_source_is_404(client, source_id):
    response = client.get(f"/api/rd-lab/universe-sources/{source_id}/companies")
    assert response.status_code == 404


@pytest.mark.parametrize(
    ("country", "region"),
    [("DE", "Europe"), ("Germany", "Europe"), ("no", "Europe"), ("GB", "Europe"), ("US", "North America"), ("United States", "North America"),
     ("JP", "APAC Developed"), ("CN", "EM / RoW"), ("Brazil", "EM / RoW"), ("", None), (None, None)],
)
def test_country_maps_to_a_step_1_region(country, region):
    assert country_region(country) == region


def test_excluding_europe_removes_a_german_issuer(client):
    companies = [CascadeCompany.model_validate(c) for c in client.get("/api/rd-lab/universe-sources/portfolio:p1/companies").json()]
    result = evaluate_prefilter_cascade(
        ThemeWorkspace(taxonomy_id="tax_x", version=1), PreFilterCascadeRequest(companies=companies, regions_excluded=["Europe"])
    )
    assert "c1" not in result.remaining_company_ids
