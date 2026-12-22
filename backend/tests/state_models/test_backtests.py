"""Backtests of guideline versions (spec voting-rules-engine BT1, BT2): a backtest is queued, running, then done or failed.
A done backtest never changes again, and a done or failed one never becomes queued or running. The real document store
runs on Postgres; steps are creating a backtest, a worker starting it (again after a lost worker), finishing it, failing
it, and any of these arriving late for one that is over."""

from __future__ import annotations

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from sqlalchemy import create_engine, text

from arp.stewardship import voting_backtest

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = ("arp/stewardship/voting_backtest.py",)
SYNC = "0d167ae3"


class BacktestMachine(RuleBasedStateMachine):
    def __init__(self, dsn) -> None:
        super().__init__()
        with create_engine(dsn).begin() as conn:
            conn.execute(text("DELETE FROM app_documents WHERE namespace = 'vote_backtests'"))
        self.dsn = dsn
        self.ids: list[str] = []
        self.final: dict[str, dict] = {}  # backtest -> its document when it became done or failed

    def pick(self, index):
        return self.ids[index % len(self.ids)] if self.ids else None

    @rule()
    def create(self):
        self.ids.append(voting_backtest.create(self.dsn, {"version": 1, "baseline_version": None, "seasons": [2025]}, "alice"))

    @rule(index=st.integers(0, 9))
    def start(self, index):
        if (backtest_id := self.pick(index)) is not None:
            voting_backtest.start(self.dsn, backtest_id)

    @rule(index=st.integers(0, 9), items=st.integers(0, 1))
    def finish(self, index, items):
        if (backtest_id := self.pick(index)) is not None:
            voting_backtest.finish(self.dsn, backtest_id, {"total": {"items": items, "conflicts": []}})

    @rule(index=st.integers(0, 9))
    def worker_that_was_thought_lost_ends_it_again(self, index):
        """The job ran twice: both attempts start the backtest and the second one finishes with other numbers."""
        if (backtest_id := self.pick(index)) is not None:
            voting_backtest.start(self.dsn, backtest_id)
            voting_backtest.finish(self.dsn, backtest_id, {"total": {"items": 1, "conflicts": []}})
            voting_backtest.start(self.dsn, backtest_id)
            voting_backtest.finish(self.dsn, backtest_id, {"total": {"items": 0, "conflicts": []}})

    @rule(index=st.integers(0, 9))
    def fail(self, index):
        if (backtest_id := self.pick(index)) is not None:
            voting_backtest.fail(self.dsn, backtest_id, "boom")

    @invariant()
    def rules_hold(self):
        for backtest_id in self.ids:
            doc = voting_backtest.get(self.dsn, backtest_id)
            if doc["status"] in voting_backtest.FINAL:
                before = self.final.setdefault(backtest_id, doc)
                assert doc == before, f"BT1: the {before['status']} backtest {backtest_id} changed"
            else:
                assert backtest_id not in self.final, f"BT2: {backtest_id} was over and is {doc['status']} again"


def test_backtests(pg):
    run_state_machine_as_test(lambda: BacktestMachine(pg), settings=settings.get_profile("state-models"))
