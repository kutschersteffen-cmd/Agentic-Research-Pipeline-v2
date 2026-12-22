"""Review decisions on a theme run reach its results, a correction is a real tier, and deciding needs the analyst role (review finding S3-08)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.deps import get_run_store
from arp.api.routers import themes

_SPEC = importlib.util.spec_from_file_location("e2e_theme_lab_seed", Path(__file__).parents[1] / "scripts" / "e2e_theme_lab_seed.py")
seed = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(seed)


def _client(run_store, role: str = "analyst") -> TestClient:
    app = FastAPI()
    app.include_router(themes.router)
    app.dependency_overrides[get_run_store] = lambda: run_store
    app.dependency_overrides[current_user] = lambda: Principal(user_id=f"{role}1", name=role, role=role)
    return TestClient(app)


def _estimates(client, run_id) -> dict[str, str]:
    return {m["company_id"]: m["exposure_estimate"] for m in client.get(f"/api/themes/runs/{run_id}/results").json()["results"]}


def test_decisions_reach_the_results(run_store):
    seeded = seed.seed_theme_run(run_store, "tax_seed", seed.DEFAULT_MATCHES)
    client = _client(run_store)
    run_id = seeded["run_id"]
    assert _estimates(client, run_id) == {"seed_pure": "pure_play", "seed_signif": "significant", "seed_minor": "minor"}

    assert client.post(f"/api/themes/runs/{run_id}/review", json={"item_key": "seed_pure:a1", "decision": "reject", "comment": "wrong"}).status_code == 200
    assert client.post(f"/api/themes/runs/{run_id}/review", json={"item_key": "seed_signif:a1", "decision": "edit", "edited_value": {"value": "Low"}}).status_code == 200
    assert _estimates(client, run_id) == {"seed_pure": "none", "seed_signif": "minor", "seed_minor": "minor"}
    decided = {m["company_id"]: m.get("review_decision") for m in client.get(f"/api/themes/runs/{run_id}/results").json()["results"]}
    assert decided == {"seed_pure": "reject", "seed_signif": "edit", "seed_minor": None}


def test_an_edit_must_name_a_tier(run_store):
    seeded = seed.seed_theme_run(run_store, "tax_seed", seed.DEFAULT_MATCHES)
    client = _client(run_store)
    for edited in (None, {"value": "banana"}, {"other": "High"}):
        res = client.post(f"/api/themes/runs/{seeded['run_id']}/review", json={"item_key": "seed_pure:a1", "decision": "edit", "edited_value": edited})
        assert res.status_code == 422, edited
    assert run_store.read_decisions(seeded["run_id"]) == []


def test_a_viewer_cannot_decide(run_store):
    seeded = seed.seed_theme_run(run_store, "tax_seed", seed.DEFAULT_MATCHES)
    res = _client(run_store, "viewer").post(f"/api/themes/runs/{seeded['run_id']}/review", json={"item_key": "seed_pure:a1", "decision": "approve"})
    assert res.status_code == 403
    assert run_store.read_decisions(seeded["run_id"]) == []
