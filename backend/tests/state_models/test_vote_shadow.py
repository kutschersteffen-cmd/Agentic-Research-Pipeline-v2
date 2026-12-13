"""Shadow-season freeze and disagreement classes (spec stewardiq-stewardos F1..F4): one meeting with two ballot items
that are evaluated, overridden and approved, frozen, reopened and frozen again, and one disagreement whose class is
proposed and decided. Pure functions, no database: the model plays the vote store (`vote_shadow`), which passes the
stored rows to the same functions."""

from __future__ import annotations

import contextlib
import copy
from datetime import UTC, datetime, timedelta

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, rule, run_state_machine_as_test

from arp.domains.stewardiq import vote_season
from arp.domains.stewardiq import vote_workflow as wf
from arp.domains.stewardiq.rbac import ApprovalRefused
from arp.stewardship.voting import Evaluation

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/domains/stewardiq/vote_season.py", "arp/domains/stewardiq/vote_workflow.py")
SYNC = "10c0197"

START = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
PEOPLE = {"A": "analyst", "B": "analyst", "C": "approver", "D": "approver"}
ITEMS = ("i1", "i2")
REASON = "a reason of more than twenty characters"
IMMUTABLE = ("snapshot", "sha256", "frozen_at", "frozen_by", "policy_version", "change_reason")


def meta(item_id: str) -> dict:
    return {"rec_id": f"r_{item_id}", "item_id": item_id, "meeting_id": "m1", "item_kind": "director_election", "director_name": None}


class VoteShadowMachine(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.recs: dict[str, dict] = {}
        self.versions: list[dict] = []
        self.first: list[dict] = []  # each version's immutable fields as they were when it was stored
        self.reopened: dict[int, tuple] = {}  # version -> (reopened_at, reopened_by) as first seen
        self.proposals: dict[int, dict] = {}  # freeze version -> the class proposal of item i1 against npx
        self.decided: dict[int, tuple] = {}  # freeze version -> (decided_class, decided_by) as first seen
        self.max_versions = 0
        self.clock = 0

    def now(self) -> datetime:
        self.clock += 1
        return START + timedelta(minutes=self.clock)

    def latest(self) -> dict | None:
        return self.versions[-1] if self.versions else None

    @initialize()
    def first_evaluation(self):
        self.evaluate("A", "for", "against", "for")

    @rule(who=st.sampled_from(sorted(PEOPLE)), d1=st.sampled_from(["for", "against", "refer"]), d2=st.sampled_from(["for", "against", "refer"]),
          why=st.sampled_from(["for", "against"]))  # fmt: skip
    def evaluate(self, who, d1, d2, why):
        try:
            vote_season.require_unfrozen(self.latest())
        except wf.VoteRefused:
            return  # the store answers 409 "Meeting is frozen" before it evaluates anything
        for item_id, direction in zip(ITEMS, (d1, d2), strict=True):
            trace = [{"issue_id": "x", "outcome": why, "reason": "", "fact_ids": []}]
            _, row = wf.after_evaluation(self.recs.get(item_id), Evaluation(direction, trace), meta(item_id), 0, who, START)
            if row is not None:
                self.recs[item_id] = row

    @rule(who=st.sampled_from(sorted(PEOPLE)), item=st.sampled_from(ITEMS), direction=st.sampled_from(["for", "against"]))
    def override(self, who, item, direction):
        if item in self.recs:
            with contextlib.suppress(wf.VoteRefused):
                self.recs[item] = wf.request_override(self.recs[item], direction, REASON, who, START)

    @rule(who=st.sampled_from(sorted(PEOPLE)), item=st.sampled_from(ITEMS))
    def reject_override(self, who, item):
        if item in self.recs:
            with contextlib.suppress(wf.VoteRefused, ApprovalRefused):
                self.recs[item] = wf.reject_override(self.recs[item], who, PEOPLE[who], START)

    @rule(who=st.sampled_from(sorted(PEOPLE)), item=st.sampled_from(ITEMS))
    def approve(self, who, item):
        if item in self.recs:
            with contextlib.suppress(wf.VoteRefused, ApprovalRefused):
                self.recs[item] = wf.approve(self.recs[item], who, PEOPLE[who], START)

    @rule(who=st.sampled_from(sorted(PEOPLE)))
    def freeze(self, who):
        try:
            row = vote_season.new_freeze(self.versions, list(self.recs.values()), len(ITEMS), who, self.now())
        except wf.VoteRefused:
            return
        self.versions.append(row)
        self.first.append(copy.deepcopy({k: row[k] for k in IMMUTABLE}))

    @rule(who=st.sampled_from(sorted(PEOPLE)), long_reason=st.booleans())
    def reopen(self, who, long_reason):
        try:
            changed = vote_season.reopen_latest(self.latest(), REASON if long_reason else "short", who, self.now())
        except wf.VoteRefused:
            return
        self.versions[-1] = changed

    @rule(who=st.sampled_from(sorted(PEOPLE)))
    def propose(self, who):
        latest = self.latest()
        if vote_season.is_frozen(latest) and latest["version"] not in self.proposals:
            self.proposals[latest["version"]] = {"proposed_by": who, "decided_class": None, "decided_by": None, "decided_at": None, "decision_reason": None}

    @rule(who=st.sampled_from(sorted(PEOPLE)), cls=st.sampled_from(vote_season.CLASSES))
    def decide(self, who, cls):
        latest = self.latest()
        row = self.proposals.get(latest["version"]) if vote_season.is_frozen(latest) else None
        try:
            decided = vote_season.decide_class(row, "i1 against npx", cls, REASON, who, PEOPLE[who], self.now())
        except (wf.VoteRefused, ApprovalRefused):
            return
        self.proposals[latest["version"]] = decided
        self.decided.setdefault(latest["version"], (decided["decided_class"], decided["decided_by"]))

    @invariant()
    def f1_a_freeze_never_changes_and_a_frozen_meeting_keeps_its_policy_result(self):
        if "F1" in KNOWN_BROKEN:
            return
        assert len(self.first) == len(self.versions), "F1: a freeze version was lost"
        for version, first in zip(self.versions, self.first, strict=True):
            assert {k: version[k] for k in IMMUTABLE} == first, f"F1: freeze version {version['version']} changed"
            assert vote_season.snapshot_sha256(version["snapshot"]) == version["sha256"], f"F1: freeze version {version['version']} has a wrong hash"
            if version["reopened_at"] is not None:
                seen = self.reopened.setdefault(version["version"], (version["reopened_at"], version["reopened_by"]))
                assert seen == (version["reopened_at"], version["reopened_by"]), f"F1: version {version['version']} was reopened twice"
        assert all(v["reopened_at"] is not None for v in self.versions[:-1]), "F1: a version below the latest was never reopened"
        if vote_season.is_frozen(self.latest()):
            for entry in self.latest()["snapshot"]:
                live = self.recs[entry["item_id"]]
                assert (live["policy_direction"], live["trace"]) == (entry["policy_direction"], entry["trace"]), "F1: the policy result changed while frozen"

    @invariant()
    def f4_versions_run_from_one_without_gaps(self):
        self.max_versions = max(self.max_versions, len(self.versions))
        numbers = [v["version"] for v in self.versions]
        assert numbers == list(range(1, len(numbers) + 1)) or "F4" in KNOWN_BROKEN, f"F4: freeze versions {numbers}"
        assert len(self.versions) == self.max_versions or "F4" in KNOWN_BROKEN, "F4: a freeze version was deleted"

    @invariant()
    def f2_a_decided_class_never_changes(self):
        for version, (cls, by) in self.decided.items():
            row = self.proposals[version]
            assert (row["decided_class"], row["decided_by"]) == (cls, by) or "F2" in KNOWN_BROKEN, f"F2: the class of version {version} changed"

    @invariant()
    def f3_the_proposer_never_decides(self):
        for row in self.proposals.values():
            assert row["decided_by"] is None or row["decided_by"].lower() != row["proposed_by"].lower() or "F3" in KNOWN_BROKEN, f"F3: {row['proposed_by']} decided their own class"


def test_vote_shadow():
    run_state_machine_as_test(VoteShadowMachine, settings=settings(settings.get_profile("state-models"), max_examples=300))
