"""Code and plan turns run as `agent_turn` jobs (spec job-engine-completion slice 2): the request stores the turn
`running` and answers at once, the job writes the outcome, a given-up job or a sweep fails the turn (AC-11 to AC-16)."""
from __future__ import annotations

import json
import threading
import time

from sqlalchemy import text

from arp.agent.router import TurnStore, sweep
from arp.config import get_settings
from arp.db.engine import get_engine
from arp.job_runtime.jobs import _Runner, recover, sweep_orphans
from arp.runtime import job_handlers
from arp.runtime.job_kinds import register_job_kinds
from tests import test_agent_explorations_pg as explorations
from tests import test_agent_turns_pg as turns_tests
from tests.plan_fixtures import planned, universe
from tests.test_agent_turns_pg import FACTS, routing, run_agent_jobs

client, llm = turns_tests.client, turns_tests.llm  # the fixtures of the turn tests
standins, sandbox_service = explorations.standins, explorations.sandbox_service


def _jobs(pg) -> list[dict]:
    with get_engine(pg).connect() as conn:
        return [dict(r._mapping) for r in conn.execute(text("SELECT id, status, attempts, error, params FROM jobs "
                                                            "WHERE kind = 'agent_turn' ORDER BY id"))]


def _post(client, **extra):
    return client.post("/api/agent/turns", json={"question": "how many?", "context": {"workspace": "home"}, **extra})


def test_a_code_turn_answers_running_at_once_and_queues_one_job(client, llm, pg, standins, sandbox_service):  # AC-11
    register_job_kinds()
    llm.routings = [routing("code")]
    started = time.monotonic()
    res = _post(client)
    assert res.status_code == 200 and time.monotonic() - started < 2
    turn = res.json()
    assert (turn["route"], turn["status"], turn["result"]) == ("code", "running", None)
    [job] = _jobs(pg)
    assert (job["status"], job["params"]["turn_id"]) == ("queued", turn["turn_id"])
    assert client.get(f"/api/agent/turns/{turn['turn_id']}").json()["status"] == "running"


def test_the_job_writes_the_answer_into_the_stored_turn(client, llm, pg, standins, sandbox_service):  # AC-12, AC-13
    register_job_kinds()
    (standins / "model").mkdir(exist_ok=True)
    (standins / "model" / "QuantTurnAction.json").write_text(json.dumps([{"action": "run_code", "code": 'RESULT = {"answer_text": "42"}'}]))
    sandbox_service["reply"] = lambda body: {"status": "done", "result": {"answer_text": "42"}, "error": None}
    llm.routings = [routing("code")]
    turn = _post(client).json()
    run_agent_jobs(pg)  # a worker, not the API process, runs it: the API may restart meanwhile
    got = client.get(f"/api/agent/turns/{turn['turn_id']}").json()
    assert (got["status"], got["result"]) == ("done", {"answer_text": "42"})
    assert [j["status"] for j in _jobs(pg)] == ["done"]


def test_a_stopped_turn_stays_stopped_and_its_result_waits_for_nobody(client, llm, pg, standins, sandbox_service):
    register_job_kinds()
    (standins / "model").mkdir(exist_ok=True)
    (standins / "model" / "QuantTurnAction.json").write_text(json.dumps([{"action": "run_code", "code": "RESULT = 1"}]))
    sandbox_service["reply"] = lambda body: {"status": "done", "result": 1, "error": None}
    llm.routings = [routing("code")]
    turn = _post(client).json()
    stopped = client.post(f"/api/agent/turns/{turn['turn_id']}/stop").json()
    assert (stopped["status"], stopped["error"]) == ("failed", "stopped")
    run_agent_jobs(pg)
    assert client.get(f"/api/agent/turns/{turn['turn_id']}").json()["error"] == "stopped"
    [left] = client.get("/api/agent/explorations").json()
    assert left["status"] == "stopped"
    turns_tests.as_user(client, "bob")
    assert client.post(f"/api/agent/turns/{turn['turn_id']}/stop").status_code == 404


def test_a_finished_turn_cannot_be_stopped_and_its_thread_names_what_it_made(client, llm, pg, standins, sandbox_service):
    register_job_kinds()
    (standins / "model").mkdir(exist_ok=True)
    (standins / "model" / "QuantTurnAction.json").write_text(json.dumps([{"action": "run_code", "code": "RESULT = 1"}]))
    sandbox_service["reply"] = lambda body: {"status": "done", "result": 1, "error": None}
    llm.routings = [routing("code")]
    turn = _post(client).json()
    run_agent_jobs(pg)
    done = client.post(f"/api/agent/turns/{turn['turn_id']}/stop").json()
    assert (done["status"], done["result"]) == ("done", 1)
    [thread] = client.get("/api/agent/turn-threads").json()
    assert (thread["status"], thread["exploration_ids"], thread["plan_ids"]) == ("done", [done["exploration_id"]], [])


def test_a_read_turn_is_done_in_the_response_and_queues_no_job(client, llm, pg):  # AC-14
    register_job_kinds()
    llm.routings = [routing(capability="query_facts", args=FACTS)]
    turn = _post(client).json()
    assert turn["status"] == "done" and _jobs(pg) == []


def test_a_job_given_up_fails_its_turn(client, llm, pg):  # AC-15
    register_job_kinds()
    llm.routings = [routing("plan")]
    turn = _post(client).json()
    runner = _Runner(get_settings())
    [job] = _jobs(pg)
    assert runner.claim(job["id"]) is not None
    with get_engine(pg).begin() as conn:  # the worker is lost
        conn.execute(text("UPDATE jobs SET lease_expires_at = now() - interval '1 second' WHERE id = :id"), {"id": job["id"]})
    recover(pg)
    got = client.get(f"/api/agent/turns/{turn['turn_id']}").json()
    assert (got["status"], got["error"]) == ("failed", "interrupted")
    assert [(j["status"], j["error"]) for j in _jobs(pg)] == [("failed", "interrupted")]


def test_a_handler_that_raises_fails_its_turn(client, llm, pg, monkeypatch):  # AC-15
    register_job_kinds()
    llm.routings = [routing("plan")]
    turn = _post(client).json()

    def broken(settings):
        raise ValueError("bad provider")

    monkeypatch.setattr(job_handlers, "build_llm_client", broken)
    run_agent_jobs(pg)
    got = client.get(f"/api/agent/turns/{turn['turn_id']}").json()
    assert got["status"] == "failed" and "bad provider" in got["error"]
    assert [j["status"] for j in _jobs(pg)] == ["failed"]


def test_a_running_turn_without_a_job_is_failed_by_the_sweep_when_old_enough(client, llm, pg):  # AC-15b
    register_job_kinds()
    llm.routings = [routing("code"), routing("code")]
    orphan, queued = _post(client).json(), _post(client).json()
    with get_engine(pg).begin() as conn:
        conn.execute(text("UPDATE jobs SET status = 'failed' WHERE params->>'turn_id' = :t"), {"t": orphan["turn_id"]})
        conn.execute(text("UPDATE agent_turns SET created_at = now() - interval '10 minutes'"))
    assert sweep_orphans(pg) >= 1
    states = {t["turn_id"]: client.get(f"/api/agent/turns/{t['turn_id']}").json() for t in (orphan, queued)}
    assert (states[orphan["turn_id"]]["status"], states[orphan["turn_id"]]["error"]) == ("failed", "interrupted")
    assert states[queued["turn_id"]]["status"] == "running"  # its job is still queued


def test_the_sweep_leaves_a_young_turn_and_the_desk_and_edit_turns_alone(pg):
    register_job_kinds()
    store = TurnStore(pg)
    for turn_id, route in (("young", "code"), ("desk", "documents"), ("edit", "edit")):
        store.add({"turn_id": turn_id, "thread_id": turn_id, "route": route, "status": "running"}, "u", {})
    with get_engine(pg).begin() as conn:
        conn.execute(text("UPDATE agent_turns SET created_at = now() - interval '10 minutes' WHERE turn_id IN ('desk', 'edit')"))
    assert sweep(pg) == 0
    assert [store.get(i, "u")["status"] for i in ("young", "desk", "edit")] == ["running"] * 3


def test_a_turn_that_cannot_be_queued_fails_at_once(client, llm, pg, monkeypatch):
    register_job_kinds()
    from arp.api.routers import agent

    def broken(dsn, kind, params):
        raise RuntimeError("no database")

    monkeypatch.setattr(agent, "enqueue", broken)
    llm.routings = [routing("code")]
    turn = _post(client).json()
    assert turn["status"] == "failed" and "could not be queued" in turn["error"]
    assert client.get(f"/api/agent/turns/{turn['turn_id']}").json()["status"] == "failed"


def test_the_stream_queues_the_job_and_ends_with_the_settled_turn(client, llm, pg):  # AC-16
    register_job_kinds()
    llm.routings = [routing("plan")]
    llm.plans = [planned(universe())]

    def worker():  # `arp worker run`: starts the job once the stream has queued it
        for _ in range(100):
            if any(j["status"] == "queued" for j in _jobs(pg)):
                run_agent_jobs(pg)
                return
            time.sleep(0.1)

    thread = threading.Thread(target=worker)
    thread.start()
    with client.stream("POST", "/api/agent/turns/stream", json={"question": "plan it", "context": {"workspace": "home"}}) as res:
        raw = "".join(res.iter_text())
    thread.join()
    events = [line[7:] for line in raw.splitlines() if line.startswith("event:")]
    done = json.loads(next(line[5:] for i, line in enumerate(raw.splitlines()) if line.startswith("data:") and
                           raw.splitlines()[i - 1] == "event: done"))
    assert events[0] == "status" and events[-1] == "done"
    assert (done["status"], done["route"]) == ("draft", "plan") and done["plan_id"]
    assert client.get(f"/api/agent/turns/{done['turn_id']}").json()["plan_id"] == done["plan_id"]
    assert [j["params"]["turn_id"] for j in _jobs(pg)] == [done["turn_id"]]


def test_the_stream_ends_without_done_when_no_worker_runs_the_job(client, llm, pg, monkeypatch):  # AC-16
    from arp.api.routers import agent as agent_router

    register_job_kinds()
    llm.routings = [routing("plan")]
    monkeypatch.setattr(agent_router, "STREAM_MAX_SECONDS", 1)
    monkeypatch.setattr(agent_router, "STREAM_POLL_SECONDS", 0.1)
    with client.stream("POST", "/api/agent/turns/stream", json={"question": "plan it", "context": {"workspace": "home"}}) as res:
        raw = "".join(res.iter_text())
    events = [line[7:] for line in raw.splitlines() if line.startswith("event:")]
    assert "done" not in events and "queued" in raw  # the client reads the stored turn with GET
    assert [j["status"] for j in _jobs(pg)] == ["queued"]
