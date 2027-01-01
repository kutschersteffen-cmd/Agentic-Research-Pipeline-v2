"""Theme Lab links (spec theme-lab-link-types, TW11 and TW12): the analyst saves and applies a choice of link types, corrects ratings, submits, takes back and
approves, in any order, through the real Theme Builder API on Postgres. The four companies of the spec carry stored links."""

from __future__ import annotations

from hypothesis import Phase, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from tests.test_theme_builder_api import ANA, BEN, at, env  # noqa: F401 -- the fixture `six` needs it
from tests.test_theme_lab_link_types import entry, link, stored, the_four
from tests.test_theme_lab_run_settings import INDEX, six  # noqa: F401 -- `six` is the fixture of that module

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = ("arp/domains/rd_lab/theme_builder/ratings.py", "arp/domains/rd_lab/theme_builder/companies.py", "arp/domains/rd_lab/theme_builder/applied.py")
SYNC = "b137f36"

CHOICES = [None, ["makes"], ["makes", "supplies"], ["uses"], ["supplies", "uses", "holds"]]
TIERS = ["High", "Medium", "Low", "None", "Unclear"]
BASE = {"A": "High", "B": "None", "C": "Low", "D": "None"}  # what the four are rated without any choice of links
DECIDED = {"belongs": "Low", "left_out": "None"}  # the level of the fifth company, flagged and undecided, once a person decided; nothing the links say changes it

REACHED = {"submitted": 0}  # a model that never gets a list submitted checks nothing of TW11


def counted(company: str, chosen: list[str] | None) -> str:
    """The rating the spec's rules give a company that nobody corrected: A includes with `makes`, B excludes with `supplies`, C includes with `uses`, D has no link."""
    if chosen is None:
        return BASE[company]
    kind = {"A": "makes", "B": "supplies", "C": "uses"}.get(company)
    if kind not in chosen:
        return "None"
    return {"A": "High", "B": "Unclear", "C": "Low"}[company]


class LinksMachine(RuleBasedStateMachine):
    def __init__(self, api) -> None:
        super().__init__()
        self.env = api
        self.state = api.state = api.approved_theme()  # a new theme for each sequence
        the_four(api, entry("E", "minor", stored(link("supplies")), verdict="uncertain", flagged_for_review=True))  # the fifth: a person has to decide
        self.saved: list[str] | None = None  # the choice in the scope
        self.applied: list[str] | None = None  # the choice the list was last applied with
        self.snapshot: list | None = None  # the list as it was submitted; none while the list is a draft
        self.standing: dict[str, str] = {}  # the level a correction that still stands gave each company
        self.decision = "open"  # what a person decided about the fifth company

    def post(self, user, path: str, body: dict | None = None):
        self.env.user = user
        res = self.env.http.request("POST", f"/api/theme-builder{at(self.state)}{path}", json=body)
        self.env.user = ANA
        assert res.status_code < 500, f"TW11: {path} answered {res.status_code}: {res.text}"
        return res

    def rows(self) -> dict[str, dict]:
        return {r["company_id"]: r for r in self.env.call("GET", f"{at(self.state)}/ratings")}

    def ratings(self) -> list:
        return sorted((c, r["rating"]) for c, r in self.rows().items())

    @rule(decision=st.sampled_from(["belongs", "left_out", "open"]))
    def decide(self, decision):
        if self.post(ANA, "/companies/E/assignment", {"decision": decision}).status_code == 200 and self.snapshot is None:
            self.decision = decision

    @rule(links=st.sampled_from(CHOICES))
    def choose(self, links):
        self.env.call("PUT", f"{at(self.state)}/companies", {**INDEX, **({} if links is None else {"links": links})})
        self.saved = links

    @rule()
    def apply(self):
        if self.post(ANA, "/companies/apply").status_code == 200:
            self.snapshot, self.applied = None, self.saved  # an approved list is a draft again

    @rule(links=st.sampled_from(CHOICES))
    def choose_and_apply(self, links):
        self.choose(links)
        self.apply()

    def set_level(self, company: str, tier: str) -> None:
        """A person corrects the company. A correction to the level the standing one started from takes it back; any other one stands."""
        standing = self.rows()[company]["correction"]
        if self.post(ANA, f"/ratings/{company}/correction", {"rating": tier, "reason": "Because"}).status_code == 200 and self.snapshot is None:
            if standing is not None and tier == standing["before"]:
                self.standing.pop(company, None)
            else:
                self.standing[company] = tier

    @rule(company=st.sampled_from(sorted(BASE)), tier=st.sampled_from(TIERS))
    def correct(self, company, tier):
        self.set_level(company, tier)

    @rule(company=st.sampled_from(sorted(BASE)), tier=st.sampled_from(TIERS))
    def correct_and_take_back(self, company, tier):
        """A person corrects the company, then corrects it to the level it had before: the correction is gone for good."""
        self.set_level(company, tier)
        correction = self.rows()[company]["correction"]
        if correction is not None:
            self.set_level(company, correction["before"])

    @rule()
    def submit(self):
        if self.decision == "open":  # a person decides the fifth company and gives an unclear one a level, so that the list can be submitted
            self.decide("belongs")
        for company, rating in self.ratings():
            if rating == "Unclear" and company in BASE:
                self.set_level(company, "Low")
        self.env.approve_clear(at(self.state))  # the clear results are approved first (spec theme-lab-three-pages)
        before = self.ratings()  # read before the submit, so a submit that changes a rating shows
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
            assert self.ratings() == self.snapshot, f"TW11: the submitted list changed: {self.ratings()} is not {self.snapshot}"

    @invariant()
    def a_draft_holds_what_people_decided_and_corrected_and_else_what_the_chosen_links_give(self):
        if self.snapshot is None:  # then the list is a draft: only a submit that succeeds ends that
            rows = self.rows()
            shown, expected = {c: rows[c]["rating"] for c in BASE}, {c: self.standing.get(c) or counted(c, self.applied) for c in BASE}
            assert shown == expected, f"TW12: {shown} is not {expected} (applied: {self.applied})"
            fifth = rows["E"]
            assert (fifth["decision"], fifth["left_out_by_link"]) == (self.decision, False), f"TW11: {fifth['decision']} is not what a person decided: {self.decision}"
            if self.decision in DECIDED:
                assert fifth["rating"] == DECIDED[self.decision], f"TW11: the decided company is {fifth['rating']} with {self.applied}"


def test_theme_lab_links(six):  # noqa: F811
    # No shrinking: each example runs the real API on Postgres, so shrinking a failure would run past the 300 s test timeout and hide the assertion.
    # 40 sequences, not 60: the test took 250 to 300 s in CI, at the limit of 300 s, and a timeout there fails any backend run. All four planted bugs are still caught.
    profile = settings(settings.get_profile("state-models"), max_examples=40, phases=[p for p in settings.get_profile("state-models").phases if p is not Phase.shrink])
    run_state_machine_as_test(lambda: LinksMachine(six), settings=profile)
    assert REACHED["submitted"] > 5, f"the sequences submitted only {REACHED['submitted']} lists"


def test_a_correction_taken_back_stays_gone_when_the_links_change(six):  # noqa: F811
    """TW12: written out, because the sequences rarely change the links right after a correction was taken back (TW12-1 and TW12-2 survived them)."""
    machine = LinksMachine(six)
    machine.choose_and_apply(["makes"])
    machine.correct_and_take_back("A", "Low")
    machine.choose_and_apply(["uses"])
    machine.a_draft_holds_what_people_decided_and_corrected_and_else_what_the_chosen_links_give()


def test_the_list_is_submitted_with_the_chosen_links(six):  # noqa: F811
    """TW11: written out, because a submit that forgets the chosen links is refused, which the sequences take for a normal answer (TW11-1 survived them)."""
    machine = LinksMachine(six)
    machine.choose_and_apply(["makes"])
    machine.submit()
    assert machine.snapshot is not None, "TW11: the list with the chosen links could not be submitted"
    machine.a_list_that_waits_or_is_approved_holds_what_was_submitted()
