"""A data state in the Inbox (spec `data-hub`, decision 26)."""

from __future__ import annotations

import pytest

from arp.api.auth import authorize
from arp.api.main import app
from tests.data_hub_helpers import ALONE, ANALYST, APPROVER, OLD, SAP, SIEMENS, data_hub, holdings_file


@pytest.fixture
def hub(pg, monkeypatch):
    monkeypatch.setenv("ARP_POSTGRES_DSN", pg)
    app.dependency_overrides[authorize] = lambda: None
    with data_hub(pg) as hub:
        yield hub
    app.dependency_overrides.pop(authorize, None)


def load(hub, **form) -> str:
    rows = [(SIEMENS, "Siemens", 70), (SAP, "SAP", 30)]
    hub.act_as(ANALYST).load(holdings_file(P1=rows, P2=rows), **form)
    return hub.new_id()


def inbox(hub, who, side="you") -> list[dict]:
    answer = hub.act_as(who).client.get("/api/inbox")
    assert answer.status_code == 200, answer.text
    return [t for t in answer.json()[side] if t["workspace"] == "Data Hub"]


def part(hub, who, task: str) -> dict:
    key = hub.act_as(who).client.get("/api/inbox/task", params={"id": task}).json()["parts"][0]["key"]
    return hub.client.get("/api/inbox/part", params={"task": task, "key": key}).json()


def decide(hub, who, task: str, verb: str, **body):
    etag = body.pop("etag", None) or part(hub, who, task)["etag"]
    return hub.act_as(who).client.post("/api/inbox/decisions", json={"task": task, "key": "-", "verb": verb, "etag": etag, **body})


def test_a_waiting_state_is_released_in_the_inbox(hub):
    state_id = load(hub)
    hub.step(state_id, "send", note="Month end")
    [task] = inbox(hub, APPROVER)
    assert (task["title"], task["why"]) == ("Release the data state of 30 Nov 2026", "Ann sent it, a second person releases it")
    assert (task["can_decide"], task["href"]) == (True, "#/release")
    [own] = inbox(hub, ANALYST, "waiting")
    assert own["waits_for"] == "A second person" and inbox(hub, ALONE)[0]["why"] == "You decide this alone."
    shown = part(hub, APPROVER, task["id"])
    assert [b["label"] for b in shown["buttons"]] == ["Release", "Send back"]
    sections = {s["title"]: s["lines"] for s in shown["sections"]}
    assert sections["What it brings"] == ["P1, 30 Nov 2026, file.csv", "P2, 30 Nov 2026, file.csv"]
    assert sections["Value per portfolio"] == ["P1: €\u00a0100,000, +0.0 %", "P2: €\u00a0100,000, +0.0 %"]
    assert sections["Still undecided"] == ["2 companies have no ESG data"]
    answer = decide(hub, APPROVER, task["id"], "approve")
    assert (answer.status_code, answer.json()["label"], answer.json()["reopen"]) == (200, "Released", False)
    hub.work()
    assert hub.state()["in_use"]["released_by"] == "Bea" and inbox(hub, APPROVER) == []
    [done] = [r for r in hub.act_as(APPROVER).client.get("/api/inbox/done").json()["rows"]]
    assert (done["label"], done["reopen"], done["workspace"]) == ("Released", False, "Data Hub")
    reopened = hub.client.post("/api/inbox/reopen", json={"task": task["id"], "key": "-"})
    assert (reopened.status_code, reopened.json()["detail"]) == (409, "Already used elsewhere. Change it in Data Hub.")


def test_a_state_sent_back_is_a_task_of_its_sender_each_time(hub):
    state_id = load(hub)
    hub.step(state_id, "send")
    task = f"data_state:{state_id}"
    old = part(hub, APPROVER, task)["etag"]
    assert decide(hub, APPROVER, task, "send_back").status_code == 422
    assert decide(hub, APPROVER, task, "send_back", reason="Check P1").status_code == 200
    [returned] = inbox(hub, ANALYST)
    assert (returned["title"], returned["why"]) == ("Sent back: State of 30 Nov 2026", "Check P1")
    assert decide(hub, ANALYST, returned["id"], "got_it").status_code == 200
    assert inbox(hub, ANALYST) == [] and inbox(hub, APPROVER) == []

    hub.step(state_id, "send")
    stale = decide(hub, APPROVER, task, "approve", etag=old)
    assert (stale.status_code, stale.json()["detail"]) == (409, "This changed in the meantime. Check it again.")
    hub.step(state_id, "send-back", APPROVER, reason="Again")  # on the page Release
    assert [t["why"] for t in inbox(hub, ANALYST)] == ["Again"]
    hub.step(state_id, "send")
    assert [t for t in inbox(hub, ANALYST) if t["title"].startswith("Sent back")] == []


def test_going_back_is_decided_in_the_inbox(hub):
    hub.release(load(hub))
    state_id = hub.release(load(hub, as_of="2026-12-15"))
    hub.step(state_id, "go-back", reason="Wrong file")
    [task] = inbox(hub, APPROVER)
    assert (task["title"], task["why"]) == ("Go back to the state of 30 Nov 2026", "Ann asked for it, a second person decides")
    assert decide(hub, APPROVER, task["id"], "send_back", reason="It is right").status_code == 200
    [refused] = inbox(hub, ANALYST)
    assert (refused["title"], refused["why"]) == ("Sent back: Go back from the state of 15 Dec 2026", "It is right")
    hub.step(state_id, "go-back", reason="Really")
    assert [b["label"] for b in part(hub, APPROVER, task["id"])["buttons"]] == ["Go back", "Send back"]
    assert decide(hub, APPROVER, task["id"], "approve").json()["label"] == "Went back"
    assert hub.state()["in_use"]["as_of"] == "2026-11-30" and hub.state()["new"]["as_of"] > OLD


def test_it_is_only_there_for_people_who_may_see_holdings(hub):
    state_id = load(hub)
    hub.step(state_id, "send")
    blind = APPROVER.model_copy(update={"roles": []})
    assert inbox(hub, blind) == []
    assert hub.client.get("/api/inbox/part", params={"task": f"data_state:{state_id}"}).status_code == 404
