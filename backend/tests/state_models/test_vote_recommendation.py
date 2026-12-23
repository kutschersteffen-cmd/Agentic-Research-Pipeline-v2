"""Vote recommendation sign-off (spec stewardiq-stewardos V1..V6, home-inbox-tasks V7): one ballot item evaluated by two analysts and two
approvers, with overrides, rejections and approvals. Pure functions, no database: the model plays the vote store, which
writes one audit event for each step that changed the row (`vote_store.evaluate_meeting` and `vote_store.act`)."""

from __future__ import annotations

from datetime import UTC, datetime

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, rule, run_state_machine_as_test

from arp.domains.stewardiq import vote_workflow as wf
from arp.domains.stewardiq.rbac import ApprovalRefused
from arp.stewardship.voting import Evaluation

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/stewardship/voting.py", "arp/domains/stewardiq/vote_workflow.py")
SYNC = "972682d5"

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
PEOPLE = {"A": "analyst", "B": "analyst", "C": "approver", "D": "approver"}
ITEM = {"rec_id": "r1", "item_id": "i1", "meeting_id": "m1", "item_kind": "other", "director_name": None}
REASON = "a reason of more than twenty characters"


class VoteRecommendationMachine(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.rec: dict | None = None
        self.events: list[dict] = []
        self.changes = 0  # steps that changed the row: each must have written one event
        self.approved_row: dict | None = None

    def _event(self, action: str, who: str, before: dict | None) -> None:
        prev = self.events[-1] if self.events else None
        self.events.append(wf.make_event(prev, 2 * len(self.events) + 1, "r1", action, who, PEOPLE[who], NOW, before, self.rec))

    @initialize(who=st.sampled_from(sorted(PEOPLE)), direction=st.sampled_from(["for", "against", "refer"]))
    def first_evaluation(self, who, direction):
        self.evaluate(who, direction, 0)  # a ballot item is evaluated before anything else can happen to it

    @rule(who=st.sampled_from(sorted(PEOPLE)), direction=st.sampled_from(["for", "against", "refer"]), version=st.sampled_from([0, 1]))
    def evaluate(self, who, direction, version):
        before = self.rec
        evaluation = Evaluation(direction, [])
        outcome, row = wf.after_evaluation(before, evaluation, ITEM, version, who, NOW)
        if before and before["status"] == "override_requested":
            assert outcome == "skipped_override" and row is None or "V4" in KNOWN_BROKEN, "V4: an evaluation reached an override_requested recommendation"
        if row is None:
            return
        self.rec = row
        self._event("evaluate", who, before)
        self.changes += self.rec != before

    @rule(who=st.sampled_from(sorted(PEOPLE)), direction=st.sampled_from(["for", "against", "abstain"]), long_reason=st.booleans())
    def override(self, who, direction, long_reason):
        if self.rec is None:
            return
        before = self.rec
        try:
            self.rec = wf.request_override(before, direction, REASON if long_reason else "short", who, NOW)
        except wf.VoteRefused:
            return
        self._event("override", who, before)
        self.changes += 1

    @rule(who=st.sampled_from(sorted(PEOPLE)))
    def reject_override(self, who):
        if self.rec is None:
            return
        before = self.rec
        try:
            self.rec = wf.reject_override(before, who, PEOPLE[who], NOW)
        except (wf.VoteRefused, ApprovalRefused):
            return
        self._event("reject_override", who, before)
        self.changes += 1

    @rule(who=st.sampled_from(sorted(PEOPLE)))
    def withdraw(self, who):
        before = self.rec
        try:
            self.rec = wf.withdraw_override(before, who, NOW)
        except wf.VoteRefused:
            return
        assert before["override_by"] == who or "V7" in KNOWN_BROKEN, f"V7: {who} withdrew the override of {before['override_by']}"
        self._event("withdraw", who, before)
        self.changes += 1

    @rule(who=st.sampled_from(sorted(PEOPLE)))
    def reopen(self, who):
        before, last = self.rec, self.events[-1]
        try:
            self.rec = wf.reopen_override(before, last, who, NOW)
        except wf.VoteRefused:
            return
        assert (last["action"], last["actor"]) == ("reject_override", who) or "V7" in KNOWN_BROKEN, "V7: reopened something else than one's own rejection"
        assert wf.row_json(self.rec) == last["before"] or "V7" in KNOWN_BROKEN, "V7: a reopen did not restore the row before the rejection"
        self._event("reopen", who, before)
        self.changes += 1

    @rule(who=st.sampled_from(sorted(PEOPLE)))
    def approve(self, who):
        if self.rec is None:
            return
        before = self.rec
        try:
            self.rec = wf.approve(before, who, PEOPLE[who], NOW)
        except (wf.VoteRefused, ApprovalRefused):
            return
        authors = {before["evaluated_by"].lower(), (before["override_by"] or "").lower()}
        assert who.lower() not in authors or "V2" in KNOWN_BROKEN, f"V2: {who} approved a recommendation they wrote"
        assert before["status"] != "refer" or "V5" in KNOWN_BROKEN, "V5: a refer recommendation was approved without an override"
        self._event("approve", who, before)
        self.changes += 1
        self.approved_row = self.rec

    @invariant()
    def v1_approved_is_final(self):
        assert self.approved_row is None or self.rec == self.approved_row or "V1" in KNOWN_BROKEN, "V1: an approved recommendation changed"

    @invariant()
    def v3_chain_is_valid(self):
        assert wf.broken_events(self.events) == [] or "V3" in KNOWN_BROKEN, f"V3: broken events {wf.broken_events(self.events)}"

    @invariant()
    def v5_approved_refer_has_an_override(self):
        row = self.rec
        ok = row is None or row["status"] != "approved" or row["policy_direction"] != "refer" or row["override_by"] is not None
        assert ok or "V5" in KNOWN_BROKEN, "V5: an approved refer recommendation has no override"

    @invariant()
    def v6_one_event_per_change(self):
        assert len(self.events) == self.changes or "V6" in KNOWN_BROKEN, f"V6: {len(self.events)} events for {self.changes} changes"


def test_vote_recommendation():
    # More examples than the shared profile: a rule about approval needs sequences that reach an approval.
    run_state_machine_as_test(VoteRecommendationMachine, settings=settings(settings.get_profile("state-models"), max_examples=300))
