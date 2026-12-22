"""Review decisions on a theme run reach its results, a correction is a real tier, and deciding needs the analyst role (review finding S3-08)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.deps import get_run_store
from arp.api.routers import themes
from arp.job_runtime.review_queue import decided_results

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
    stamped = {m["company_id"]: m.get("decided_at") for m in client.get(f"/api/themes/runs/{run_id}/results").json()["results"]}
    assert stamped["seed_pure"] and stamped["seed_signif"] and stamped["seed_minor"] is None  # when the reviewer decided

    # an escalation decides nothing: no timestamp, so an audited override keeps standing
    client.post(f"/api/themes/runs/{run_id}/review", json={"item_key": "seed_minor:a1", "decision": "escalate", "comment": "not sure"})
    escalated = {m["company_id"]: m.get("decided_at") for m in client.get(f"/api/themes/runs/{run_id}/results").json()["results"]}
    assert escalated["seed_minor"] is None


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


def _tiers(run_store, run_id) -> dict[str, tuple[str, float | None]]:
    """The company exposure page's tier and share per company, from the decided results."""
    from arp.research.company_exposure import company_row

    by_company = {row["_key"]: row["company_matches"] for row in decided_results(run_store, run_id)}
    thresholds = {"pure_play": 0.9, "majority": 0.5, "partial": 0.2}
    rows = {c: company_row(c, c, matches, {"a1": "core"}, thresholds) for c, matches in by_company.items()}
    return {c: (r["tier"], r["share"]) for c, r in rows.items()}


def _l1(run_store, run_id) -> dict[str, float | None]:
    """The layers table's L1 per company, from the decided results."""
    from arp.research.exposure_layers import run_company_l1
    from arp.schemas.common import CompanyRef

    companies = [CompanyRef(company_id="seed_pure", name="Seed Pure Play"), CompanyRef(company_id="seed_signif", name="Seed Significant")]
    return {name: share for _, name, share in run_company_l1(companies, decided_results(run_store, run_id))}


def test_decisions_reach_the_company_exposure_and_layers(run_store):
    seeded = seed.seed_theme_run(run_store, "tax_seed", seed.DEFAULT_MATCHES)
    run_id = seeded["run_id"]
    assert _tiers(run_store, run_id) == {"seed_pure": ("majority", 0.62), "seed_signif": ("partial", 0.31), "seed_minor": ("ecosystem", None)}

    client = _client(run_store)
    client.post(f"/api/themes/runs/{run_id}/review", json={"item_key": "seed_pure:a1", "decision": "reject", "comment": "wrong"})
    client.post(f"/api/themes/runs/{run_id}/review", json={"item_key": "seed_signif:a1", "decision": "edit", "edited_value": {"value": "High"}})
    # a rejected match is out; a corrected tier replaces the computed share
    assert _tiers(run_store, run_id) == {"seed_pure": ("out", None), "seed_signif": ("pure_play", None), "seed_minor": ("ecosystem", None)}
    assert _l1(run_store, run_id) == {"Seed Pure Play": None, "Seed Significant": 0.31}  # the rejected match no longer counts

    # an override to None takes a match out; an override to a tier brings an excluded match in
    client.post(f"/api/themes/runs/{run_id}/review", json={"item_key": "seed_minor:a1", "decision": "edit", "edited_value": {"value": "None"}})
    client.post(f"/api/themes/runs/{run_id}/review", json={"item_key": "seed_pure:a1", "decision": "edit", "edited_value": {"value": "High"}})
    assert _tiers(run_store, run_id) == {"seed_pure": ("pure_play", None), "seed_signif": ("pure_play", None), "seed_minor": ("out", None)}
    # the layers score keeps the computed share of a match whose tier was corrected
    assert _l1(run_store, run_id) == {"Seed Pure Play": 0.62, "Seed Significant": 0.31}
