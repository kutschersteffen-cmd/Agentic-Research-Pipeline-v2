"""House policy versions (spec run-inputs-in-postgres PV1..PV3, voting-rules-engine PV4): saved versions are numbered 1, 2,
3 ... and never reused, the activation log only grows (the active version is its last row), nobody activates a version they
saved, and a version with rules is only activated when its tests pass and cover every rule.
The real PolicyStore runs on Postgres; steps are a save (with or without rules) by someone and an activation of any version
by someone."""

from __future__ import annotations

import contextlib

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from sqlalchemy import create_engine, text

from arp.stewardship.config_store import PolicyStore

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/stewardship/config_store.py",)
SYNC = "0d167ae3"

POLICY = "voting_guidelines"
USERS = ["alice", "Alice ", "bob", "carol"]
CONTENT = {"positions": [{"issue_id": "x", "action": "for", "vote_target": "y", "parameters": {}, "rationale": "because"}]}
RULE = {"rule_id": "r1", "issue_id": "x", "level": "house", "kinds": ["other"], "result": "against", "rationale": "because",
        "fires_if": {"fact": "payout_ratio_pct", "op": ">", "value": 10}}  # fmt: skip
TESTS = [{"rule_id": "r1", "name": "n", "facts": {"payout_ratio_pct": 11}, "expect": "fired"},
         {"rule_id": "r1", "name": "n", "facts": {"payout_ratio_pct": 10}, "expect": "passed"},
         {"rule_id": "r1", "name": "n", "facts": {}, "expect": "missing"}]  # fmt: skip
CONTENTS = {
    "no rules": CONTENT,
    "tested": {**CONTENT, "rules": [RULE], "tests": TESTS},
    "failing test": {**CONTENT, "rules": [RULE], "tests": [*TESTS[:2], {**TESTS[2], "expect": "fired"}]},
    "untested": {**CONTENT, "rules": [RULE], "tests": TESTS[:1]},
}


class PolicyMachine(RuleBasedStateMachine):
    def __init__(self, dsn) -> None:
        super().__init__()
        with create_engine(dsn).begin() as conn:  # every sequence starts from an empty policy
            conn.execute(text("TRUNCATE stw_policy_versions, stw_policy_activations"))
        self.store = PolicyStore(dsn)
        self.saved: dict[int, str] = {}  # version -> who saved it
        self.content: dict[int, dict] = {}  # version -> what was saved
        self.log: list[tuple[int, str]] = []  # the activations that went through, in order

    @rule(user=st.sampled_from(USERS), kind=st.sampled_from(sorted(CONTENTS)))
    def save(self, user, kind):
        version = self.store.save(POLICY, CONTENTS[kind], "", user, {})
        self.content[version] = CONTENTS[kind]
        assert version > max(self.saved, default=0), f"PV1: version {version} was handed out after {max(self.saved, default=0)}"
        self.saved[version] = user

    @rule(user=st.sampled_from(USERS), pick=st.integers(0, 9))
    def activate(self, user, pick):
        version = [0, *self.saved][pick % (len(self.saved) + 1)]
        with contextlib.suppress(ValueError):
            self.store.activate(POLICY, version, user)
            self.log.append((version, user))

    @invariant()
    def rules_hold(self):
        rows = self.store.activations(POLICY)
        assert [r["version"] for r in rows] == [v for v, _ in self.log], "PV2: the activation log is not the activations that went through"
        active = self.store.active_version(POLICY)
        assert active == (self.log[-1][0] if self.log else 0), f"PV2: version {active} is active, the last activation was {self.log[-1:]}"
        assert sorted(self.store.versions(POLICY)[i]["version"] for i in range(len(self.saved) + 1)) == [0, *sorted(self.saved)], "PV1: a version is missing or doubled"
        for version, user in self.log:
            assert version == 0 or self.saved[version].strip().lower() != user.strip().lower(), f"PV3: {user!r} activated version {version} that they saved"
            tested = version == 0 or "rules" not in self.content[version] or self.content[version] is CONTENTS["tested"]
            assert tested, f"PV4: version {version} went active with rules whose tests are missing or failing"


def test_policy_versions(pg):
    run_state_machine_as_test(lambda: PolicyMachine(pg), settings=settings.get_profile("state-models"))
