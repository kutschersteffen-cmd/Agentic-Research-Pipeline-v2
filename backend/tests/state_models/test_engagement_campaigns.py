"""Letters to many companies (spec engagement-desk C0 to C4): edits by three people, new facts, legal checks, readings, approvals,
send-backs and sendings in any order. The real store runs on Postgres; the model keeps its own account of who wrote, what the
reader saw and which words Legal read."""

from __future__ import annotations

from datetime import UTC, datetime

from hypothesis import Phase, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, rule, run_state_machine_as_test

from arp.domains.stewardiq.desk import campaign_actions as act
from arp.domains.stewardiq.desk.campaign_sending import mark_sent, set_reply
from arp.domains.stewardiq.desk.campaign_view import campaign_page
from arp.domains.stewardiq.desk.campaigns import Actor
from arp.domains.stewardiq.desk.engagement_actions import Desk
from arp.domains.stewardiq.desk.expectations import ExpectationIn, Expectations, FactRule
from arp.domains.stewardiq.desk.lists import Change, DeskError, EngagementLists, Entry, add, this_year
from arp.storage.postgres_engagement_store import PostgresEngagementStore
from tests.test_desk_standards import _fact
from tests.test_stewardiq_war_room import _company, _sql, db, needs_pg  # noqa: F401

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = (
    "arp/domains/stewardiq/desk/campaigns.py", "arp/domains/stewardiq/desk/campaign_actions.py",
    "arp/domains/stewardiq/desk/campaign_sending.py", "arp/domains/stewardiq/desk/campaign_text.py",
)
SYNC = "95ad6d0c"

ACTORS = {name: Actor(name, name, role, False, True) for name, role in (("a1", "analyst"), ("p1", "approver"), ("p2", "approver"))}
WHO, APPROVERS = st.sampled_from(sorted(ACTORS)), st.sampled_from(["p1", "p2"])
WRITER = st.sampled_from(["a1", "p1"])  # never `p2`, so that somebody can always approve
CHANGES = st.sampled_from(["common", "passage", "to_us", "to_de", "leave_out"])
FIXED_STATES = ("in_review", "approved", "sent")
TODAY = datetime.now(UTC).date()


class CampaignMachine(RuleBasedStateMachine):
    def __init__(self, dsn: str) -> None:
        super().__init__()
        self.dsn = dsn
        _sql(dsn, "TRUNCATE companies, app_documents, stw_companies CASCADE")
        self.us, self.de = _company(dsn, "US Co", isin="US0000000001"), _company(dsn, "German Co", isin="DE0000000001")
        for company in (self.us, self.de):
            _fact(dsn, company, 38)
        rule = FactRule(fact="women_board", op="at_least", value=50, unit="%")
        Expectations(dsn).add(ExpectationIn(text="Half are women", theme_id="transition", objective="Publish a plan", rule=rule), "a1")
        for version, company in enumerate((self.us, self.de)):
            entry = Entry(company_uuid=company, themes=["transition"])
            EngagementLists(dsn).change(this_year(), version, lambda lst, entry=entry: add(lst, entry, Change(by="a1", reason="R")))
        self.begin()

    def begin(self) -> None:
        self.id = self.desk("a1").start(act.NewCampaign(name="N", kind="themes", year=this_year()))
        self.writers = {"a1"}
        self.for_legal: str | None = None  # the letter to the US company as Legal read it
        self.at_review: dict[str, str] = {}  # the letters when they were sent for reading
        self.at_sending = None
        self.look()

    def desk(self, who: str) -> act.CampaignDesk:
        return act.CampaignDesk(self.dsn, ACTORS[who])

    def page(self):
        return campaign_page(self.desk("a1").campaigns, self.id, ACTORS["a1"])

    def look(self) -> None:
        campaigns = self.desk("a1").campaigns
        letters = campaigns.letters(campaigns.get(self.id))
        self.now, self.words = self.page(), {c: letters.text(c, with_held=True) for c in letters.campaign.letters}

    def do(self, action) -> bool:
        """Runs `action`; True when it was stored. A refused one must leave everything as it was."""
        before, words = self.now, self.words
        try:
            action()
        except DeskError:
            assert self.page() == before, "a refused action changed the letters"
            return False
        self.look()
        if self.words[self.us] != words[self.us]:
            self.for_legal = None
        return True

    @initialize(steps=st.integers(0, 5))
    def start_further_on(self, steps):
        """Chance alone seldom gets the letters as far as sent."""
        letters = [act.LetterIn(company_uuid=c, recipient="Chair") for c in (self.us, self.de)]
        self.edit("a1", letters=letters)
        way = (self.legal_reads, lambda: self.send_for_reading("a1"), lambda: self.read_everything("p1"), lambda: self.approve("p1"), self.mark_as_sent)
        for step in way[:steps]:
            step()

    def edit(self, who: str, **changes) -> None:
        before = self.now
        body = act.EditCampaign(version=before.version, **changes)
        if self.do(lambda: self.desk(who).edit(self.id, body)) and self.content(self.now) != self.content(before):
            self.writers.add(who)

    def content(self, page) -> tuple:
        return page.common_text, [p.text for p in page.passages], [(c.recipient, c.left_out, c.own_text) for c in page.letters]

    @rule(who=WRITER, change=CHANGES, other=st.booleans())
    def write(self, who, change, other):
        """Changes one text or puts back what it was."""
        if change == "common":
            self.edit(who, common_text="Dear all," if other else "Dear {company},")
        elif change == "passage":
            self.edit(who, passages=[act.PassageIn(key="transition", text="We expect more." if other else "")])
        elif change == "leave_out":
            self.edit(who, letters=[act.LetterIn(company_uuid=self.us, left_out=other)])
        else:
            company = self.us if change == "to_us" else self.de
            self.edit(who, letters=[act.LetterIn(company_uuid=company, own_text="One more thing." if other else None)])

    @rule(value=st.sampled_from([38, 45]))
    def a_new_fact(self, value):
        before = self.words
        _sql(self.dsn, "UPDATE company_facts SET value = to_jsonb(CAST(:v AS int)), canonical_value = :v", v=value)
        self.look()
        fixed = self.now.state in FIXED_STATES
        assert not fixed or self.words == before or "C0" in KNOWN_BROKEN, "C0: a new fact changed a letter the reader has"

    @rule()
    def legal_reads(self):
        body = act.CompanyLegalCheck(version=self.now.version, company_uuid=self.us, checked_by="C", checked_on=TODAY, note="N")
        if self.do(lambda: self.desk("a1").record_check(self.id, body)):
            self.for_legal = self.words[self.us]

    @rule(who=WHO)
    def send_for_reading(self, who):
        if self.do(lambda: self.desk(who).send_for_reading(self.id, self.now.version, None)):
            self.at_review = self.words

    @rule(who=APPROVERS)
    def read_everything(self, who):
        parts = ["common", "transition", *(c.company_uuid for c in self.now.letters if c.to_read)]
        self.do(lambda: self.desk(who).read(self.id, act.ReadIn(version=self.now.version, parts=parts)))

    @rule(writer=WRITER, who=APPROVERS, change=CHANGES, legal=st.booleans())
    def new_letters_from_text_to_sent(self, writer, who, change, legal):
        """The steps in a row, which chance alone seldom makes: a text changes after Legal read it, and Legal reads it again or not.
        The writer tries to approve too, and takes the change back at the end."""
        self.begin()
        self.start_further_on(1)
        self.write(writer, change, True)
        if legal:
            self.legal_reads()
        self.send_for_reading("a1")
        self.read_everything(who)
        self.approve(writer)
        self.approve(who)
        self.mark_as_sent()
        self.write(writer, change, False)

    @rule(who=WHO)
    def approve(self, who):
        if self.do(lambda: self.desk(who).approve(self.id, self.now.version)):
            assert who not in self.writers or "C3" in KNOWN_BROKEN, f"C3: {who} wrote a text and approved it"
            self.legal_was_asked("approved")

    @rule(who=APPROVERS)
    def send_back(self, who):
        self.do(lambda: self.desk(who).send_back(self.id, act.CampaignSendBack(reason="R")))

    @rule()
    def mark_as_sent(self):
        before = self.now.state
        store = PostgresEngagementStore(self.dsn)
        if self.do(lambda: mark_sent(self.desk("a1").campaigns, Desk(store, "a1"), self.id, TODAY)):
            assert before == "approved" or "C2" in KNOWN_BROKEN, f"C2: letters that were {before} are sent"
            self.legal_was_asked("sent")
            self.at_sending = self.lasting()

    @rule(to_us=st.booleans())
    def address_not_valid(self, to_us):
        self.do(lambda: set_reply(self.desk("a1").campaigns, self.id, self.us if to_us else self.de, "address_not_valid"))

    def legal_was_asked(self, done: str) -> None:
        us = next(c for c in self.now.letters if c.company_uuid == self.us)
        assert us.left_out or self.for_legal == self.words[self.us] or "C4" in KNOWN_BROKEN, f"C4: {done} without a check of these words"

    def lasting(self) -> tuple:
        return self.words, self.now.model_dump(exclude={"version": True, "letters": {"__all__": {"reply", "replied_on"}}})

    @invariant()
    def c0_the_reader_keeps_what_was_sent_for_reading(self):
        fixed = self.now.state in FIXED_STATES
        assert not fixed or self.words == self.at_review or "C0" in KNOWN_BROKEN, "C0: a letter changed after `Send for reading`"

    @invariant()
    def c1_sent_letters_never_change(self):
        same = self.at_sending is None or self.lasting() == self.at_sending
        assert same or "C1" in KNOWN_BROKEN, "C1: a letter changed after it was sent"


@needs_pg
def test_engagement_campaigns(db):  # noqa: F811
    without_shrinking = (Phase.explicit, Phase.reuse, Phase.generate)  # making a failure shorter would outlast the time limit
    limits = settings(settings.get_profile("state-models"), max_examples=40, phases=without_shrinking)
    run_state_machine_as_test(lambda: CampaignMachine(db), settings=limits)
