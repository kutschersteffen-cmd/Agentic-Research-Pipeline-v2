"""The engagement list of a year (spec `engagement-desk` L1..L3): companies added, changed, taken off, loaded from a file
and put back, also with an old version and with values the list refuses, on the stored document."""

from __future__ import annotations

import itertools

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from arp.domains.stewardiq.desk import lists
from arp.domains.stewardiq.desk.lists import Change, DeskError, EngagementLists, Entry
from tests.test_stewardiq_war_room import db, needs_pg  # noqa: F401

KNOWN_BROKEN: dict[str, str] = {}
COVERS = ("arp/domains/stewardiq/desk/lists.py",)
SYNC = "768b29fe"

COMPANIES = st.sampled_from(["x", "y", "z"])
THEMES = st.lists(st.sampled_from(["ai", "nature", "individual"]), min_size=1, max_size=3, unique=True)
TEXT = st.sampled_from([None, "Water"])
LEAD = st.sampled_from([None, "A", "B"])
STALE = st.sampled_from([0, 0, 0, 1])  # how many versions the caller is behind
CHANGE = Change(by="A. Test", reason="Because")
_years = itertools.count(1)


class ListMachine(RuleBasedStateMachine):
    def __init__(self, dsn: str) -> None:
        super().__init__()
        self.lists, self.year = EngagementLists(dsn), next(_years)

    def now(self) -> lists.EngagementList:
        return self.lists.get(self.year)

    def write(self, stale: int, apply) -> None:
        before = self.now()
        try:
            self.lists.change(self.year, before.version - stale, apply)
        except DeskError:
            assert self.now() == before or "L3" in KNOWN_BROKEN, "L3: a refused change left something behind"
            return
        after = self.now()
        assert not stale or "L3" in KNOWN_BROKEN, "L3: a change with an old version was stored"
        entries = [{e.company_uuid: e.model_dump(exclude={"why"}) for e in lst.entries} for lst in (before, after)]
        changed = sorted(c for c in {**entries[0], **entries[1]} if entries[0].get(c) != entries[1].get(c))
        logged = after.history[len(before.history):]
        assert sorted(h.company_uuid for h in logged) == changed or "L2" in KNOWN_BROKEN, f"L2: {changed} changed, logged {logged}"
        assert all(h.reason and h.by for h in logged) or "L2" in KNOWN_BROKEN, "L2: a history item without a reason"
        assert after.history[: len(before.history)] == before.history or "L2" in KNOWN_BROKEN, "L2: the past was rewritten"

    @rule(company=COMPANIES, themes=THEMES, text=TEXT, lead=LEAD, stale=STALE)
    def add(self, company, themes, text, lead, stale):
        entry = Entry(company_uuid=company, themes=themes, individual_theme=text, lead=lead, why="Because")
        self.write(stale, lambda lst: lists.add(lst, entry, CHANGE))

    @rule(company=COMPANIES, values=st.fixed_dictionaries({"themes": THEMES}, optional={"individual_theme": TEXT, "lead": LEAD}), stale=STALE)
    def edit(self, company, values, stale):
        self.write(stale, lambda lst: lists.edit(lst, company, values, CHANGE))

    @rule(company=COMPANIES, stale=STALE)
    def remove(self, company, stale):
        self.write(stale, lambda lst: lists.remove(lst, company, CHANGE))

    @rule(company=COMPANIES, reason=st.sampled_from(["Merged", "Sold"]))
    def not_engaged(self, company, reason):
        self.write(0, lambda lst: lists.set_not_engaged(lst, company, Change(by="A. Test", reason=reason)))

    @rule(items=st.dictionaries(COMPANIES, st.tuples(THEMES, TEXT, LEAD)), stale=STALE, take_off=st.booleans())
    def load(self, items, stale, take_off):
        entries = [Entry(company_uuid=c, themes=themes, individual_theme=text, lead=lead) for c, (themes, text, lead) in items.items()]
        removed = [c for c in ("x", "y", "z") if c not in items] if take_off else []
        self.write(stale, lambda lst: lists.load(lst, entries, removed, CHANGE))

    @invariant()
    def every_company_has_a_theme(self):
        entries = self.now().entries
        assert all(e.themes for e in entries) or "L1" in KNOWN_BROKEN, "L1: a company without a theme"
        assert all(("individual" in e.themes) == bool(e.individual_theme) for e in entries) or "L1" in KNOWN_BROKEN, "L1: individual text"
        assert len({e.company_uuid for e in entries}) == len(entries) or "L1" in KNOWN_BROKEN, "L1: a company twice"


@needs_pg
def test_engagement_list(db):  # noqa: F811
    run_state_machine_as_test(lambda: ListMachine(db), settings=settings.get_profile("state-models"))
