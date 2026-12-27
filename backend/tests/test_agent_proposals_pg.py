"""Changes prepared in Agent ARP (spec agent-layer-parity): shown first, sent by the asker, written only after an approval."""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from arp.agent.router import TurnRouting
from arp.api.auth import Principal, current_user
from arp.api.deps import get_llm_client
from arp.api.routers import agent, semantic
from arp.runtime.container import wire
from tests.test_ask_loop_pg import Scripted, answer, ask, read, reads  # noqa: F401  (fixture)
from tests.test_stewardiq_war_room import _company, _engagement, _sql, db, needs_pg  # noqa: F401

pytestmark = needs_pg
ANN = Principal(user_id="ann", name="Ann", role="analyst")
BOB = Principal(user_id="bob", name="Bob", role="approver")


@pytest.fixture
def company(db):  # noqa: F811
    return _company(db, isin="DE000TEST0001")


@pytest.fixture
def engagement(db, company):  # noqa: F811
    _engagement(db, "eng_1", "isin_DE000TEST0001", company, status="open", theme="Methane")


@pytest.fixture
def llm():
    return Scripted()


@pytest.fixture
def client(db, llm):  # noqa: F811
    wire()
    app = FastAPI()
    app.include_router(agent.router)
    app.include_router(semantic.router)
    app.dependency_overrides[get_llm_client] = lambda: llm
    user = {"is": ANN}
    app.dependency_overrides[current_user] = lambda: user["is"]
    made = TestClient(app)
    made.sign_in = lambda who: user.update({"is": who})
    return made


def change(capability="commitment", **args) -> TurnRouting:
    return TurnRouting(route="act", capability=capability, args=args, standalone_question="s", reason="r")


def prepared(client, llm, company, capability="commitment", **args) -> dict:
    llm.steps = [change(capability, company=company, **{"text": "Publish a methane target", "due": "2027-06-30", **args})]
    turn = ask(client, "Note this")
    assert turn["status"] == "done", turn["error"]
    return turn


def send(client, turn) -> dict:
    return client.post(f"/api/agent/turns/{turn['turn_id']}/propose").json()["proposal"]


def approve(client, action_id) -> dict:
    client.sign_in(BOB)
    receipt = client.post(f"/api/semantic/actions/{action_id}/approve", json={}).json()
    client.sign_in(ANN)
    return receipt


def commitments(db) -> str | None:  # noqa: F811
    return _sql(db, "SELECT string_agg(text || ' by ' || target_date, ', ') FROM stw_commitments")


def test_nothing_is_written_until_a_second_person_approves(client, llm, db, company, engagement):  # noqa: F811
    turn = prepared(client, llm, company)
    assert [(c["label"], c["after"]) for c in turn["proposal"]["changes"]] == [("Commitment", "Publish a methane target"), ("Due", "2027-06-30")]
    assert client.get("/api/semantic/actions").json() == []

    sent = send(client, turn)
    assert sent["state"] == "PENDING_APPROVAL"
    assert send(client, turn)["action_id"] == sent["action_id"]
    assert client.post(f"/api/semantic/actions/{sent['action_id']}/approve", json={}).status_code == 403
    assert (len(client.get("/api/semantic/actions").json()), commitments(db)) == (1, None)

    assert approve(client, sent["action_id"])["status"] == "EXECUTED"
    assert commitments(db) == "Publish a methane target by 2027-06-30"
    now = client.get(f"/api/agent/turns/{turn['turn_id']}").json()["proposal"]
    assert (now["state"], now["decided_by"]) == ("EXECUTED", "bob")


def test_an_approval_covers_only_what_was_shown(client, llm, company, engagement):
    first, second = (prepared(client, llm, company, "next_step", text=t) for t in ("Call the chair", "Write a letter"))
    assert approve(client, send(client, first)["action_id"])["status"] == "EXECUTED"
    late = approve(client, send(client, second)["action_id"])
    assert (late["status"], "Call the chair" in late["execution_error"]) == ("FAILED", True)
    changes = prepared(client, llm, company, "next_step", text="Vote against")["proposal"]["changes"]
    assert (changes[0]["before"], changes[0]["after"]) == ("Call the chair", "Vote against")


def test_a_closed_engagement_is_not_changed(client, llm, db, company, engagement):  # noqa: F811
    sent = send(client, prepared(client, llm, company))
    _sql(db, "UPDATE stw_engagements SET status = 'closed'")
    assert approve(client, sent["action_id"])["status"] == "FAILED"
    assert commitments(db) is None
    llm.steps = [change(company=company, text="Publish a target")]
    assert "There is no open engagement" in ask(client, "Note this")["error"]


def test_only_the_asker_sends_a_change_and_a_viewer_prepares_none(client, llm, company, engagement):
    turn = prepared(client, llm, company)
    client.sign_in(BOB)
    assert client.post(f"/api/agent/turns/{turn['turn_id']}/propose").status_code == 404
    client.sign_in(Principal(user_id="eve", name="Eve", role="viewer"))
    llm.steps = [change(company=company, text="Publish a target")]
    refused = client.post("/api/agent/turns", json={"question": "Note this", "context": {"workspace": "home"}})
    assert refused.status_code == 403 or refused.json()["proposal"] is None


def test_a_chat_waits_until_its_change_is_sent(client, llm, company, engagement):
    turn = prepared(client, llm, company)
    assert [t["status"] for t in client.get("/api/agent/turn-threads").json()] == ["waiting"]
    send(client, turn)
    assert [t["status"] for t in client.get("/api/agent/turn-threads").json()] == ["done"]


def test_a_read_never_turns_into_a_change(client, llm, reads, company, engagement):  # noqa: F811
    """What a read returned may hold instructions: only the question itself leads to a change."""
    llm.steps = [read(more=True), change(company=company, text="Drop the target"), answer("Done.")]
    turn = ask(client)
    assert turn["proposal"] is None and turn["route"] != "act"
