"""A code or plan agent turn (spec job-engine-completion AC-28b): the real TurnStore and `jobs` on Postgres. The steps are
the ways code moves a turn: a POST stores it `running` and queues its job, the job finishes it, a given-up job fails it,
a job that vanished without its `on_fail` (a crash), time passing and the sweep. A late writer tries to finish a turn
at any status.

A prepared suggestion or run of calculations (spec calculation-workbench, "In the chat", AC-159) is asked for and its button
is pressed any number of times: the real `propose_turn_change` runs, with the work of the button counted in place of done."""

from __future__ import annotations

import json
from unittest import mock

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from sqlalchemy import text

from arp.agent.router import TurnStore, fail_running, sweep
from arp.api.auth import Principal
from arp.api.routers import agent
from arp.db.engine import get_engine
from arp.job_runtime.jobs import ORPHAN_AFTER_MINUTES, enqueue
from arp.runtime.job_kinds import register_job_kinds

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/agent/router.py", "arp/agent/turn_run.py", "arp/api/routers/agent.py")
SYNC = "d520515e"


class TurnMachine(RuleBasedStateMachine):
    def __init__(self, dsn: str) -> None:
        super().__init__()
        register_job_kinds()
        self.dsn, self.store, self.engine = dsn, TurnStore(dsn), get_engine(dsn)
        with self.engine.begin() as conn:
            conn.execute(text("DELETE FROM agent_threads"))  # its turns go with it
            conn.execute(text("DELETE FROM jobs WHERE kind = 'agent_turn'"))
        self.turns: list[str] = []
        self.seen: dict[str, dict] = {}  # turn id -> its stored turn after the previous step
        self.cards: list[str] = []  # the turns of a suggestion or a run, and how often the work of their button was done
        self.done: dict[str, int] = {}
        self.pressed: set[str] = set()
        self.button = mock.patch.object(agent.argus, "apply_calculation_change", self._work)
        self.button.start()

    def teardown(self) -> None:
        self.button.stop()

    def _work(self, command: dict, _who: Principal) -> dict:
        self.done[command["turn_id"]] += 1
        return {"state": "SAVED", "link": "#/argus/projects/p/calculations"}

    def pick(self, i: int) -> str | None:
        return self.turns[i % len(self.turns)] if self.turns else None

    @rule(route=st.sampled_from(["code", "plan"]))
    def post(self, route):
        turn_id = f"t{len(self.turns)}"
        self.store.add({"turn_id": turn_id, "thread_id": turn_id, "route": route, "status": "running", "result": None, "error": None,
                        "question": "q"}, "u", {"workspace": "home"})
        enqueue(self.dsn, "agent_turn", {"turn_id": turn_id})
        self.turns.append(turn_id)

    @rule(kind=st.sampled_from(["suggestion", "run"]))
    def ask_for_a_card(self, kind):
        """The router stored a prepared card: nothing is saved or started yet."""
        turn_id = f"c{len(self.cards)}"
        card = {"kind": kind, "title": "t", "subject": "s", "changes": [], "request": None, "command": {"turn_id": turn_id}, "action_id": None, "state": None}
        self.store.add({"turn_id": turn_id, "thread_id": turn_id, "route": "act", "status": "done", "result": None, "error": None, "question": "q", "proposal": card},
                       "u", {"workspace": "argus"})
        self.cards.append(turn_id)
        self.done[turn_id] = 0

    @rule(i=st.integers(0, 9))
    def press_the_button(self, i):
        """The asker presses a card's button, again and again: its work is done once, after the first press."""
        if self.cards:
            turn_id = self.cards[i % len(self.cards)]
            agent.propose_turn_change(turn_id, self.store, Principal(user_id="u", name="U", role="analyst"))
            self.pressed.add(turn_id)
            assert self.done[turn_id] == 1, f"T3: the button of {turn_id} did its work {self.done[turn_id]} times"

    @rule(i=st.integers(0, 9))
    def job_finishes(self, i):
        if (turn_id := self.pick(i)) is not None:
            self.store.finish(turn_id, {"status": "done", "result": {"n": 1}})
            self._close_jobs(turn_id, "done")

    @rule(i=st.integers(0, 9))
    def job_given_up(self, i):
        if (turn_id := self.pick(i)) is not None:
            fail_running(self.dsn, turn_id)
            self._close_jobs(turn_id, "failed")

    @rule(i=st.integers(0, 9))
    def job_vanishes(self, i):
        """The job row ended without `on_fail` having run (the worker died between the two writes)."""
        if (turn_id := self.pick(i)) is not None:
            self._close_jobs(turn_id, "failed")

    @rule()
    def time_passes(self):
        with self.engine.begin() as conn:
            conn.execute(text("UPDATE agent_turns SET created_at = created_at - make_interval(mins => :m)"), {"m": ORPHAN_AFTER_MINUTES + 1})

    @rule(i=st.integers(0, 9))
    def worker_lost_long_ago(self, i):
        """A job vanished and the turn has been `running` for longer than the orphan age."""
        self.job_vanishes(i)
        self.time_passes()
        self.sweep_runs()

    @rule()
    def sweep_runs(self):
        sweep(self.dsn)
        for turn_id in self.turns:
            running, old, active = self._facts(turn_id)
            assert not (running and old and not active), f"T2: turn {turn_id} is running, older than the orphan age, with no job"

    def _close_jobs(self, turn_id: str, status: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(text("UPDATE jobs SET status = :s, finished_at = now(), lease_owner = NULL, lease_expires_at = NULL "
                              "WHERE kind = 'agent_turn' AND params->>'turn_id' = :t AND status IN ('queued', 'running')"),
                         {"s": status, "t": turn_id})

    def _facts(self, turn_id: str) -> tuple[bool, bool, bool]:
        with self.engine.connect() as conn:
            row = conn.execute(text(
                "SELECT d.body->>'status' = 'running', d.created_at < now() - make_interval(mins => :age), EXISTS ("
                "SELECT 1 FROM jobs j WHERE j.kind = 'agent_turn' AND j.status IN ('queued', 'running') "
                "AND j.params->>'turn_id' = d.turn_id) FROM agent_turns d WHERE d.turn_id = :t"),
                {"age": ORPHAN_AFTER_MINUTES, "t": turn_id}).one()
        return tuple(row)

    @invariant()
    def a_card_does_its_work_only_after_its_button(self):
        for turn_id in self.cards:
            assert self.done[turn_id] == (1 if turn_id in self.pressed else 0), f"T3: {turn_id} did its work {self.done[turn_id]} times, pressed: {turn_id in self.pressed}"

    @invariant()
    def rules_hold(self):
        for turn_id in self.turns:
            now = self.store.get(turn_id, "u")
            before = self.seen.get(turn_id)
            assert before is None or before["status"] == "running" or json.dumps(now, sort_keys=True) == json.dumps(
                before, sort_keys=True) or "T1" in KNOWN_BROKEN, f"T1: turn {turn_id} left {before['status']} and changed again"
            self.seen[turn_id] = now


def test_agent_turns(pg):
    run_state_machine_as_test(lambda: TurnMachine(pg), settings=settings.get_profile("state-models"))
