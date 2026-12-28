"""A company analysis from the question to the decision in the Inbox (spec analyst-assignment)."""
import io

import pytest
from docx import Document

from arp.agent import assignment
from arp.agent.assignment import AssignmentText, SourcedSentence
from arp.api.auth import Principal, current_user
from arp.api.routers import agent_audit, agent_export, inbox
from arp.db.companies import resolve
from arp.db.session import transaction
from arp.platform.llm.base import LLMUsage
from arp.runtime.job_kinds import register_job_kinds
from tests import test_agent_explorations_pg as explorations
from tests import test_agent_turns_pg as turns_tests
from tests.test_agent_turns_pg import routing, run_agent_jobs
from tests.test_assignment import Data

client, llm = turns_tests.client, turns_tests.llm
standins, sandbox_service = explorations.standins, explorations.sandbox_service
MODEL_TEXT = AssignmentText(sentences=[SourcedSentence(text="Copper prices may fall.", sources=[1])])


@pytest.fixture
def desk(client, llm, pg, monkeypatch):
    register_job_kinds()
    for router in (inbox.router, agent_export.router, agent_audit.router):
        client.app.include_router(router)
    with transaction() as s:
        resolve(s, [("CIK", "1")], name="Alpha Steel Inc", allow_create=True)
    monkeypatch.setattr(assignment, "run_read", Data(figures=False))
    llm.asked = []

    async def answer(*, system, prompt, output_model, _routed=llm.complete_structured, **kw):
        if output_model is not AssignmentText:
            return await _routed(system=system, prompt=prompt, output_model=output_model, **kw)
        llm.asked.append(prompt)
        return MODEL_TEXT, LLMUsage(input_tokens=1, output_tokens=1, provider="fake")

    llm.complete_structured = answer
    return client


def as_(desk, name, role="approver"):
    desk.app.dependency_overrides[current_user] = lambda: Principal(user_id=name, name=name, role=role)
    return desk


def analysis(desk, llm, pg, company="Alpha Steel"):
    llm.routings = [routing("assignment", args={"company": company})]
    turn = as_(desk, "alice", "analyst").post("/api/agent/turns", json={"question": f"Company analysis of {company}", "context": {"workspace": "home"}}).json()
    run_agent_jobs(pg)
    return turn


def part(desk, turn):
    return desk.get("/api/inbox/part", params={"task": f"assignment:{turn['turn_id']}"})


def decide(desk, turn, verb, **body):
    return desk.post("/api/inbox/decisions", json={"task": f"assignment:{turn['turn_id']}", "verb": verb, "etag": body.pop("etag", None) or part(desk, turn).json().get("etag", ""), **body})


def thread(desk, turn):
    return as_(desk, "alice", "analyst").get(f"/api/agent/turn-threads/{turn['thread_id']}").json()


def test_an_approver_approves_and_the_asker_sees_who_did(desk, llm, pg):  # AC-6, AC-11, AC-12
    turn = analysis(desk, llm, pg)
    assert turn["status"] == "running"
    [done] = thread(desk, turn)
    assert desk.get("/api/agent/turn-threads").json()[0]["status"] == "waiting"
    assert (done["route"], done["status"], done["assignment"]["state"], done["assignment"]["company"]) == ("assignment", "done", "to_approve", "Alpha Steel Inc")
    [task] = as_(desk, "bob").get("/api/inbox").json()["you"]
    assert (task["title"], task["workspace"]) == ("Company analysis: Alpha Steel Inc", "Agent ARP")
    shown = part(desk, turn).json()
    assert [s["title"] for s in shown["sections"]][:2] == ["Summary", "Key figures"] and shown["sections"][0]["lines"] == ["Copper prices may fall. [Key figures]"]
    assert shown["sections"][-1]["title"] == "Sources" and "“Copper prices may fall.”" in shown["sections"][-1]["lines"][-1]  # the approver can check it
    assert decide(desk, turn, "approve").json()["label"] == "Approved"
    assert desk.get("/api/inbox").json()["you"] == []
    assert decide(desk, turn, "send_back", reason="x").status_code == 404
    [approved] = thread(desk, turn)
    assert (approved["assignment"]["state"], approved["assignment"]["decided_by"]) == ("approved", "bob")
    for body, line in ((done, "Draft, not approved."), (approved, f"Approved by bob on {approved['assignment']['decided_at'][:10]}.")):
        file = desk.post("/api/agent/turns/export/docx", json={k: body[k] for k in ("question", "route", "narrative", "result", "assignment")})
        assert file.status_code == 200, file.text
        text = "\n".join(p.text for p in Document(io.BytesIO(file.content)).paragraphs)
        assert line in text and ("Draft, not approved." in text) == (line == "Draft, not approved.")


def test_sent_back_with_a_remark_arp_writes_a_new_version(desk, llm, pg):  # AC-10
    turn = analysis(desk, llm, pg)
    as_(desk, "bob")
    refused = decide(desk, turn, "send_back")
    assert (refused.status_code, refused.json()["detail"]) == (422, "Write a reason")
    llm.asked.clear()
    assert decide(desk, turn, "send_back", reason="Say more about copper").status_code == 200
    run_agent_jobs(pg)
    first, second = thread(desk, turn)
    assert second["question"] == "Company analysis of Alpha Steel Inc, new version. Remark: Say more about copper"
    assert (first["assignment"]["state"], first["assignment"]["decision_note"]) == ("sent_back", "Say more about copper")
    assert (second["status"], second["assignment"]["state"], second["assignment"]["remark"]) == ("done", "to_approve", "Say more about copper")
    assert len(llm.asked) == 3 and all("Say more about copper" in p for p in llm.asked)
    assert [t["id"] for t in as_(desk, "bob").get("/api/inbox").json()["you"]] == [f"assignment:{second['turn_id']}"]


def test_neither_the_asker_nor_an_analyst_decides(desk, llm, pg):  # AC-9
    turn = analysis(desk, llm, pg)
    for who, role in (("alice", "approver"), ("carol", "analyst")):
        assert decide(as_(desk, who, role), turn, "approve").status_code == 403


def test_one_person_alone_approves_their_own_in_the_dev_sign_in(desk, llm, pg):
    turn = analysis(desk, llm, pg)
    desk.app.dependency_overrides[current_user] = lambda: Principal(user_id="alice", name="alice", role="approver", approves_own=True)
    assert decide(desk, turn, "approve").json()["label"] == "Approved"


def test_a_name_that_fits_two_companies_asks_before_anything_starts(desk, llm, pg):  # AC-8
    with transaction() as s:
        for name, cik in (("Nordex Wind SE", "4"), ("Nordex Marine SE", "5")):
            resolve(s, [("CIK", cik)], name=name, allow_create=True)
    turn = analysis(desk, llm, pg, "Nordex")
    assert (turn["status"], sorted(turn["choice"]["names"])) == ("failed", ["Nordex Marine SE", "Nordex Wind SE"])


def test_an_unknown_company_starts_nothing(desk, llm, pg):
    turn = analysis(desk, llm, pg, "Zzyzx")
    assert (turn["status"], turn["error"]) == ("failed", 'No company matches "Zzyzx".')


def test_the_audit_trail_shows_every_read_and_the_decision(desk, llm, pg):
    turn = analysis(desk, llm, pg)
    decide(as_(desk, "bob"), turn, "approve")
    view = as_(desk, "alice", "analyst").get(f"/api/agent/turns/{turn['turn_id']}/audit").json()
    trail = view["trail"]
    assert view["unchanged"] is True and trail["complete"] is True
    titles = [s["title"] for s in trail["steps"]]
    assert titles[:2] == ["The question", "Choose what to read"] and titles[-2:] == ["Write the answer", "Check the numbers"]
    assert {"Read the annual report", "Listed the SEC filings"} <= set(titles)
    assert trail["steps"][1]["by"] == "rule" and "Every company analysis makes the same reads" in trail["steps"][1]["text"]
    assert [e["label"] for e in view["later"]] == ["Approved by"] and view["later"][0]["value"].startswith("bob, ")
    assert as_(desk, "bob").get(f"/api/agent/turns/{turn['turn_id']}/audit").status_code == 404
