"""Plan templates: saving a plan as one (spec agent-panel-code-mode AC-17 to AC-19)."""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.routers import plans
from arp.orchestration.plan_store import PlanStore, TemplateNotFound
from tests.plan_fixtures import plan, ref, step, universe


def _script(source="<S>", schema="s"):
    return plan(universe(source=source), step("e", "extraction", universe_run_id=ref("u"), schema_id=schema))


SCRIPT = _script()


@pytest.fixture
def store(pg):
    return PlanStore(pg)


@pytest.fixture
def client(store):
    app = FastAPI()
    app.include_router(plans.router)
    app.dependency_overrides[plans.plan_store] = lambda: store
    app.dependency_overrides[current_user] = lambda: Principal(user_id="alice", name="alice", role="approver")
    with TestClient(app) as c:
        yield c


def _approved(store, script=SCRIPT) -> str:
    plan_id = store.create("b", script)
    store.approve(plan_id, "alice")
    return plan_id


def test_save_approved_plan(client, store):  # AC-17
    plan_id = _approved(store)
    res = client.post(f"/api/plans/{plan_id}/template", json={"name": "grid_ac17"})
    assert res.status_code == 200
    body = res.json()
    assert (body["name"], body["version"], body["source_plan_id"], body["created_by"]) == \
        ("grid_ac17", 1, plan_id, "alice")
    assert body["script"] == SCRIPT


def test_done_plan_can_be_saved(client, store):
    plan_id = store.create("b", SCRIPT)
    store.set_status(plan_id, "done")
    assert client.post(f"/api/plans/{plan_id}/template", json={"name": "t"}).status_code == 200


def test_second_save_is_version_2_and_first_unchanged(client, store):  # AC-18
    first = _approved(store)
    other = _script(schema="s2")
    client.post(f"/api/plans/{first}/template", json={"name": "grid_ac18"})
    body = client.post(f"/api/plans/{_approved(store, other)}/template", json={"name": "grid_ac18"}).json()
    assert body["version"] == 2
    assert store.template("grid_ac18", 1)["script"] == SCRIPT
    assert store.template("grid_ac18")["script"] == other  # newest when omitted


def test_draft_plan_cannot_be_saved(client, store):  # AC-19
    plan_id = store.create("b", SCRIPT)
    res = client.post(f"/api/plans/{plan_id}/template", json={"name": "grid_ac19"})
    assert res.status_code == 409
    assert res.json() == {"detail": "only an approved or done plan can be saved as a template"}
    with pytest.raises(TemplateNotFound):
        store.template("grid_ac19")
