"""One letter to a company that Legal has to check first (spec engagement-desk D1, D2): edits, checks, approvals, send-backs and
sendings in any order. The real stores run on Postgres; the model keeps its own account of what changed since the last check."""

from __future__ import annotations

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, rule, run_state_machine_as_test

from arp.schemas.common import new_id
from arp.schemas.engagement import CorrespondenceType
from arp.stewardship import drafting
from arp.stewardship.style import load_blocklist
from arp.storage.postgres_engagement_store import PostgresEngagementStore
from tests.test_stewardiq_war_room import db, needs_pg  # noqa: F401

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = ("arp/stewardship/drafting.py",)
SYNC = "62bb1a88"

BLOCKLIST = load_blocklist()
TEXTS = st.sampled_from(["We welcome a call.", "Please answer us."])
CHECK = {"checked_by": "C", "checked_on": "2026-05-02", "note": "N"}


class LetterMachine(RuleBasedStateMachine):
    def __init__(self, dsn: str) -> None:
        super().__init__()
        self.drafts, self.engagements = drafting.DraftStore(dsn), PostgresEngagementStore(dsn)
        company = new_id("cmp")
        _, issue = self.engagements.open_issue(company, "Test", theme="Pay")
        self.id = drafting.create(
            self.drafts, self.engagements, BLOCKLIST, company_id=company, issue_id=issue.issue_id, type=CorrespondenceType.LETTER,
            text="First words.", created_by="a1")["draft_id"]
        self.checked = False  # a check was recorded after the last change
        self.sent: dict | None = None

    def do(self, action, **args) -> bool:
        """True when the action was stored. A refused one must leave the letter as it was."""
        before = self.drafts.get(self.id)
        try:
            action(**args)
        except ValueError:
            assert self.drafts.get(self.id) == before, "a refused action changed the letter"
            return False
        return True

    def edit(self, **changes) -> bool:
        return self.do(drafting.update, store=self.drafts, engagements=self.engagements, blocklist=BLOCKLIST, draft_id=self.id,
                       updated_by="a1", **changes)

    @initialize(steps=st.integers(0, 3))
    def start_further_on(self, steps):
        """Chance alone seldom gets a letter as far as sent."""
        for step in (self.legal_reads, self.approve, self.mark_as_sent)[:steps]:
            step()

    @rule(text=TEXTS)
    def write(self, text):
        if self.edit(text=text):
            self.checked = False

    @rule(subject=TEXTS)
    def change_the_subject(self, subject):
        if self.edit(subject=subject):
            self.checked = False

    @rule()
    def name_another_recipient(self):
        self.edit(recipient="Chair")

    @rule()
    def legal_reads(self):
        if self.do(drafting.record_legal_check, store=self.drafts, draft_id=self.id, version=None, legal_check=CHECK, by="a1"):
            self.checked = True

    @rule()
    def approve(self):
        if self.do(drafting.approve, store=self.drafts, draft_id=self.id, approved_by="p1", needs_legal=True):
            assert self.checked or "D1" in KNOWN_BROKEN, "D1: approved without a check after the last change"

    @rule()
    def send_back(self):
        self.do(drafting.send_back, store=self.drafts, draft_id=self.id, by="p1", reason="R")

    @rule()
    def mark_as_sent(self):
        if self.do(drafting.mark_sent, store=self.drafts, engagements=self.engagements, draft_id=self.id, sent_by="a1", needs_legal=True):
            assert self.checked or "D1" in KNOWN_BROKEN, "D1: sent without a check after the last change"
            self.sent = self.drafts.get(self.id)

    @invariant()
    def d2_a_sent_letter_never_changes(self):
        same = self.sent is None or self.drafts.get(self.id) == self.sent
        assert same or "D2" in KNOWN_BROKEN, "D2: a letter changed after it was sent"


@needs_pg
def test_engagement_letters(db):  # noqa: F811
    run_state_machine_as_test(lambda: LetterMachine(db), settings=settings.get_profile("state-models"))
