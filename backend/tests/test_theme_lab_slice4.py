"""Theme Lab Slice 4 tests: Stored Indices/Portfolios universe sources (AC-29), exclusion-model cascade (AC-30),
10+ standardized company data rules ($0), 100% granular activity vs ThemeGraph & honest Pending Step 2 (AC-31)."""

from __future__ import annotations

import json
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api.deps import get_portfolio_store, settings_dep
from arp.api.routers import rd_lab_workspace
from arp.domains.rd_lab.prefilter_cascade import (
    CascadeCompany,
    DataRule,
    PreFilterCascadeRequest,
    collect_universe_sources,
    evaluate_prefilter_cascade,
)
from arp.domains.rd_lab.workspace_store import ThemeWorkspace, ThemeWorkspaceStore
from arp.schemas.portfolio import HolderConfig, Portfolio


class _MemoryRepo:
    def __init__(self) -> None:
        self._docs: dict[str, dict] = {}

    def get(self, doc_key: str) -> dict | None:
        raw = self._docs.get(doc_key)
        return dict(raw) if raw is not None else None

    def update(self, doc_key: str, updater) -> dict:
        updated = dict(updater(self.get(doc_key)))
        self._docs[doc_key] = updated
        return dict(updated)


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


def test_granular_graph_screen_excludes_100pct_zero_match_keeps_capex_innovator_and_partial_and_honest_pending_step_2():
    ws = ThemeWorkspace(taxonomy_id="tax_h2", version=1)
    companies = [
        CascadeCompany(
            company_id="eon",
            name="E.ON SE",
            rev_coverage_pct=100.0,
            capex_coverage_pct=100.0,
            activity_codes=["NACE:35.13"],
            capex_activity_codes=["NACE:35.13"],
        ),
        CascadeCompany(
            company_id="fmg",
            name="Fortescue",
            rev_coverage_pct=100.0,
            capex_coverage_pct=100.0,
            activity_codes=["NACE:07.10"],
            capex_activity_codes=["NACE:28.29"],  # CapEx matches ThemeGraph -> Innovator kept!
        ),
        CascadeCompany(
            company_id="enr",
            name="Siemens Energy",
            rev_coverage_pct=82.0,  # Partial coverage (<100%) -> always kept for Funnel!
            capex_coverage_pct=60.0,
            activity_codes=["NACE:27.11"],
        ),
    ]
    rule = DataRule(
        rule_id="r_graph",
        label="Granular Activity vs. ThemeGraph (100% Rev & CapEx)",
        field="granular_activity",
        operator="granular_graph_screen",
        coverage_mode="rev_capex_100",
    )

    # (a) Brand-new theme without graph -> honest pending_step_2, 0 removed!
    res_pending = evaluate_prefilter_cascade(
        ws,
        PreFilterCascadeRequest(
            companies=companies,
            data_rules=[rule],
            has_graph=False,
            theme_graph_codes=["NACE:28.29"],
        ),
    )
    assert res_pending.final_remaining_count == 3
    assert res_pending.steps[-1].status == "pending_step_2"
    assert res_pending.steps[-1].removed_count == 0

    # (b) Stored theme with built graph -> excludes E.ON SE, keeps Fortescue & Siemens Energy!
    res_applied = evaluate_prefilter_cascade(
        ws,
        PreFilterCascadeRequest(
            companies=companies,
            data_rules=[rule],
            has_graph=True,
            graph_dirty=False,
            theme_graph_codes=["NACE:28.29"],
        ),
    )
    assert res_applied.steps[-1].status == "applied"
    assert res_applied.steps[-1].removed_count == 1
    assert res_applied.remaining_company_ids == ["fmg", "enr"]

    # (c) rev_100 mode checks revenue activity codes only -> Fortescue excluded when ignoring CapEx
    rule_rev_only = rule.model_copy(update={"coverage_mode": "rev_100"})
    res_rev = evaluate_prefilter_cascade(
        ws,
        PreFilterCascadeRequest(
            companies=companies,
            data_rules=[rule_rev_only],
            has_graph=True,
            theme_graph_codes=["NACE:28.29"],
        ),
    )
    assert res_rev.remaining_company_ids == ["enr"]


def test_cascade_stacks_10_plus_standardized_rules_and_reconciles_counts():
    ws = ThemeWorkspace(taxonomy_id="tax_h2", version=1)
    companies = [
        CascadeCompany(
            company_id="keep_1",
            name="Clean OEM",
            region="EU",
            sector="Industrials",
            market_cap_usd_m=5000.0,
            fields={
                "revenue_usd_m": 1200.0,
                "rd_pct_rev": 8.0,
                "capex_pct_rev": 12.0,
                "ebitda_margin_pct": 18.0,
                "debt_to_ebitda": 1.5,
                "free_float_pct": 75.0,
                "adv_usd_m": 25.0,
                "country": "DE",
                "listing_status": "active",
                "esg_controversy": "low",
                "coal_rev_pct": 0.0,
            },
        ),
        CascadeCompany(
            company_id="drop_region",
            name="EM Co",
            region="EM",
            sector="Industrials",
            market_cap_usd_m=5000.0,
        ),
        CascadeCompany(
            company_id="drop_coal",
            name="Coal Utility",
            region="EU",
            sector="Utilities",
            market_cap_usd_m=8000.0,
            fields={"coal_rev_pct": 15.0, "revenue_usd_m": 900.0},
        ),
        CascadeCompany(
            company_id="drop_missing",
            name="Opaque Co",
            region="EU",
            sector="Industrials",
            market_cap_usd_m=4000.0,
            fields={},
        ),
    ]
    rules = [
        DataRule(rule_id="r1", label="Rev >= 500M", field="revenue_usd_m", operator="gte", value=500.0, keep_missing=True),
        DataRule(rule_id="r2", label="R&D > 2%", field="rd_pct_rev", operator="gt", value=2.0, keep_missing=True),
        DataRule(rule_id="r3", label="CapEx >= 5%", field="capex_pct_rev", operator="gte", value=5.0, keep_missing=True),
        DataRule(rule_id="r4", label="EBITDA >= 10%", field="ebitda_margin_pct", operator="gte", value=10.0, keep_missing=True),
        DataRule(rule_id="r5", label="Debt/EBITDA <= 4", field="debt_to_ebitda", operator="lte", value=4.0, keep_missing=True),
        DataRule(rule_id="r6", label="Free float >= 30%", field="free_float_pct", operator="gte", value=30.0, keep_missing=True),
        DataRule(rule_id="r7", label="ADV > 5M", field="adv_usd_m", operator="gt", value=5.0, keep_missing=True),
        DataRule(rule_id="r8", label="Country in DE/FR/US", field="country", operator="in", value=["DE", "FR", "US"], keep_missing=True),
        DataRule(rule_id="r9", label="Listing == active", field="listing_status", operator="eq", value="active", keep_missing=True),
        DataRule(rule_id="r10", label="Controversy != severe", field="esg_controversy", operator="neq", value="severe", keep_missing=True),
        DataRule(rule_id="r11", label="Coal < 5%", field="coal_rev_pct", operator="lt", value=5.0, keep_missing=False),
    ]

    result = evaluate_prefilter_cascade(
        ws,
        PreFilterCascadeRequest(
            companies=companies,
            regions_excluded=["EM"],
            sectors_excluded=["Tobacco"],
            market_cap_min_usd_m=1000.0,
            market_cap_max_usd_m=50000.0,
            data_rules=rules,
        ),
    )
    assert result.total_companies == 4
    assert result.final_remaining_count == 1
    assert result.remaining_company_ids == ["keep_1"]
    assert sum(s.removed_count for s in result.steps) == 3
    assert result.steps[-1].remaining_count == result.final_remaining_count


def test_slice4_router_endpoints(tmp_path):
    store = ThemeWorkspaceStore(_MemoryRepo())
    stub_portfolios = SimpleNamespace(
        list_holders=lambda: [HolderConfig(holder_id="stoxx600", kind="index", name="STOXX 600", as_of="2026-12-15")],
        list_portfolios=lambda: [Portfolio(portfolio_id="p1", name="Art 9 Fund")],
    )
    app = FastAPI()
    app.include_router(rd_lab_workspace.router)
    app.dependency_overrides[rd_lab_workspace.get_workspace_store] = lambda: store
    app.dependency_overrides[get_portfolio_store] = lambda: stub_portfolios
    app.dependency_overrides[settings_dep] = lambda: SimpleNamespace(runs_dir=tmp_path)

    client = TestClient(app)
    r_src = client.get("/api/rd-lab/universe-sources")
    assert r_src.status_code == 200
    assert [s["source_id"] for s in r_src.json()["sources"]] == ["index:stoxx600", "portfolio:p1"]

    r_cas = client.post(
        "/api/rd-lab/workspaces/tax_h2/prefilter-cascade",
        json={
            "companies": [{"company_id": "c1", "region": "EU"}, {"company_id": "c2", "region": "EM"}],
            "regions_excluded": ["EM"],
        },
    )
    assert r_cas.status_code == 200
    assert r_cas.json()["final_remaining_count"] == 1
    assert r_cas.json()["remaining_company_ids"] == ["c1"]
