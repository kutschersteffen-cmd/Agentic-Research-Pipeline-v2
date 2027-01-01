"""Theme Lab filters of a run (spec theme-lab-run-settings, TW9 and TW10): the analyst saves filters, applies them, starts runs, corrects ratings, submits,
takes back and approves, in any order, through the real Theme Builder API on Postgres."""

from __future__ import annotations

from hypothesis import Phase, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from arp.job_runtime.job_manager import JobManager
from tests.test_theme_builder_api import ANA, BEN, at, env  # noqa: F401 -- the fixture `six` needs it
from tests.test_theme_lab_run_settings import INDEX, SIX, rate_all, six  # noqa: F401 -- `six` is the fixture of that module

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = ("arp/domains/rd_lab/theme_builder/ratings.py", "arp/domains/rd_lab/theme_builder/companies.py", "arp/domains/rd_lab/theme_builder/applied.py")
SYNC = "d8ce774"

FILTERS = [
    {}, {"industry_codes": ["27"]}, {"industry_codes": ["28"], "without_code": False}, {"regions": ["Europe"]}, {"industry_codes": ["27", "35"]},
    # the ways of spec theme-lab-wide-search
    {"can_find": ["code"], "industry_codes": ["27"]}, {"must_match": ["segments"]}, {"must_match": ["chain", "meaning"], "meaning_top": 25},
    {"can_find": ["meaning"], "meaning_top": 100, "small_models": True},
    # the places of stored data of spec theme-lab-known-data
    {"find_in": []}, {"find_in": ["pages", "earlier"], "must_match": ["segments"]}, {"near_words": False}, {"near_words": False, "passages": 20},
    # the models, the whole report and the companies without a report of spec theme-lab-three-pages
    {"models": "max", "whole_report": True}, {"without_report": "leave_out"}, {"without_report": "leave_out", "industry_codes": ["27"]},
]
TIERS = ["High", "Medium", "Low", "None"]
REACHED = {"submitted": 0}  # a model that never gets a list submitted checks nothing of TW9


class FiltersMachine(RuleBasedStateMachine):
    def __init__(self, api) -> None:
        super().__init__()
        self.env = api
        self.state = api.state = api.approved_theme()  # a new theme for each sequence
        api.call("PUT", f"{at(self.state)}/companies", INDEX)
        rate_all(api)
        self.snapshot: list | None = None  # the list as it was submitted; none while the list is a draft
        self.rated = {c.company_id: "High" for c in SIX}  # what a person last corrected each company to
        self.applied_all = True  # the last applied list left nobody out

    def post(self, user, path: str, body: dict | None = None):
        self.env.user = user
        res = self.env.http.request("POST", f"/api/theme-builder{at(self.state)}{path}", json=body)
        self.env.user = ANA
        assert res.status_code < 500, f"TW9: {path} answered {res.status_code}: {res.text}"
        return res

    def ratings(self) -> list:
        return sorted((r["company_id"], r["rating"]) for r in self.env.call("GET", f"{at(self.state)}/ratings"))

    def list_state(self) -> str:
        return self.env.call("GET", at(self.state))["ratings"]["state"]

    @rule(scope=st.sampled_from(FILTERS))
    def choose(self, scope):
        self.env.call("PUT", f"{at(self.state)}/companies", {**INDEX, **scope})

    @rule()
    def apply(self):
        res = self.post(ANA, "/companies/apply")
        if res.status_code == 200:
            self.snapshot = None  # an approved list is a draft again
            self.applied_all = not res.json()["left_out"]

    @rule()
    def new_run(self):
        if self.post(ANA, "/run", {"company_ids": ["A"], "company_reading": False}).status_code == 201:
            JobManager(self.env.runs).finish_run(self.env.runs.list_runs("theme")[0].run_id)
            self.snapshot = None
            self.applied_all = not self.env.call("GET", f"{at(self.state)}/companies")["left_out"]

    @rule(company=st.sampled_from([c.company_id for c in SIX]), tier=st.sampled_from(TIERS))
    def correct(self, company, tier):
        if self.post(ANA, f"/ratings/{company}/correction", {"rating": tier, "reason": "Because"}).status_code == 200:
            self.rated[company] = tier

    @rule()
    def submit(self):
        self.env.approve_clear(at(self.state))  # the clear results are approved first (spec theme-lab-three-pages)
        before = self.ratings()  # read before the submit, so a submit that drops a company shows
        if self.post(ANA, "/ratings-submit").status_code == 200:
            REACHED["submitted"] += 1
            self.snapshot = before

    @rule()
    def take_back(self):
        if self.post(ANA, "/ratings-take-back").status_code == 200:
            self.snapshot = None

    @rule()
    def approve(self):
        self.post(BEN, "/ratings-approve", {"submission": self.env.call("GET", at(self.state))["ratings"]["submission"] or "none"})

    @invariant()
    def a_list_that_waits_or_is_approved_holds_what_was_submitted(self):
        if self.snapshot is not None:
            assert self.ratings() == self.snapshot, f"TW9: the submitted list changed: {self.ratings()} is not {self.snapshot}"

    @invariant()
    def a_draft_after_filters_were_taken_off_holds_every_company_with_its_rating(self):
        if self.snapshot is None and self.applied_all and self.list_state() == "draft":
            expected = sorted(self.rated.items())
            assert self.ratings() == expected, f"TW10: {self.ratings()} is not {expected}"


def test_theme_company_filters(six):  # noqa: F811
    # No shrinking: each example runs the real API on Postgres, so shrinking a failure would run past the 300 s test timeout and hide the assertion.
    profile = settings(settings.get_profile("state-models"), phases=[p for p in settings.get_profile("state-models").phases if p is not Phase.shrink])
    run_state_machine_as_test(lambda: FiltersMachine(six), settings=profile)
    assert REACHED["submitted"] > 5, f"the sequences submitted only {REACHED['submitted']} lists"
