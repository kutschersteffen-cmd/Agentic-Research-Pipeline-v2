"""Grade overrides on a saved framework run (spec one-verdict-engine AC-18 to AC-21b, FA1..FA4): the real AssessmentStore
on Postgres, overrides proposed and ratified by four people."""

from __future__ import annotations

import itertools
from contextlib import suppress

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule, run_state_machine_as_test

from arp.domains.transition.framework_assessments import AssessmentStore, FrameworkOverrideRequest
from arp.domains.transition.store import WorkbenchError
from arp.schemas.common import new_id

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/domains/transition/framework_assessments.py",)
SYNC = "bceca743"

PEOPLE = ("analyst1", "analyst2", "approver1", "approver2")
REFS = ("X", "Y")
LETTERS = {"A", "B", "C"}
_runs = itertools.count()


class OverrideMachine(RuleBasedStateMachine):
    def __init__(self, dsn) -> None:
        super().__init__()
        self.store = AssessmentStore(dsn)
        self.framework_id = new_id("fw")
        companies = [{"issuer_ref": ref, "company": ref, "grade": "B", "stewardiq_grade": "B"} for ref in REFS]
        self.run_id = self.store.create({"framework_id": self.framework_id, "version": next(_runs) + 1}, companies, "analyst1")["assessment_id"]

    def served(self) -> dict:
        return self.store.get(self.framework_id, self.run_id)

    def overrides(self) -> dict[str, dict]:
        return {o["override_id"]: o for c in self.served()["companies"] for o in c["overrides"]}

    def step(self, action) -> None:
        before = {k: v for k, v in self.overrides().items() if v["status"] == "ratified"}
        with suppress(WorkbenchError):  # a refusal is a legal answer; the rules below check it changed nothing it must not
            action()
        after = self.overrides()
        for override_id, old in before.items():
            assert after.get(override_id) == old or "FA2" in KNOWN_BROKEN, f"FA2: ratified override {override_id} changed"

    @rule(person=st.sampled_from(PEOPLE), ref=st.sampled_from(REFS), grade=st.sampled_from(sorted(LETTERS)))
    def propose(self, person, ref, grade):
        body = FrameworkOverrideRequest(issuer_ref=ref, grade=grade, rationale="because")
        self.step(lambda: self.store.propose_override(self.framework_id, self.run_id, body, LETTERS, person))

    @precondition(lambda self: self.overrides())
    @rule(person=st.sampled_from(PEOPLE), pick=st.integers(0, 9))
    def ratify(self, person, pick):
        found = sorted(self.overrides())
        self.step(lambda: self.store.ratify_override(self.framework_id, self.run_id, found[pick % len(found)], person))

    @invariant()
    def fa1_one_open_proposal_per_company(self):
        for company in self.served()["companies"]:
            open_ones = [o for o in company["overrides"] if o["status"] == "proposed"]
            assert len(open_ones) <= 1 or "FA1" in KNOWN_BROKEN, f"FA1: {len(open_ones)} open proposals for {company['issuer_ref']}"

    @invariant()
    def fa3_nobody_ratifies_their_own(self):
        for o in self.overrides().values():
            assert o["ratified_by"] != o["proposed_by"] or "FA3" in KNOWN_BROKEN, f"FA3: {o['proposed_by']} ratified {o['override_id']}"

    @invariant()
    def fa4_the_computed_grade_stays_the_runs(self):
        for company in self.served()["companies"]:
            assert company["computed_grade"] == "B" or "FA4" in KNOWN_BROKEN, f"FA4: {company['issuer_ref']} computed {company['computed_grade']}"


def test_framework_overrides(pg):
    run_state_machine_as_test(lambda: OverrideMachine(pg), settings=settings.get_profile("state-models"))
