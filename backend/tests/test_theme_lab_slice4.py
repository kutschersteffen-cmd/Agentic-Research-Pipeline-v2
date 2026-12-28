"""Theme Lab Slice 4 tests: Stored Indices/Portfolios universe sources (AC-29)."""

from __future__ import annotations

import json
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api.deps import get_portfolio_store, settings_dep
from arp.api.routers import rd_lab_workspace
from arp.domains.rd_lab.universe_sources import (
    collect_universe_sources,
)
from arp.schemas.portfolio import HolderConfig, Portfolio


def test_collect_universe_sources_aggregates_indices_portfolios_union_and_saved_files(tmp_path):
    (tmp_path / "eu_clean_tech.csv").write_text("company_id,name\nc1,Nel\nc2,ITM\n", encoding="utf-8")
    (tmp_path / "hydrogen_leaders.json").write_text(json.dumps([{"company_id": "c1"}]), encoding="utf-8")
    (tmp_path / ".hidden.csv").write_text("skip", encoding="utf-8")

    holders = [
        HolderConfig(holder_id="msci_acwi", kind="index", name="MSCI ACWI IMI", as_of="2026-12-01"),
        HolderConfig(holder_id="art9", kind="portfolio", name="EU Art. 9", as_of="2026-12-10"),
    ]
    portfolios = [
        Portfolio(portfolio_id="art9", name="EU Art. 9"),
        Portfolio(portfolio_id="core_eu", name="Core Equity Europe"),
    ]

    resp = collect_universe_sources(holders, portfolios, tmp_path)
    by_id = {s.source_id: s for s in resp.sources}
    assert by_id["index:msci_acwi"].kind == "index"
    assert by_id["index:msci_acwi"].as_of == "2026-12-01"
    assert by_id["portfolio:art9"].kind == "portfolio"
    assert by_id["portfolio:core_eu"].kind == "portfolio"
    assert by_id["portfolio_union:all"].kind == "portfolio_union"
    assert by_id["universe:eu_clean_tech.csv"].company_count == 2
    assert by_id["universe:hydrogen_leaders.json"].company_count == 1
    assert "universe:.hidden.csv" not in by_id


def test_slice4_router_endpoints(tmp_path):
    stub_portfolios = SimpleNamespace(
        list_holders=lambda: [HolderConfig(holder_id="stoxx600", kind="index", name="STOXX 600", as_of="2026-12-15")],
        list_portfolios=lambda: [Portfolio(portfolio_id="p1", name="Art 9 Fund")],
    )
    app = FastAPI()
    app.include_router(rd_lab_workspace.router)
    app.dependency_overrides[get_portfolio_store] = lambda: stub_portfolios
    app.dependency_overrides[settings_dep] = lambda: SimpleNamespace(runs_dir=tmp_path)

    client = TestClient(app)
    r_src = client.get("/api/rd-lab/universe-sources")
    assert r_src.status_code == 200
    assert [s["source_id"] for s in r_src.json()["sources"]] == ["index:stoxx600", "portfolio:p1"]
