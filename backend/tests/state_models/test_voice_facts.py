"""The facts of a VOICE goal (spec voice-influence VF1 to VF3): records and links added, excluded and restored in any order, with
old versions and refused values. The real store runs on Postgres; the model keeps which records are in use."""

from __future__ import annotations

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from pydantic import TypeAdapter

from arp.db.session import transaction
from arp.domains.stewardiq import contact_log
from arp.domains.stewardiq.desk.lists import DeskError
from arp.domains.stewardiq.voice.editing import VoiceDesk
from arp.domains.stewardiq.voice.facts import AnyRecord, GoalLinkIn
from arp.domains.stewardiq.voice.goals import _goal, read_goals
from arp.domains.stewardiq.voice.views import voice_detail
from arp.schemas.common import new_id
from arp.storage.postgres_engagement_store import PostgresEngagementStore
from tests.test_stewardiq_war_room import db, needs_pg  # noqa: F401

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = ("arp/domains/stewardiq/voice/facts.py", "arp/domains/stewardiq/voice/editing.py")
SYNC = "8cb05927"

RECORDS = {
    "reason": {"text": "R", "source": "S"}, "request": {"request": "set_target", "terms": ["goal"]},
    "change": {"proven": 1, "total": 1, "document": "Press release", "date": "2026-05-20", "source": "S"},
    "added_value": {"value": "Expert", "source": "S"}}
DAYS = ("2026-03-02", "2026-04-02")


class FactsMachine(RuleBasedStateMachine):
    def __init__(self, dsn: str) -> None:
        super().__init__()
        self.dsn = dsn
        self.desk = VoiceDesk(dsn, "carol")
        self.goal = self.new_goal()
        self.version = 0
        self.records: dict[str, str] = {}  # id -> kind
        self.excluded: set[str] = set()  # ids of records and links
        self.links = [r.id for r in self.see(self.goal).linked]

    def new_goal(self) -> str:
        store, company = PostgresEngagementStore(self.dsn), new_id("cmp")
        _, issue = store.open_issue(company, "Test", theme="Pay")
        goal = contact_log.add_objective(store, company, issue.issue_id, contact_log.ObjectiveIn(theme="Pay", description="A goal", target_date="2027-12-31"))
        for day in DAYS:
            contact_log.store_contact(store, company, contact_log.ContactIn(
                engagement_id=issue.issue_id, kind="meeting", date=day, title="T", summary="S"), "alice")
        return goal

    def see(self, goal: str):
        with transaction(self.dsn) as session:
            return voice_detail(session, goal)

    def act(self, action, stale: bool) -> object:
        """Runs `action(version)`; what it answers, or None when it was refused. Only a stored change moves the version."""
        try:
            seen = action(self.version - 1 if stale else self.version)
        except DeskError:
            return None
        assert not stale or "VF3" in KNOWN_BROKEN, "VF3: a change on an old version was stored"
        self.version += 1
        return seen

    @rule(kind=st.sampled_from(sorted(RECORDS)), stale=st.booleans())
    def add(self, kind, stale):
        known = set(self.records)
        seen = self.act(lambda v: self.desk.add_record(self.goal, TypeAdapter(AnyRecord).validate_python({"kind": kind, "version": v, **RECORDS[kind]})), stale)
        if seen:
            self.records |= {r.id: r.kind for r in seen.records if r.id not in known}

    @rule(n=st.integers(0, 7), stale=st.booleans())
    def exclude(self, n, stale):
        self.switch(n, stale, lambda path, i, v: getattr(self.desk, f"exclude_{path}")(self.goal, i, v, "Wrong"), self.excluded.add)

    @rule(n=st.integers(0, 7), stale=st.booleans())
    def restore(self, n, stale):
        self.switch(n, stale, lambda path, i, v: getattr(self.desk, f"restore_{path}")(self.goal, i, v), self.excluded.discard)

    def switch(self, n, stale, action, keep):
        ids = [*self.links, *self.records]
        chosen = ids[n % len(ids)]
        if self.act(lambda v: action("link" if chosen in self.links else "record", chosen, v), stale):
            keep(chosen)

    @rule(n=st.integers(0, 1), linked=st.booleans(), stale=st.booleans())
    def link(self, n, linked, stale):
        self.act(lambda v: self.desk.set_link(self.goal, self.links[n], GoalLinkIn(version=v, linked=linked, answer_requested=True)), stale)

    @invariant()
    def one_record_of_a_kind_is_in_use(self):
        used = [kind for i, kind in self.records.items() if i not in self.excluded]
        stored = [r.kind for r in self.see(self.goal).records if not r.excluded]
        assert sorted(stored) == sorted(used), "VF1: another record is in use than the model says"
        assert len(set(stored)) == len(stored), "VF1: two records of one kind are in use"

    @invariant()
    def excluded_ones_change_nothing(self):
        seen = self.see(self.goal)
        assert seen.version == self.version, "VF3: the version did not follow the stored changes"
        with transaction(self.dsn) as session:
            goal = read_goals(session, self.goal)[0]
        facts = goal.facts.model_copy(update={"records": [r for r in goal.facts.records if not r["excluded"]]})
        rows = [r for r in goal.stored if not facts.is_excluded(r.shown.id)]
        clean = _goal(goal.row, goal.engagement, facts, rows, only_goal=True, our_names=[])
        assert clean.assessment.tests == goal.assessment.tests, "VF2: something excluded still changes a test"
        used = {kind for i, kind in self.records.items() if i not in self.excluded}
        in_use = [i for i in self.links if i not in self.excluded]
        met = {t.id for t in seen.tests if t.state == "yes"}
        expected = {"1.1": "reason" in used, "1.2": bool(in_use), "2.1": len(in_use) == 2, "3.1": "change" in used, "4.1": "added_value" in used}
        assert {i: i in met for i in expected} == expected, "VF2: a test does not follow the records in use"


@needs_pg
def test_voice_facts(db):  # noqa: F811
    run_state_machine_as_test(lambda: FactsMachine(db), settings=settings.get_profile("state-models"))
