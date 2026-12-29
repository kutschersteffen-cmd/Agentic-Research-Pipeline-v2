"""Theme Lab ratings with a company reading (spec theme-company-reading, TW8): an exposure that is `Unclear` is chosen by a person
before the list leaves the draft. Corrections (also the undo to `Unclear`), submit, take back, send back, approve, a new run that
opens an approved list again, and a run that reads the companies anew, in any order, through the real Theme Builder API on Postgres."""

from __future__ import annotations

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from arp.job_runtime.job_manager import JobManager
from tests.test_theme_builder_api import ANA, BEN, at, env, stored  # noqa: F401 -- `env` is the fixture of that module

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/domains/rd_lab/theme_builder/ratings.py", "arp/domains/rd_lab/theme_builder/reading.py")
SYNC = "0c91152"

COMPANIES = ("NEL", "GHS")
SHARES = [(71, 78, 71, 78), (61.3, 61.3, 38.1, 61.3), (None, None, None, None), (15, 25, 15, 25), (0, 0, 0, 0), (30, 30, 30, 30)]
TIERS = ["Unclear", "High", "Medium", "Low", "None"]


class RatingsMachine(RuleBasedStateMachine):
    def __init__(self, api) -> None:
        super().__init__()
        self.env, self.state = api, api.approved_theme()
        api.call("PUT", f"{at(self.state)}/companies", {"source_id": "index:H2"})
        self.read_again(SHARES[1], SHARES[0])  # NEL is unclear, GHS is not: the list starts as a draft with one Unclear rating

    def post(self, user, path: str, body: dict | None = None):
        self.env.user = user
        res = self.env.http.request("POST", f"/api/theme-builder{at(self.state)}{path}", json=body)
        self.env.user = ANA
        assert res.status_code < 500, f"TW8: {path} answered {res.status_code}: {res.text}"
        return res

    def list_state(self) -> str:
        return self.env.call("GET", at(self.state))["ratings"]["state"]

    @rule(company=st.sampled_from(COMPANIES), tier=st.sampled_from(TIERS))
    def correct(self, company, tier):
        self.post(ANA, f"/ratings/{company}/correction", {"rating": tier, "reason": "Because"})

    @rule()
    def submit(self):
        self.post(ANA, "/ratings-submit")

    @rule()
    def take_back(self):
        self.post(ANA, "/ratings-take-back")

    @rule()
    def send_back(self):
        self.post(BEN, "/ratings-send-back", {"submission": self.env.call("GET", at(self.state))["ratings"]["submission"] or "none", "reason": "Look again"})

    @rule()
    def approve(self):
        self.post(BEN, "/ratings-approve", {"submission": self.env.call("GET", at(self.state))["ratings"]["submission"] or "none"})

    @rule()
    def new_run(self):
        """A run for one company opens an approved list again; it finishes at once, with the rows of the run before."""
        if self.post(ANA, "/run", {"company_ids": ["GHS"], "company_reading": False}).status_code == 201:
            JobManager(self.env.runs).finish_run(self.env.runs.list_runs("theme")[0].run_id)

    @rule(nel=st.sampled_from(SHARES), ghs=st.sampled_from(SHARES))
    def read_again(self, nel, ghs):
        """A run that has read the companies anew; it counts for a draft, a list that was submitted keeps its own rows."""
        self.env.finished_run(self.state, {c: ("pure_play", False) for c in COMPANIES}, readings={"NEL": stored(*nel), "GHS": stored(*ghs)})

    @invariant()
    def a_list_that_waits_or_is_approved_has_no_unclear_rating(self):
        if self.list_state() in ("in_review", "approved"):
            rows = {r["company_id"]: r["rating"] for r in self.env.call("GET", f"{at(self.state)}/ratings")}
            assert "Unclear" not in rows.values(), f"TW8: the list is {self.list_state()} and holds an Unclear rating: {rows}"


def test_theme_ratings(env):  # noqa: F811
    run_state_machine_as_test(lambda: RatingsMachine(env), settings=settings.get_profile("state-models"))
