"""Task files over HTTP and the plans drafted from them (spec task-files, slice 1)."""
from __future__ import annotations

import hashlib

import pytest
from fastapi.testclient import TestClient

from arp.api.auth import Principal, authorize, current_user
from arp.api.main import app
from arp.orchestration.plan_planner import SYSTEM, step_schemas
from arp.orchestration.plan_store import PlanStore
from tests.plan_fixtures import plan, planned, step
from tests.task_fixtures import FILE, FILE_STEPS, STEPS, WHO, file_step, task_plan

FIFTH = FILE + "5. Report it.\n"


@pytest.fixture
def client(pg, fake_llm, monkeypatch):
    def answers(*task_plans, **script):
        llm = fake_llm({"TaskPlan": list(task_plans), **script})
        monkeypatch.setattr("arp.api.deps.get_llm_client", lambda: llm)
        return llm

    c = TestClient(app)
    c.answers = answers
    return c


def _task(client, text: str = FILE) -> str:
    return client.post("/api/tasks", json={"text": text}).json()["task_id"]


def _drafted(client) -> tuple[str, dict]:
    client.answers(task_plan())
    task_id = _task(client)
    answer = client.post(f"/api/tasks/{task_id}/plan")
    assert answer.status_code == 201, answer.text
    return task_id, answer.json()


def test_a_file_is_stored_and_read_in_every_version(client):  # AC-1, AC-8 to AC-11
    created = client.post("/api/tasks", json={"text": FILE})
    body = created.json()
    assert (created.status_code, body["name"], body["version"], body["steps"], body["text"]) == (201, "Collect climate data", 1, FILE_STEPS, FILE)
    url = f"/api/tasks/{body['task_id']}"
    same = client.post(f"{url}/versions", json={"text": FILE})
    assert (same.status_code, same.json()["detail"]) == (409, "This is already the newest version.")
    second = client.post(f"{url}/versions", json={"text": FIFTH})
    assert (second.status_code, second.json()["version"], len(second.json()["steps"])) == (201, 2, 5)
    assert client.get(f"{url}?version=1").json() == body and client.get(url).json() == second.json()
    for missing in ("/api/tasks/task_000000000000", f"{url}?version=3"):
        assert (client.get(missing).status_code, client.get(missing).json()["detail"]) == (404, "Unknown task.")
    refused = client.post(f"{url}/versions", json={"text": "no name"})
    assert refused.status_code == 422 and refused.json()["detail"].startswith("The file needs a name")
    assert client.post("/api/tasks/task_000000000000/versions", json={"text": FILE}).status_code == 404


def test_a_viewer_reads_and_does_not_write(client, monkeypatch):  # AC-12, AC-13
    task_id = _task(client)
    monkeypatch.delitem(app.dependency_overrides, authorize)  # the real check, which conftest.py turns off
    app.dependency_overrides[current_user] = lambda: Principal(user_id="v", name="v", role="viewer")
    assert client.get(f"/api/tasks/{task_id}").status_code == 200
    assert client.post("/api/tasks", json={"text": FILE}).status_code == 403
    assert client.post(f"/api/tasks/{task_id}/plan").status_code == 403


def test_a_plan_from_a_task_says_who_does_each_step_of_its_version(client):  # AC-14 to AC-17
    task_id, drafted = _drafted(client)
    assert (drafted["status"], drafted["brief"], [s["kind"] for s in drafted["dry_run"]]) == ("draft", "Collect climate data", ["read_reports", "list_gaps"])
    assert drafted["task"] == {"task_id": task_id, "name": "Collect climate data", "version": 1,
                               "file_steps": [{**w, "text": t} for w, t in zip(WHO, FILE_STEPS, strict=True)]}
    client.post(f"/api/tasks/{task_id}/versions", json={"text": FIFTH})
    assert client.get(f"/api/plans/{drafted['id']}").json()["task"] == drafted["task"]
    other = _task(client)
    rows = client.get("/api/tasks").json()
    assert [(r["task_id"], r["version"], r["steps"], r["plan_id"], r["plan_status"]) for r in rows] == [
        (other, 1, 4, None, None), (task_id, 2, 5, drafted["id"], "draft")]


def test_the_model_sees_the_file_the_projects_and_the_two_step_kinds(client):
    llm = client.answers(task_plan())
    client.post(f"/api/tasks/{_task(client)}/plan")
    assert "- read_reports: {" in llm.systems[0] and "- list_gaps: {" in llm.systems[0] and "{schemas}" not in llm.systems[0]
    assert FILE in llm.prompts[0] and "- esg: ESG, 0 companies, no schema" in llm.prompts[0]


@pytest.mark.parametrize(("bad", "line"), [
    (task_plan(file_steps=WHO[:3]), "file step 4 is missing"),
    (task_plan(file_steps=[*WHO, WHO[3]]), "file step 4 is named 2 times"),
    (task_plan(file_steps=[*WHO, file_step(5, "person")]), "the file has no step 5"),
    (task_plan(file_steps=[file_step(1, "arp"), *WHO[1:]]), 'file step 1: "arp" names at least one step'),  # AC-21
    (task_plan(file_steps=[*WHO[:2], file_step(3, "person"), WHO[3]]), "no file step names the plan step g"),  # AC-22
    (task_plan(file_steps=[*WHO[:3], file_step(4, "missing", "g")]), '"missing" names no step of the plan'),
    (task_plan(file_steps=[*WHO[:3], file_step(4, "arp", "x")]), "the plan has no step x"),
    (task_plan(file_steps=[*WHO[:3], file_step(4, "missing", note="n" * 201)]), "the note is longer than 200 characters"),
    (task_plan(steps=[step("r", "read_reports", project_id="nope"), STEPS[1]]), 'Unknown Argus project "nope".'),  # AC-24
])
def test_a_wrong_answer_is_asked_again_once_and_then_refused(client, pg, bad, line):  # AC-19
    llm = client.answers(bad, bad)
    answer = client.post(f"/api/tasks/{_task(client)}/plan")
    assert answer.status_code == 422 and line in answer.json()["detail"]
    assert len(llm.calls) == 2 and line in llm.prompts[1] and PlanStore(pg).list() == []


def test_a_right_second_answer_makes_the_plan(client):  # AC-20
    client.answers(task_plan(file_steps=WHO[:3]), task_plan())
    assert client.post(f"/api/tasks/{_task(client)}/plan").status_code == 201


def test_a_task_arp_cannot_do_makes_no_plan_and_is_not_asked_again(client, pg):  # AC-23
    llm = client.answers(task_plan([], [file_step(n, "missing") for n in range(1, 5)]))
    answer = client.post(f"/api/tasks/{_task(client)}/plan")
    assert (answer.status_code, answer.json()["detail"]) == (422, "ARP cannot do any step of this task yet.")
    assert len(llm.calls) == 1 and PlanStore(pg).list() == []


def test_a_step_taken_out_of_the_plan_leaves_its_file_step_missing(client):  # AC-37, AC-38
    _, drafted = _drafted(client)
    url = f"/api/plans/{drafted['id']}"
    refused = client.put(url, json={"script": plan(step("r", "read_reports", project_id="nope"))})
    assert refused.status_code == 422 and "nope" in refused.json()["detail"]
    assert client.put(url, json={"script": plan(STEPS[0])}).status_code == 200
    who = [(f["who"], f["plan_steps"], f["note"]) for f in client.get(url).json()["task"]["file_steps"]]
    assert who == [("arp", ["r"], "why"), ("person", [], "why"), ("missing", [], "Removed from the plan."), ("missing", [], "why")]


def test_a_change_in_words_keeps_the_file_steps_and_sees_the_file(client):  # AC-39
    task_id, drafted = _drafted(client)
    client.post(f"/api/tasks/{task_id}/versions", json={"text": FIFTH})
    every = planned(step("r", "read_reports", project_id="esg", scope="all"), STEPS[1])
    llm = client.answers(PlanSteps=[every])
    revised = client.post(f"/api/plans/{drafted['id']}/revise", json={"instruction": "Read everything again."})
    assert revised.status_code == 200, revised.text
    after = client.get(f"/api/plans/{drafted['id']}").json()
    assert (after["status"], after["dry_run"][0]["params"]["scope"], after["task"]) == ("draft", "all", drafted["task"])
    assert "- read_reports: {" in llm.systems[0] and FILE in llm.prompts[0] and "Report it." not in llm.prompts[0]


def test_a_failed_plan_is_planned_again_with_the_file(client, pg):
    _, drafted = _drafted(client)
    PlanStore(pg).set_status(drafted["id"], "failed", error="boom")
    llm = client.answers(PlanSteps=[planned(STEPS[1])])
    assert client.post(f"/api/plans/{drafted['id']}/replan").status_code == 200
    assert "- read_reports: {" in llm.systems[0] and FILE in llm.prompts[0]


def test_a_plan_from_a_question_has_no_task_and_may_read_a_project(client, pg):  # AC-41, AC-51
    plan_id = PlanStore(pg).create("b", plan(STEPS[1]))
    assert client.get(f"/api/plans/{plan_id}").json()["task"] is None
    assert client.put(f"/api/plans/{plan_id}", json={"script": plan(STEPS[0])}).status_code == 200


def test_the_instructions_for_a_plan_from_a_question_did_not_change():  # AC-40: the hash of main before task files (d342a6e8)
    system = SYSTEM.replace("{schemas}", step_schemas())
    assert hashlib.sha256(system.encode()).hexdigest() == "01b6319f4ec4adeed080ee26303c5ef3db8d308019271525c32a8552d3019f1c"
