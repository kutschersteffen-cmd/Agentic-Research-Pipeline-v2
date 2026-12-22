"""A portfolio's cross-theme concentration takes the held companies and the newest theme runs' exposures (review finding S3-09)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.deps import get_portfolio_store, get_run_store, get_taxonomy_store, settings_dep
from arp.api.routers import portfolio as portfolio_router
from arp.api.routers import rd_lab_workspace
from arp.config import Settings
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore

pytestmark = pytest.mark.usefixtures("sample_house_universe")

_SPEC = importlib.util.spec_from_file_location("e2e_theme_lab_seed", Path(__file__).parents[1] / "scripts" / "e2e_theme_lab_seed.py")
seed = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(seed)


def _client(pg, tmp_path, run_store, role_grants=("holdings_reader",)):
    settings = Settings(runs_dir=tmp_path / "runs", portfolios_dir=tmp_path / "portfolios")
    store = PostgresPortfolioStore(pg)
    app = FastAPI()
    app.include_router(portfolio_router.router)
    app.include_router(rd_lab_workspace.router)
    app.dependency_overrides[settings_dep] = lambda: settings
    app.dependency_overrides[get_portfolio_store] = lambda: store
    app.dependency_overrides[get_run_store] = lambda: run_store
    app.dependency_overrides[get_taxonomy_store] = lambda: SimpleNamespace(list_all=lambda: [SimpleNamespace(taxonomy_id="tax_h", name="Hydrogen")])
    app.dependency_overrides[current_user] = lambda: Principal(user_id="u1", name="U", role="approver", roles=list(role_grants))
    return TestClient(app), store


def test_the_portfolio_brings_its_holdings_and_the_themes_exposures(tmp_path, run_store, pg):
    client, store = _client(pg, tmp_path, run_store)
    client.post("/api/portfolio/demo/seed")
    portfolio_id = client.get("/api/portfolio/portfolios").json()[0]["portfolio_id"]
    held = client.get(f"/api/rd-lab/portfolio-concentration/{portfolio_id}").json()
    assert held["holdings"] and abs(sum(h["weight_pct"] for h in held["holdings"]) - 100) < 0.01
    assert held["exposures"] == []  # no theme run yet

    company = next(h for h in held["holdings"] if h["company_id"] in {c.company_id for c in store.list_companies()})
    manifest = seed.seed_theme_run(run_store, "tax_h", [{"company_id": company["company_id"], "name": company["name"], "exposure_estimate": "pure_play", "revenue_exposure": 0.4}])
    run_store.save_companies(manifest["run_id"], [c for c in store.list_companies() if c.company_id == company["company_id"]])
    held = client.get(f"/api/rd-lab/portfolio-concentration/{portfolio_id}").json()
    assert [(e["theme_id"], e["theme_name"], e["company_id"], e["exposure_pct"]) for e in held["exposures"]] == [("tax_h", "Hydrogen", company["company_id"], 40.0)]

    # a newer trial run does not stand for the theme
    trial = seed.seed_theme_run(run_store, "tax_h", [{"company_id": company["company_id"], "name": company["name"], "exposure_estimate": "pure_play", "revenue_exposure": 0.9}])
    run_store.save_companies(trial["run_id"], [c for c in store.list_companies() if c.company_id == company["company_id"]])
    manifest = run_store.load_manifest(trial["run_id"])
    manifest.params["trial"] = True
    run_store.save_manifest(manifest)
    held = client.get(f"/api/rd-lab/portfolio-concentration/{portfolio_id}").json()
    assert [e["exposure_pct"] for e in held["exposures"]] == [40.0]


def test_it_needs_the_holdings_grant_and_a_known_portfolio(tmp_path, run_store, pg):
    client, _ = _client(pg, tmp_path, run_store, role_grants=())
    assert client.get("/api/rd-lab/portfolio-concentration/any").status_code == 403
    client, _ = _client(pg, tmp_path, run_store)
    assert client.get("/api/rd-lab/portfolio-concentration/nope").status_code == 404
