"""scripts/e2e_theme_lab_seed.py stores a theme run that the Theme Lab routes read back (spec theme-lab-real-data, slice 1)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api.deps import get_run_store
from arp.api.routers import runs, themes

_SPEC = importlib.util.spec_from_file_location("e2e_theme_lab_seed", Path(__file__).parents[1] / "scripts" / "e2e_theme_lab_seed.py")
seed = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(seed)


def _client(run_store) -> TestClient:
    app = FastAPI()
    app.include_router(themes.router)
    app.include_router(runs.router)
    app.dependency_overrides[get_run_store] = lambda: run_store
    return TestClient(app)


def test_default_run_is_listed_with_its_results_and_review_queue(run_store):
    seeded = seed.seed_theme_run(run_store, "tax_seed", seed.DEFAULT_MATCHES)
    client = _client(run_store)

    listed = client.get("/api/runs", params={"run_type": "theme"}).json()["runs"]
    assert [(r["run_id"], r["status"], r["params"]["taxonomy_id"]) for r in listed] == [(seeded["run_id"], "completed", "tax_seed")]

    results = client.get(f"/api/themes/runs/{seeded['run_id']}/results").json()["results"]
    assert [(m["exposure_estimate"], m["confidence"]) for m in results] == [("pure_play", 0.91), ("significant", 0.70), ("minor", 0.55)]
    assert [m["revenue_exposure"] and m["revenue_exposure"]["revenue"]["value_pct"] for m in results] == [0.62, 0.31, None]

    queue = client.get(f"/api/themes/runs/{seeded['run_id']}/review-queue").json()
    assert [r["item_key"] for r in queue["pending"]] == seeded["item_keys"] == ["seed_pure:a1", "seed_signif:a1"]


def test_match_without_revenue_share_and_failed_count(run_store):
    seeded = seed.seed_theme_run(
        run_store, "tax_seed", [{"company_id": "c1", "exposure_estimate": "minor"}], failed_count=2, status="completed",
    )
    manifest = run_store.load_manifest(seeded["run_id"])
    assert (manifest.failed_count, manifest.company_count) == (2, 3)
    match = _client(run_store).get(f"/api/themes/runs/{seeded['run_id']}/results").json()["results"][0]
    assert match["revenue_exposure"] is None


def test_a_seeded_match_may_carry_a_verdict_a_quote_a_reading_and_its_company_ids(run_store):  # theme-company-reading
    reading = {"document": {"doc_id": "d", "title": "Report"}, "draft": {"share_low_pct": 60, "share_high_pct": 60}, "check": {}}
    seeded = seed.seed_theme_run(run_store, "tax_seed", [{
        "company_id": "c1", "name": "One", "isin": "DE0001", "lei": "L1", "verdict": "uncertain", "evidence_status": "selected", "quote": "We make it.",
        "flagged_for_review": True, "company_reading": reading}])
    [row] = run_store.read_results(seeded["run_id"])
    assert row["company_reading"] == reading
    assert [(m["verdict"], m["evidence_status"], m["citations"][0]["quote"]) for m in row["company_matches"]] == [("uncertain", "selected", "We make it.")]
    assert [(c.company_id, c.isin, c.lei) for c in run_store.load_companies(seeded["run_id"])] == [("c1", "DE0001", "L1")]
