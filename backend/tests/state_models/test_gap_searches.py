"""Searches for missing facts (spec voting-rules-engine GF1): a search is queued, running, then done or failed, and a meeting
has at most one that is queued or running. The real document store runs on Postgres; steps are queueing a search (also while
one is going), a worker starting it, recording results, finishing it and failing it, in any order. A new search keeps the
results of the earlier ones."""

from __future__ import annotations

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from sqlalchemy import create_engine, text

from arp.stewardship import voting_gaps

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = ("arp/stewardship/voting_gaps.py",)
SYNC = "0d167ae3"
MEETINGS = ("M1", "M2")
ACTIVE = ("queued", "running")


class GapMachine(RuleBasedStateMachine):
    def __init__(self, dsn) -> None:
        super().__init__()
        with create_engine(dsn).begin() as conn:
            conn.execute(text("DELETE FROM app_documents WHERE namespace = 'vote_gaps'"))
        self.dsn = dsn
        self.seen: dict[str, set[str]] = {m: set() for m in MEETINGS}  # the result slots a meeting has had

    def status(self, meeting):
        return (voting_gaps.get(self.dsn, meeting) or {}).get("status")

    @rule(meeting=st.sampled_from(MEETINGS))
    def queue(self, meeting):
        before = self.status(meeting)
        try:
            voting_gaps.queue(self.dsn, meeting, "alice")
        except voting_gaps.AlreadyRunning:
            assert before in ACTIVE, f"GF1: refused with {before}"
        else:
            assert before not in ACTIVE, f"GF1: queued a second search while the first was {before}"

    @rule(meeting=st.sampled_from(MEETINGS), key=st.sampled_from(("a", "b", "c")))
    def a_whole_search(self, meeting, key):
        """A search from queue to done, when none is going."""
        if self.status(meeting) in ACTIVE:
            return
        voting_gaps.queue(self.dsn, meeting, "alice")
        voting_gaps.start(self.dsn, meeting)
        self.record(meeting, key)
        voting_gaps.finish(self.dsn, meeting)

    @rule(meeting=st.sampled_from(MEETINGS))
    def start(self, meeting):
        if self.status(meeting) is not None:
            voting_gaps.start(self.dsn, meeting)

    @rule(meeting=st.sampled_from(MEETINGS), key=st.sampled_from(("a", "b", "c")))
    def record(self, meeting, key):
        if self.status(meeting) is not None:
            slot = voting_gaps.slot(key, None)
            if voting_gaps.record(
                self.dsn, meeting, {slot: {"fact_key": key, "director": None, "status": "found", "documents": []}}, []
            ):
                self.seen[meeting].add(slot)

    @rule(meeting=st.sampled_from(MEETINGS))
    def finish(self, meeting):
        if self.status(meeting) is not None:
            voting_gaps.finish(self.dsn, meeting)

    @rule(meeting=st.sampled_from(MEETINGS))
    def fail(self, meeting):
        if self.status(meeting) is not None:
            voting_gaps.fail(self.dsn, meeting, "boom")

    @invariant()
    def rules_hold(self):
        for meeting in MEETINGS:
            doc = voting_gaps.get(self.dsn, meeting)
            if doc is not None:
                assert doc["status"] in ("queued", "running", "done", "failed")
                assert self.seen[meeting] <= set(doc["results"]), f"GF1: a search lost the results of an earlier one of {meeting}"


def test_gap_searches(pg):
    run_state_machine_as_test(lambda: GapMachine(pg), settings=settings.get_profile("state-models"))
