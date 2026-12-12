"""Design Studio screen rules (spec design-studio-redesign AC-48, SR1..SR2): the real ScreenRuleStore on Postgres,
rules created, ratified and deleted by four people."""

from __future__ import annotations

import itertools
from contextlib import suppress

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule, run_state_machine_as_test

from arp.core.auth import Principal
from arp.domains.transition.screen_rule_store import ScreenRuleStore
from arp.domains.transition.screen_rules import ScreenRuleCreate
from arp.domains.transition.store import WorkbenchError

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/domains/transition/screen_rules.py", "arp/domains/transition/screen_rule_store.py")
SYNC = "d9747def3"

PEOPLE = {name: Principal(user_id=name, name=name, role=role) for name, role in
          (("analyst1", "analyst"), ("analyst2", "analyst"), ("approver1", "approver"), ("approver2", "approver"))}
_names = itertools.count()


class ScreenRuleMachine(RuleBasedStateMachine):
    def __init__(self, dsn) -> None:
        super().__init__()
        self.store = ScreenRuleStore(dsn)
        self.ids: list[str] = []

    def mine(self) -> dict[str, dict]:
        return {r["rule_id"]: r for r in self.store.list_all() if r["rule_id"] in self.ids}

    def step(self, action) -> None:
        before = {k: v for k, v in self.mine().items() if v["status"] == "ratified"}
        with suppress(WorkbenchError):  # a refusal is a legal answer; the rules below check it changed nothing it must not
            action()
        after = self.mine()
        for rule_id, old in before.items():
            assert rule_id in after or "SR1" in KNOWN_BROKEN, f"SR1: ratified rule {rule_id} disappeared"
            assert after.get(rule_id, old) == old or "SR1" in KNOWN_BROKEN, f"SR1: ratified rule {rule_id} changed"

    @rule(person=st.sampled_from(sorted(PEOPLE)))
    def create(self, person):
        new = ScreenRuleCreate(name=f"sr model {next(_names)}", metric_id="market_value_eur", comparator="gt", threshold=1.0)
        self.step(lambda: self.ids.append(self.store.create(new, PEOPLE[person])["rule_id"]))

    @precondition(lambda self: self.ids)
    @rule(person=st.sampled_from(sorted(PEOPLE)), pick=st.integers(0, 9))
    def ratify(self, person, pick):
        self.step(lambda: self.store.ratify(self.ids[pick % len(self.ids)], PEOPLE[person]))

    @precondition(lambda self: self.ids)
    @rule(pick=st.integers(0, 9))
    def delete(self, pick):
        self.step(lambda: self.store.delete(self.ids[pick % len(self.ids)]))

    @invariant()
    def sr2_nobody_ratifies_their_own(self):
        for r in self.mine().values():
            assert r["ratified_by"] != r["author"] or "SR2" in KNOWN_BROKEN, f"SR2: {r['author']} ratified {r['rule_id']}"


def test_screen_rules(pg):
    run_state_machine_as_test(lambda: ScreenRuleMachine(pg), settings=settings.get_profile("state-models"))
