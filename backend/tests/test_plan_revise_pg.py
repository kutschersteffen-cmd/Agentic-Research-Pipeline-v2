"""A person changes a draft plan in words (Agent ARP): the planner rewrites its steps, the plan stays a draft."""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.api.auth import Principal, current_user
from arp.api.routers import plans
from arp.orchestration.plan_store import PlanNotRevisable, PlanStore
from tests.plan_fixtures import plan, planned, ref, step, universe

STEPS = [universe(), step("e", "extraction", universe_run_id=ref("u"), schema_id="green_capex")]
CHANGED = planned(*STEPS, step("d", "report_render", source_ids=[ref("e")]))
BAD = planned(step("x", "no_such_kind"))


@pytest.fixture
def store(pg):
    return PlanStore(pg)


@pytest.fixture
def client(store, fake_llm, monkeypatch):
    app = FastAPI()
    app.include_router(plans.router)
    app.dependency_overrides[plans.plan_store] = lambda: store
    app.dependency_overrides[current_user] = lambda: Principal(user_id="alice", name="alice", role="approver")
    monkeypatch.setattr(plans, "_context", lambda: "CONTEXT")
    monkeypatch.setattr(plans, "_check_planned", lambda steps: [])

    def use(*outputs):
        llm = fake_llm({"PlanSteps": list(outputs)})
        monkeypatch.setattr("arp.api.deps.get_llm_client", lambda: llm)
        return llm
    with TestClient(app) as c:
        c.use_llm = use
        yield c


def _revise(client, plan_id, instruction="add a report"):
    return client.post(f"/api/plans/{plan_id}/revise", json={"instruction": instruction})


def test_a_change_in_words_keeps_the_plan_a_draft_and_files_the_old_steps(client, store):
    llm = client.use_llm(CHANGED)
    plan_id = store.create("capex", plan(*STEPS))
    r = _revise(client, plan_id)
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["status"], body["version"], [s["kind"] for s in body["dry_run"]]) == (
        "draft", 2, ["universe_build", "extraction", "report_render"])
    [old] = body["previous_scripts"]
    assert (old["instruction"], old["replanned_by"], old["script"], old["version"]) == ("add a report", "alice", plan(*STEPS), 1)
    prompt = llm.prompts[0]
    assert "add a report" in prompt and "green_capex" in prompt and "CONTEXT" in prompt


def test_a_change_without_words_never_reaches_the_planner(client, store):
    llm = client.use_llm(CHANGED)
    assert _revise(client, store.create("capex", plan(*STEPS)), "  \n ").status_code == 422
    assert llm.prompts == []


@pytest.mark.parametrize("status", ["approved", "running", "awaiting_review", "done", "failed", "cancelled"])
def test_only_a_draft_can_be_changed_in_words(client, store, status):
    llm = client.use_llm(CHANGED)
    plan_id = store.create("capex", plan(*STEPS))
    store.set_status(plan_id, status)
    assert _revise(client, plan_id).status_code == 409
    assert llm.calls == []


@pytest.mark.parametrize("answers, reason", [((BAD, BAD), "no_such_kind"), ((planned(*STEPS), planned(*STEPS)), "stayed the same")])
def test_steps_that_do_not_work_or_did_not_change_leave_the_plan_as_it_was(client, store, answers, reason):
    client.use_llm(*answers)
    plan_id = store.create("capex", plan(*STEPS))
    r = _revise(client, plan_id)
    assert r.status_code == 422 and reason in r.json()["detail"]
    now = store.get(plan_id)
    assert (now["version"], now["script"], now["previous_scripts"]) == (1, plan(*STEPS), [])


def test_a_plan_approved_while_the_planner_wrote_is_not_changed(store):
    plan_id = store.create("capex", plan(*STEPS))
    store.approve(plan_id, "bob")
    with pytest.raises(PlanNotRevisable):
        store.revise(plan_id, 1, plan(universe()), "only the companies")
    assert store.get(plan_id)["status"] == "approved"
