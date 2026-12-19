"""Theme Lab Slice 3 tests: deterministic Pre-Flight savings & cost estimator (AC-4, AC-22)."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api.routers import rd_lab_workspace
from arp.domains.rd_lab.preflight import PreFlightCompany, PreFlightRequest, evaluate_preflight
from arp.domains.rd_lab.workspace_store import ThemeWorkspace, ThemeWorkspaceStore, ThemeWorkspaceUpdate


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


def test_preflight_blocks_empty_llm_launch_when_all_excluded_or_reused():
    ws = ThemeWorkspace(
        taxonomy_id="tax_h2",
        version=1,
        regions_excluded=["EM"],
        sectors_excluded=["Tobacco"],
        market_cap_min_usd_m=500.0,
        market_cap_max_usd_m=100000.0,
    )
    req = PreFlightRequest(
        activity_count=4,
        companies=[
            PreFlightCompany(company_id="c1", name="EM Corp", region="EM"),
            PreFlightCompany(company_id="c2", name="Tobacco Co", region="EU", sector="Tobacco"),
            PreFlightCompany(company_id="c3", name="Tiny Co", region="EU", market_cap_usd_m=100.0),
            PreFlightCompany(company_id="c4", name="Mega Co", region="EU", market_cap_usd_m=200000.0),
            PreFlightCompany(company_id="c5", name="Manual Out", region="EU", scope_override="out"),
            PreFlightCompany(company_id="c6", name="Reused Co", region="EU", has_reusable_extraction=True),
        ],
    )
    summary = evaluate_preflight(ws, req)
    assert summary.total_companies == 6
    assert summary.excluded_pre_funnel == 5
    assert summary.db_reused == 1
    assert summary.entering_funnel == 0
    assert summary.can_launch is False
    assert summary.estimated_llm_pairs == 0
    assert summary.estimated_cost_usd == 0.0
    assert summary.saved_cost_usd == round(6 * 4 * 0.04, 4)


def test_preflight_applies_override_in_batch_discount_and_pilot_sample():
    ws = ThemeWorkspace(taxonomy_id="tax_h2", version=1, regions_excluded=["EM"])
    req = PreFlightRequest(
        activity_count=3,
        batch=True,
        pilot_sample_size=2,
        cost_per_pair_usd=0.10,
        companies=[
            PreFlightCompany(company_id="c1", name="Forced In", region="EM", scope_override="in"),
            PreFlightCompany(company_id="c2", name="Eligible A", region="EU"),
            PreFlightCompany(company_id="c3", name="Eligible B", region="US"),
            PreFlightCompany(company_id="c4", name="Reused", region="EU", has_reusable_extraction=True),
        ],
    )
    summary = evaluate_preflight(ws, req)
    assert summary.excluded_pre_funnel == 0
    assert summary.db_reused == 1
    assert summary.entering_funnel == 2
    assert summary.pilot_limited_to == 2
    assert summary.can_launch is True
    assert summary.batch_discount_applied is True
    assert summary.estimated_llm_pairs == 6
    assert summary.estimated_cost_usd == 0.3
    assert summary.saved_cost_usd == 0.15


def test_preflight_router_endpoint_reads_workspace_rules():
    store = ThemeWorkspaceStore(_MemoryRepo())
    store.save("tax_h2", ThemeWorkspaceUpdate(expected_version=0, regions_excluded=["LATAM"]), updated_by="u1")

    app = FastAPI()
    app.include_router(rd_lab_workspace.router)
    app.dependency_overrides[rd_lab_workspace.get_workspace_store] = lambda: store

    client = TestClient(app)
    resp = client.post(
        "/api/rd-lab/workspaces/tax_h2/preflight",
        json={
            "activity_count": 2,
            "batch": False,
            "companies": [
                {"company_id": "c1", "name": "LatAm Utility", "region": "LATAM"},
                {"company_id": "c2", "name": "Nordic OEM", "region": "EU"},
            ],
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["excluded_pre_funnel"] == 1
    assert body["entering_funnel"] == 1
    assert body["can_launch"] is True
    assert body["impacts"][0]["status"] == "excluded_pre_funnel"
    assert "LATAM" in body["impacts"][0]["reason"]
