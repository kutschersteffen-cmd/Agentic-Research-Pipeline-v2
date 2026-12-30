"""Theme Lab quarterly review (spec theme-lab-quarterly-review, TW13 and TW14): starts, runs, corrections, filters, decisions, submits, take-backs,
send-backs, approvals and cancels in any order, through the real Theme Builder API on Postgres."""

from __future__ import annotations

from hypothesis import Phase, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from arp.domains.rd_lab.theme_builder.review_store import ReviewStore
from tests.test_theme_builder_api import ANA, BEN, at, env  # noqa: F401 -- the fixture `six` needs it
from tests.test_theme_lab_review import applied, approved_base, match, seed
from tests.test_theme_lab_run_settings import INDEX, six  # noqa: F401 -- `six` is the fixture of that module

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = (
    "arp/domains/rd_lab/theme_builder/reviews.py", "arp/domains/rd_lab/theme_builder/review_changes.py", "arp/domains/rd_lab/theme_builder/review_store.py",
    "arp/domains/rd_lab/theme_builder/ratings.py", "arp/api/routers/theme_builder.py",
)
SYNC = "dfb343eb2"

REACHED = {"approved": 0}  # the reviews the sequences got to approve: a model that never gets there checks nothing
COMPANIES = ["A", "B", "C", "D", "E", "F"]
TIERS = ["High", "Medium", "Low", "None"]


class ReviewMachine(RuleBasedStateMachine):
    def __init__(self, api) -> None:
        super().__init__()
        self.env = api
        self.state = api.state = api.approved_theme()  # a new theme for each sequence
        approved_base(api)  # the approved list the first review compares with
        self.taxonomy_id = self.state["taxonomy_id"]
        self.counter = 0
        self.frozen: dict[str, tuple[dict, dict]] = {}  # an approved review: what it showed at its approval, and the list it made

    def call(self, user, method: str, path: str, body: dict | None = None):
        self.env.user = user
        res = self.env.http.request(method, f"/api/theme-builder{at(self.state)}{path}", json=body)
        self.env.user = ANA
        assert res.status_code < 500, f"TW13: {method} {path} answered {res.status_code}: {res.text}"
        return res

    def reviews(self) -> list[dict]:
        return self.call(ANA, "GET", "/reviews").json()

    def open_review(self) -> dict | None:
        return next((r for r in self.reviews() if r["state"] == "open"), None)

    def view(self, review_id: str) -> dict:
        return self.call(ANA, "GET", f"/reviews/{review_id}").json()

    def start_review(self):
        self.counter += 1
        self.call(ANA, "POST", "/reviews", {"name": f"Q{self.counter}"})

    @rule(times=st.integers(min_value=1, max_value=2))
    def start_reviews(self, times):
        """Two starts in a row: the second one meets the open review of the first."""
        for _ in range(times):
            self.start_review()

    @rule(tiers=st.lists(st.sampled_from(TIERS), min_size=5, max_size=5), index=st.lists(st.sampled_from(COMPANIES), min_size=3, max_size=6, unique=True))
    def run(self, tiers, index):
        """A finished run after the base, each company of it from a new report."""
        self.counter += 1
        matches = [match(self.env, c, t, f"{c}{self.counter}") for c, t in zip("ABCDE", tiers, strict=True)]
        seed.seed_theme_run(self.env.runs, self.taxonomy_id, matches, applied=applied(*index))

    @rule(company=st.sampled_from(COMPANIES), answer=st.sampled_from(["keep", "accept", None]))
    def decide(self, company, answer):
        if (newest := next(iter(self.reviews()), None)) is not None:  # the newest review, open or not: only an open one takes the answer
            self.call(ANA, "POST", f"/reviews/{newest['review_id']}/decide", {"answers": {company: answer}})

    @rule(leave_rule=st.sampled_from(["first", "second", "ask"]))
    def change_rule(self, leave_rule):
        if (newest := next(iter(self.reviews()), None)) is not None:
            self.call(ANA, "PUT", f"/reviews/{newest['review_id']}", {"leave_rule": leave_rule})

    @rule(company=st.sampled_from(COMPANIES), tier=st.sampled_from(TIERS))
    def correct(self, company, tier):
        self.call(ANA, "POST", f"/ratings/{company}/correction", {"rating": tier, "reason": "Because"})

    @rule(narrow=st.booleans())
    def filter_and_apply(self, narrow):
        self.call(ANA, "PUT", "/companies", {**INDEX, **({"regions": ["Europe"]} if narrow else {})})
        self.call(ANA, "POST", "/companies/apply")

    @rule()
    def start_a_run(self):
        self.call(ANA, "POST", "/run", {"company_ids": ["A"]})

    @rule()
    def submit(self):
        self.env.approve_clear(at(self.state))  # the clear results are approved first (spec theme-lab-three-pages)
        self.call(ANA, "POST", "/ratings-submit")

    @rule()
    def take_back(self):
        self.call(ANA, "POST", "/ratings-take-back")

    @rule()
    def send_back(self):
        submission = self.env.call("GET", at(self.state))["ratings"]["submission"]
        self.call(BEN, "POST", "/ratings-send-back", {"submission": submission or "none", "reason": "Again"})

    @rule()
    def approve(self):
        before = {r["review_id"] for r in self.reviews() if r["state"] == "approved"}
        submission = self.env.call("GET", at(self.state))["ratings"]["submission"]
        self.call(BEN, "POST", "/ratings-approve", {"submission": submission or "none"})
        for row in self.reviews():
            if row["state"] == "approved" and row["review_id"] not in before:
                entry = next(a for a in ReviewStore(self.env.dsn).get(self.taxonomy_id).approved if a.approved_at == row["approved_at"])
                REACHED["approved"] += 1
                self.frozen[row["review_id"]] = (self.view(row["review_id"]), entry.model_dump(mode="json"))

    @rule(answer=st.sampled_from(["accept", "keep"]))
    def finish_review(self, answer):
        """The way a person goes: start a review if none is open, answer every change, submit, and a second person approves."""
        if self.open_review() is None:
            self.start_review()
        if (opened := self.open_review()) is not None:
            changes = self.view(opened["review_id"])["changes"]
            self.call(ANA, "POST", f"/reviews/{opened['review_id']}/decide", {"answers": {c["company_id"]: answer for c in changes if not c["automatic"]}})
            self.submit()
            self.approve()

    @rule(tiers=st.lists(st.sampled_from(TIERS), min_size=5, max_size=5))
    def submit_unanswered(self, tiers):
        """A review with a new run, and the analyst submits before every change has an answer."""
        if self.open_review() is None:
            self.start_review()
        self.run(tiers, COMPANIES)
        self.submit()

    @rule()
    def approve_without_a_review(self):
        """The list is changed and approved with no review open, as it was before there were reviews."""
        self.filter_and_apply(False)
        self.submit()
        self.approve()

    @rule()
    def cancel(self):
        for row in self.reviews():  # the open review, and an approved one, which has to refuse
            if row["state"] in ("open", "approved"):
                self.call(ANA, "POST", f"/reviews/{row['review_id']}/cancel")

    @invariant()
    def at_most_one_review_is_open_and_an_approved_one_stays_as_it_was(self):
        rows = self.reviews()
        assert sum(r["state"] == "open" for r in rows) <= 1, f"TW13: more than one open review: {rows}"
        stored = {a.approved_at: a.model_dump(mode="json") for a in ReviewStore(self.env.dsn).get(self.taxonomy_id).approved}
        for review_id, (view, entry) in self.frozen.items():
            assert self.view(review_id) == view, f"TW13: the approved review {review_id} is not as at its approval"
            assert stored.get(entry["approved_at"]) == entry, f"TW13: the list of the approved review {review_id} is not as at its approval"

    @invariant()
    def a_submitted_list_holds_no_change_without_an_answer(self):
        opened = self.open_review()
        if opened is not None and self.env.call("GET", at(self.state))["ratings"]["state"] == "in_review":
            open_changes = [c["company_id"] for c in self.view(opened["review_id"])["changes"] if c["answer"] is None]
            assert not open_changes, f"TW14: a submitted list of a review holds changes without an answer: {open_changes}"

    @invariant()
    def a_list_of_a_theme_with_an_approved_review_comes_from_a_review(self):
        since = min((r["approved_at"] for r in self.reviews() if r["state"] == "approved"), default=None)
        if since is not None:
            later = [a for a in ReviewStore(self.env.dsn).get(self.taxonomy_id).approved if a.approved_at >= since]
            assert all(a.review_id for a in later), f"TW14: an approved list came about without a review: {[(a.approved_at, a.review_id) for a in later]}"


def test_theme_lab_review(six):  # noqa: F811
    # No shrinking: each example runs the real API on Postgres, so shrinking a failure would run past the 600 s test timeout and hide the assertion.
    profile = settings(settings.get_profile("state-models"), max_examples=30, phases=[p for p in settings.get_profile("state-models").phases if p is not Phase.shrink])
    run_state_machine_as_test(lambda: ReviewMachine(six), settings=profile)
    assert REACHED["approved"] > 5, f"the sequences approved only {REACHED['approved']} reviews"
