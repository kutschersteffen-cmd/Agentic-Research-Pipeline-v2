"""Steps of an engagement (spec company-stewardship-page E1 to E4, spec engagement-desk E1 changed and E5 to E9): contacts
of every kind, with and without an answer or a promise, objectives, checks of the promises, escalations, joint work with
other investors, closing and reopening, in any order. The real store runs on Postgres; the model keeps its own account of
how far the company has come."""

from __future__ import annotations

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from arp.domains.stewardiq import contact_log
from arp.domains.stewardiq.company_stewardship import STEP_OF_STAGE, STEPS
from arp.domains.stewardiq.desk import engagement_actions as act
from arp.domains.stewardiq.desk import engagement_results as results
from arp.domains.stewardiq.desk.engagements import engagement_page
from arp.domains.stewardiq.desk.escalation import STAGES
from arp.domains.stewardiq.desk.lists import DeskError
from arp.schemas.common import new_id
from arp.schemas.engagement import CommitmentStatus, IssueStatus, log_commitment_verified
from arp.storage.postgres_engagement_store import PostgresEngagementStore
from tests.test_stewardiq_war_room import db, needs_pg  # noqa: F401

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = (
    "arp/domains/stewardiq/contact_log.py", "arp/domains/stewardiq/desk/engagement_actions.py",
    "arp/domains/stewardiq/desk/engagement_results.py",
)
SYNC = "ead669e8"

KINDS = ["call", "meeting", "letter", "email", "shareholder_meeting"]


class EngagementMachine(RuleBasedStateMachine):
    def __init__(self, dsn: str) -> None:
        super().__init__()
        self.dsn = dsn
        self.store = PostgresEngagementStore(dsn)
        self.company = new_id("cmp")
        _, issue = self.store.open_issue(self.company, "Test", theme="Pay")
        self.engagement = issue.issue_id
        self.furthest = 0  # the furthest step seen
        self.heard = False  # the company answered, met us or promised something
        self.desk = act.Desk(self.store, "carol")
        self.level = 0  # the highest stage seen
        self.investors: list[str] | None = None  # who takes part
        self.checked = False  # a check was recorded after the last change of investors
        self.seen = self.page()  # the page after the last rule
        self.promises: list[str] = []  # as they were made: the page lists those of one day by their random ids

    def issue(self):
        return self.store.get(self.company).issues[0]

    def stored(self):
        """The engagement as the store and as the page have it (only the page reads the next step)."""
        return self.issue(), self.page()

    def is_open(self) -> bool:
        return self.issue().status in (IssueStatus.OPEN, IssueStatus.STALLED)

    def write(self, change) -> bool:
        """Runs `change`; True when it was stored. A closed engagement must refuse it and stay as it is."""
        before, was_open = self.stored(), self.is_open()
        try:
            change()
        except contact_log.EngagementClosed:
            assert self.stored() == before, "E4: a refused call changed the engagement"
            assert not was_open, "E3: an open engagement refused a contact or an objective"
            return False
        assert was_open or "E3" in KNOWN_BROKEN, "E3: a closed engagement took a new contact or objective"
        return True

    @rule(kind=st.sampled_from(KINDS), answered=st.booleans(), promised=st.booleans())
    def log(self, kind, answered, promised):
        body = contact_log.ContactIn(
            engagement_id=self.engagement, kind=kind, date="2026-05-02", title="T", summary="S", answered=answered,
            promise={"text": "P"} if promised else None, next_step={"text": f"after {kind}"})
        stored = self.write(lambda: contact_log.log_contact(self.store, self.company, body, "alice"))
        self.heard = self.heard or (stored and (answered or promised or kind in ("call", "meeting")))

    @rule()
    def set_objective(self):
        body = contact_log.ObjectiveIn(theme="Pay", description="D", target_date="2027-12-31")
        self.write(lambda: contact_log.add_objective(self.store, self.company, self.engagement, body))

    @rule()
    def check_the_promises(self):
        for c in self.issue().commitments:
            if c.status == CommitmentStatus.OPEN:
                log_commitment_verified(self.store, self.company, self.engagement, c.commitment_id, "bob", "Page 3 of the annual report")

    @rule(status=st.sampled_from([IssueStatus.OPEN, IssueStatus.STALLED, IssueStatus.CLOSED]))
    def set_status(self, status):
        self.store.set_issue_status(self.company, self.engagement, status)

    def page(self):
        return engagement_page(self.dsn, self.engagement, None)

    def on_desk(self, action) -> bool:
        """Runs a desk action; True when it was stored. A refused one must leave the engagement as it was."""
        before, was_open = self.seen, self.seen.result is None
        try:
            action()
        except DeskError:
            assert self.page() == before, "E6: a refused action changed the engagement"
            return False
        assert was_open or "E6" in KNOWN_BROKEN, "E6: a closed engagement took a desk action"
        return True

    @rule(kept=st.sampled_from(["yes", "partly", "no"]), n=st.integers(0, 3))
    def check_on_desk(self, kept, n):
        before = {p.commitment_id: p for p in self.seen.promises}
        if not before:
            return
        waiting = [i for i in self.promises if before[i].status == "open"]
        pick = waiting if waiting and n else self.promises  # mostly an open one, now and then one already checked
        self.check(pick[n % len(pick)], kept)

    @rule()
    def miss_the_rest_of_a_promise(self):
        waiting = {p.commitment_id for p in self.seen.promises if p.status == "open"}
        if waiting:
            self.check(min(waiting), "partly")
            self.the_page_keeps_its_word()
            for rest in {p.commitment_id for p in self.seen.promises if p.status == "open"} - waiting:
                self.check(rest, "no")

    def check(self, chosen, kept):
        before = {p.commitment_id: p for p in self.seen.promises}
        body = results.CheckIn(kept=kept, evidence="E", rest="R", rest_due="2027-12-31")
        stored = self.on_desk(lambda: results.check_promise(self.desk, self.engagement, chosen, body))
        after = {p.commitment_id: p for p in self.page().promises}
        assert len(after) <= len(before) + (stored and kept == "partly"), "E8: a check made more than one promise"
        assert all(after[i] == p for i, p in before.items() if p.status != "open"), "E8: a checked promise changed"
        if stored and kept == "no":
            whole = any(p.status == "verified" and not p.partly for p in after.values())
            assert whole or self.page().step != "Delivered", "E9: a promise kept only in part counts as delivered"
            self.furthest = min(self.furthest, STEPS.index(self.page().step))  # the only way back

    @rule(step=st.sampled_from(STAGES))
    def escalate(self, step):
        was_open = self.is_open()
        stored = self.on_desk(lambda: self.desk.escalate(self.engagement, act.EscalateIn(step=step, reason="R")))
        assert stored == (was_open and STAGES.index(step) > self.level), "E5: a stage not above the current one was taken, or a higher one refused"

    @rule(names=st.lists(st.sampled_from(["A", "B", "C"]), min_size=1, max_size=2, unique=True))
    def join(self, names):
        body = act.JointIn(investors=[{"name": n, "role": "supports"} for n in names], our_role="lead")
        if self.on_desk(lambda: self.desk.set_joint(self.engagement, body)):
            self.investors, self.checked = names, False

    @rule()
    def record_check(self):
        body = act.JointCheckIn(checked_by="C", checked_on="2026-05-02", note="N")
        if self.on_desk(lambda: self.desk.record_check(self.engagement, body)):
            self.checked = True

    # The two rules below chain steps that a random run reaches only now and then (after a joint check, other investors; a promise
    # made, kept in part, its rest missed), so that the planted bugs E7-1 and E9-1 are found in every run.
    @rule(names=st.lists(st.sampled_from(["A", "B", "C"]), min_size=1, max_size=2, unique=True))
    def change_the_investors_after_a_check(self, names):
        self.join(["A"])
        self.the_page_keeps_its_word()  # reads the page again: the next step compares with it
        self.record_check()
        self.the_page_keeps_its_word()
        self.join(names)

    @rule()
    def promise_kept_in_part_and_the_rest_missed(self):
        self.log("letter", answered=False, promised=True)
        self.the_page_keeps_its_word()
        self.miss_the_rest_of_a_promise()

    @rule(result=st.sampled_from(["reached", "partly", "not_reached"]))
    def close_on_desk(self, result):
        body = results.CloseIn(result=result, what_changed="W", evidence="E", our_part="not_known")
        self.on_desk(lambda: results.close(self.desk, self.engagement, body))

    @rule()
    def reopen(self):
        was_open = self.is_open()
        try:
            results.reopen(self.desk, self.engagement, results.OpenAgainIn(reason="R"))
        except DeskError:
            assert was_open, "E6: a closed engagement could not be opened again"
        assert self.is_open() and self.page().result is None

    @invariant()
    def the_page_keeps_its_word(self):
        self.seen = self.page()
        self.promises += [p.commitment_id for p in self.seen.promises if p.commitment_id not in self.promises]
        taken = [STAGES.index(e.step) for e in self.seen.escalation]
        level = STAGES.index(self.seen.escalation_stage)
        assert taken == sorted(set(taken)) and level >= max(taken, default=0) and level >= self.level, "E5: the escalation went down"
        self.level = level
        joint = self.seen.joint
        assert (joint is not None and joint.state == "active") == self.checked, "E7: active without a check of these investors"
        assert joint is None or [i.name for i in joint.investors] == self.investors, "E7: other investors than chosen"

    @invariant()
    def steps_only_move_forward(self):
        step = STEPS.index(STEP_OF_STAGE[self.issue().milestone_stage])
        assert step >= self.furthest or "E1" in KNOWN_BROKEN, f"E1: the step went back from {STEPS[self.furthest]} to {STEPS[step]}"
        assert self.heard or step <= STEPS.index("Contacted") or "E2" in KNOWN_BROKEN, f"E2: {STEPS[step]} without an answer"
        self.furthest = step


@needs_pg
def test_engagement_steps(db):  # noqa: F811
    run_state_machine_as_test(lambda: EngagementMachine(db), settings=settings.get_profile("state-models"))
