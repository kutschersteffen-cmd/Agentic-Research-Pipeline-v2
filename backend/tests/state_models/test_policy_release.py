"""Release of own voting policies (spec proxy-desk P1 to P3, here VP1 to VP3): an own policy (a version with a `name`) is activated only after it was
sent for release, a version is sent for release once, and a newer version of the same name needs its own release. The real
PolicyStore and release documents run on Postgres; steps are a save, a release and an activation, in any order."""

from __future__ import annotations

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, rule, run_state_machine_as_test
from sqlalchemy import create_engine, text

from arp.stewardship import voting_policies
from arp.stewardship.config_store import PolicyStore

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
COVERS = ("arp/stewardship/voting_policies.py", "arp/stewardship/config_store.py")
SYNC = "6bd4f332"

POLICY = "voting_guidelines"
POSITIONS = [{"issue_id": "x", "action": "for", "vote_target": "y", "parameters": {}, "rationale": "because"}]


class ReleaseMachine(RuleBasedStateMachine):
    def __init__(self, dsn) -> None:
        super().__init__()
        with create_engine(dsn).begin() as conn:
            conn.execute(text("TRUNCATE stw_policy_versions, stw_policy_activations"))
            conn.execute(text("DELETE FROM app_documents WHERE namespace = 'vote_policy_releases'"))
        self.dsn = dsn
        self.store = PolicyStore(dsn)
        self.names: dict[int, str | None] = {}  # version -> its policy name; None for a version of the house policy
        self.released: set[int] = set()

    def pick(self, index):
        versions = sorted(self.names, reverse=True)  # newest first, so that short sequences reach the newer version of a name
        return versions[index % len(versions)] if versions else None

    @rule(name=st.sampled_from(["Strict", "Strict", "Mild", None]))
    def save(self, name):
        content = {"positions": POSITIONS} if name is None else {"positions": POSITIONS, "name": name}
        self.names[self.store.save(POLICY, content, "", "alice", {})] = name

    @rule(index=st.integers(0, 4))
    def release(self, index):
        if (version := self.pick(index)) is None:
            return
        try:
            voting_policies.release(self.dsn, version, "alice")
        except voting_policies.AlreadyReleased:
            assert version in self.released, f"VP2: version {version} was refused as released, but nobody released it"
        else:
            assert version not in self.released, f"VP2: version {version} was sent for release twice"
            self.released.add(version)

    @rule(index=st.integers(0, 4))
    def activate(self, index):
        if (version := self.pick(index)) is None:
            return
        may = self.names[version] is None or version in self.released
        before = self.store.active_version(POLICY)
        try:
            self.store.activate(POLICY, version, "bob")
        except ValueError as refused:
            assert not may and str(refused) == voting_policies.NOT_RELEASED, f"VP1: version {version} was refused: {refused}"
            assert self.store.active_version(POLICY) == before, "VP1: a refused activation changed the active version"
        else:
            sibling = any(v in self.released and n == self.names[version] for v, n in self.names.items())
            assert may, f"{'VP3' if sibling else 'VP1'}: version {version} went active without its own release"

    @rule()
    def activate_too_early_twice(self):
        """The cases of VP1 and VP3 in one step: activate before the release, then release, save again and activate the newer version."""
        self.save("Strict")
        self.activate(0)
        self.release(0)
        self.save("Strict")
        self.activate(0)


def test_policy_release(pg):
    run_state_machine_as_test(lambda: ReleaseMachine(pg), settings=settings.get_profile("state-models"))
