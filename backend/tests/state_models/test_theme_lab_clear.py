"""Theme Lab, Review, clear results (spec theme-lab-three-pages, CL1 = AC-94): approvals, take-backs, corrections, decisions, submits and
take-backs of the list in any order, through the real Theme Builder API on Postgres. A list is submitted only if every company in it has a decision, a
correction, a decided change or an approval of its present result."""

from __future__ import annotations

from hypothesis import Phase, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from tests.test_theme_builder_api import ANA, at, env  # noqa: F401 -- the fixture `lab` needs it
from tests.test_theme_lab_review_clear import THE_RUN, lab  # noqa: F401 -- `lab` is the fixture of that module

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = ("arp/domains/rd_lab/theme_builder/clear.py", "arp/domains/rd_lab/theme_builder/ratings.py", "arp/api/routers/theme_builder.py")
SYNC = "012162642"

REACHED = {"submitted": 0, "refused_for_approvals": 0}  # a model that never submits checks nothing
COMPANIES = list(THE_RUN)


class ClearMachine(RuleBasedStateMachine):
    def __init__(self, api) -> None:
        super().__init__()
        self.env = api
        self.state = api.approved_theme()
        api.finished_run(self.state, THE_RUN)
        self.base = at(self.state)

    def call(self, method: str, path: str, body: dict | None = None):
        res = self.env.http.request(method, f"/api/theme-builder{self.base}{path}", json=body)
        assert res.status_code < 500, f"CL1: {method} {path} answered {res.status_code}: {res.text}"
        return res

    def unapproved(self) -> list[str]:
        """The companies in a group whose present result nobody approved."""
        return [c["company_id"] for g in self.call("GET", "/clear").json() for c in g["companies"] if c["approved_by"] is None]

    @rule(ids=st.lists(st.sampled_from(COMPANIES), min_size=1, max_size=4, unique=True), approved=st.booleans())
    def approve(self, ids, approved):
        self.call("PUT", "/clear", {"company_ids": ids, "approved": approved})

    @rule(company=st.sampled_from(COMPANIES), tier=st.sampled_from(["High", "Medium", "Low", "None"]))
    def correct(self, company, tier):
        self.call("POST", f"/ratings/{company}/correction", {"rating": tier, "reason": "Because", "non_public": False})

    @rule(decision=st.sampled_from(["belongs", "left_out", "open"]))
    def decide(self, decision):
        self.call("POST", "/companies/GHS/assignment", {"decision": decision})

    @rule()
    def submit(self):
        open_before = self.unapproved()
        res = self.call("POST", "/ratings-submit")
        if res.status_code == 200:
            REACHED["submitted"] += 1
            assert not open_before, f"CL1: the list was submitted while {open_before} had no approval of their result"
        elif "clear result" in res.text:
            REACHED["refused_for_approvals"] += 1
            assert open_before, f"CL1: the submit was refused for clear results, but every one is approved: {res.text}"

    @rule()
    def finish(self):
        """The way a person goes: decide the flagged company, approve what is left, submit."""
        self.decide("belongs")
        if ids := self.unapproved():
            self.approve(ids, True)
        self.submit()

    @rule()
    def take_back(self):
        self.call("POST", "/ratings-take-back")

    @invariant()
    def no_approval_is_shown_for_a_company_a_person_has_decided(self):
        decided = {r["company_id"] for r in self.call("GET", "/ratings").json() if r["decision"] is not None or r["correction"] is not None}
        shown = {c["company_id"] for g in self.call("GET", "/clear").json() for c in g["companies"]}
        assert not decided & shown, f"CL1: companies that a person decided stand in a group: {decided & shown}"


def test_theme_lab_clear(lab):  # noqa: F811
    # No shrinking: each example runs the real API on Postgres, so shrinking a failure would run past the test timeout and hide the assertion.
    profile = settings(settings.get_profile("state-models"), max_examples=30, phases=[p for p in settings.get_profile("state-models").phases if p is not Phase.shrink])
    run_state_machine_as_test(lambda: ClearMachine(lab), settings=profile)
    assert REACHED["submitted"] > 3 and REACHED["refused_for_approvals"] > 3, f"the sequences did not reach the rule: {REACHED}"
