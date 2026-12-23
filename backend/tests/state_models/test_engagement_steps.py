"""Steps of an engagement (spec company-stewardship-page E1 to E4): contacts of every kind, with and without an answer or
a promise, objectives, checks of the promises, and closing or reopening, in any order. The real store runs on Postgres;
the model keeps its own account of how far the company has come."""

from __future__ import annotations

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from sqlalchemy import create_engine, text

from arp.domains.stewardiq import contact_log
from arp.domains.stewardiq.company_stewardship import STEP_OF_STAGE, STEPS
from arp.schemas.common import new_id
from arp.schemas.engagement import CommitmentStatus, IssueStatus, log_commitment_verified
from arp.storage.postgres_engagement_store import PostgresEngagementStore
from tests.test_stewardiq_war_room import db, needs_pg  # noqa: F401

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = ("arp/domains/stewardiq/contact_log.py",)
SYNC = "14f97634"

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

    def issue(self):
        return self.store.get(self.company).issues[0]

    def stored(self):
        """The engagement with its next step, which only the page's query reads."""
        next_step = "SELECT extension_metadata FROM stw_engagements WHERE engagement_id = :e"
        with create_engine(self.dsn).connect() as conn:
            return self.issue(), conn.execute(text(next_step), {"e": self.engagement}).one()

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

    @invariant()
    def steps_only_move_forward(self):
        step = STEPS.index(STEP_OF_STAGE[self.issue().milestone_stage])
        assert step >= self.furthest or "E1" in KNOWN_BROKEN, f"E1: the step went back from {STEPS[self.furthest]} to {STEPS[step]}"
        assert self.heard or step <= STEPS.index("Contacted") or "E2" in KNOWN_BROKEN, f"E2: {STEPS[step]} without an answer"
        self.furthest = step


@needs_pg
def test_engagement_steps(db):  # noqa: F811
    run_state_machine_as_test(lambda: EngagementMachine(db), settings=settings.get_profile("state-models"))
