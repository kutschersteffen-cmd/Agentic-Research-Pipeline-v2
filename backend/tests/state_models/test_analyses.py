"""Analyses of ballot items (spec voting-rules-engine AN1): an analysis is queued, running, then done or failed, and an item has
at most one that is queued or running. The real document store runs on Postgres; steps are queueing an analysis (also while one
is going), a worker starting it, finishing it and failing it, in any order. A new or failed analysis keeps the answers, model and time of the earlier one."""

from __future__ import annotations

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from sqlalchemy import create_engine, text

from arp.stewardship import voting_analysis

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = ("arp/stewardship/voting_analysis.py",)
SYNC = "0d167ae3"
ITEMS = ("M1-1", "M1-2")
ACTIVE = ("queued", "running")


class AnalysisMachine(RuleBasedStateMachine):
    def __init__(self, dsn) -> None:
        super().__init__()
        with create_engine(dsn).begin() as conn:
            conn.execute(text("DELETE FROM app_documents WHERE namespace = 'vote_analyses'"))
        self.dsn = dsn
        self.answered: dict[str, list] = {i: [] for i in ITEMS}  # the answers an item last had when a worker finished

    def status(self, item):
        return (voting_analysis.get(self.dsn, item) or {}).get("status")

    @rule(item=st.sampled_from(ITEMS))
    def queue(self, item):
        before = self.status(item)
        try:
            voting_analysis.queue(self.dsn, item, "M1", "alice")
        except voting_analysis.AlreadyRunning:
            assert before in ACTIVE, f"AN1: refused with {before}"
        else:
            assert before not in ACTIVE, f"AN1: queued a second analysis while the first was {before}"

    @rule(item=st.sampled_from(ITEMS))
    def start(self, item):
        if self.status(item) is not None:
            voting_analysis.start(self.dsn, item)

    @rule(item=st.sampled_from(ITEMS), n=st.integers(1, 3))
    def finish(self, item, n):
        if self.status(item) is not None:
            answers = [{"question_id": f"q{i}"} for i in range(n)]
            if voting_analysis.finish(self.dsn, item, answers, "model"):
                self.answered[item] = answers

    @rule(item=st.sampled_from(ITEMS))
    def a_whole_analysis(self, item):
        """An analysis from queue to done, when none is going."""
        if self.status(item) not in ACTIVE:
            voting_analysis.queue(self.dsn, item, "M1", "alice")
            voting_analysis.start(self.dsn, item)
            self.finish(item, 1)

    @rule(item=st.sampled_from(ITEMS))
    def fail(self, item):
        if self.status(item) is not None:
            voting_analysis.fail(self.dsn, item, "boom")

    @invariant()
    def rules_hold(self):
        for item in ITEMS:
            doc = voting_analysis.get(self.dsn, item)
            if doc is not None:
                assert doc["status"] in ("queued", "running", "done", "failed")
                assert doc["answers"] == self.answered[item], f"AN1: the answers of {item} changed without a finished analysis"
                assert doc["model"] == ("model" if self.answered[item] else None), f"AN1: the model of {item} is not the one that wrote the answers"
                assert (doc["finished_at"] is not None) == bool(self.answered[item]), f"AN1: the time of {item} is not the one of the answers"


def test_analyses(pg):
    run_state_machine_as_test(lambda: AnalysisMachine(pg), settings=settings.get_profile("state-models"))
