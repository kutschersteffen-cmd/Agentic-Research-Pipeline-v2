"""Engagement case study (spec engagement-case-studies C1, C2; spec engagement-desk V1, V2): edits by four people, record changes, releases and
withdrawals in any order. Pure functions, no database: each step goes through `document.edit`, `document.release`
or `document.withdraw`, and the model below keeps its own account of what was released and who wrote what."""

from __future__ import annotations

import copy

import pytest
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from arp.domains.stewardiq.case_studies import document, versions
from arp.domains.stewardiq.case_studies.content import build, sha256_of
from arp.domains.stewardiq.rbac import ApprovalRefused
from arp.schemas.engagement import CorrespondenceEntry, CorrespondenceType, Objective, ObjectiveType
from tests.case_study_helpers import fact, inputs_x, issue_x

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/domains/stewardiq/case_studies/document.py", "arp/domains/stewardiq/case_studies/content.py", "arp/domains/stewardiq/case_studies/versions.py")
SYNC = "e218cc5f"

ANALYSTS, APPROVERS = ["a1", "a2"], ["p1", "p2"]
TEXTS = {"reason": ["No clear target.", "A new plan."], "goal": ["Set a target.", "Set a better target."]}
FIGURE = {"field_id": "scope1", "basis": "", "year_from": 2024, "year_to": 2026}
FACTS = {2024: fact(100.0), 2026: fact(80.0)}
OUTCOMES = ["Target of 30 % published.", "Target published."]


def record(outcome: str, contacts: int = 0):
    """`contacts`: how many calls were logged on top of what issue X has."""
    objective = Objective(description="Set a 2030 target", objective_type=ObjectiveType.STRATEGIC, outcome=outcome)
    calls = [CorrespondenceEntry(date="2026-01-10", type=CorrespondenceType.CALL, summary=f"Call {n}.") for n in range(contacts)]
    return inputs_x(issue_x(objectives=[objective], correspondence=[*issue_x().correspondence, *calls]), facts=FACTS)


class CaseStudyMachine(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.doc = document.new_doc()
        self.outcome = 0
        self.released = dict.fromkeys(document.SLOTS)  # what each slot must hold: changed only by a release or a withdrawal
        self.writers: dict[str, set[str]] = {}  # part -> who wrote it since it last followed the record ("figure" too)
        self.values: dict[str, str] = {}  # the text each written part holds
        self.contacts = 0
        self.versions = versions.NONE  # as stored after every step

    @rule(user=st.sampled_from(ANALYSTS + APPROVERS), part=st.sampled_from(sorted(TEXTS)), pick=st.integers(0, 2))
    def write_text(self, user, part, pick):
        text = None if pick == 2 else TEXTS[part][pick]
        self.doc = document.edit(self.doc, user, version=self.doc["version"], texts={part: text}, figure=None, figure_sent=False)
        if text is None:
            self.values.pop(part, None)
            self.writers.pop(part, None)
        else:
            if self.values.get(part) != text:  # saving the stored value again adds nobody
                self.writers.setdefault(part, set()).add(user)
            self.values[part] = text

    @rule(user=st.sampled_from(ANALYSTS + APPROVERS), choose=st.booleans())
    def write_figure(self, user, choose):
        self.doc = document.edit(
            self.doc, user, version=self.doc["version"], texts={}, figure=FIGURE if choose else None, figure_sent=True
        )
        if not choose:
            self.writers.pop("figure", None)
        else:
            self.writers.setdefault("figure", set()).add(user)

    @rule(pick=st.integers(0, 1))
    def record_changes(self, pick):
        self.outcome = pick

    @rule()
    def log_contact(self):
        self.contacts += 1

    @rule(user=st.sampled_from(ANALYSTS + APPROVERS), anonymous=st.booleans())
    def release(self, user, anonymous):
        inp = record(OUTCOMES[self.outcome], self.contacts)
        version = build(inp, self.doc, anonymous)
        role = "approver" if user in APPROVERS else "analyst"
        try:
            self.doc = document.release(
                self.doc, version, sha256_of(build(inp, document.new_doc(), anonymous).content), anonymous=anonymous,
                sha256=version.sha256, user_id=user, role=role, at="2026-12-22T10:00:00+00:00", identity_checked=True,
            )  # fmt: skip
        except (ApprovalRefused, document.HasProblems):
            return
        assert user in APPROVERS and user not in set().union(*self.writers.values()) or "C2" in KNOWN_BROKEN, (
            f"C2: {user} released a content with their own text or figure in it (writers {self.writers})"
        )
        self.released[document.slot_of(anonymous)] = copy.deepcopy(self.doc["released"][document.slot_of(anonymous)])

    @rule(anonymous=st.booleans())
    def withdraw(self, anonymous):
        try:
            self.doc = document.withdraw(self.doc, anonymous=anonymous)
        except document.NothingReleased:
            return
        self.released[document.slot_of(anonymous)] = None

    @invariant()
    def c1_a_released_content_only_changes_by_a_release_or_a_withdrawal(self):
        assert self.doc["released"] == self.released or "C1" in KNOWN_BROKEN, (
            f"C1: the released versions are {self.doc['released']}, the steps so far allow {self.released}"
        )


    @invariant()
    def v1_v2_a_changed_content_is_one_version_more_and_the_stored_ones_stay(self):
        before = copy.deepcopy(self.versions["versions"])
        content = versions.both_slots(record(OUTCOMES[self.outcome], self.contacts), self.doc)
        self.versions = versions.add(self.versions, content, at="2026-12-22T10:00:00+00:00", cause="A step")
        after = self.versions["versions"]
        assert after[: len(before)] == before or "V1" in KNOWN_BROKEN, "V1: a stored version changed"
        has_changed = not before or any(before[-1][slot] != content[slot] for slot in document.SLOTS)
        numbers = [v["version"] for v in after]
        assert numbers == list(range(1, len(before) + has_changed + 1)) or "V2" in KNOWN_BROKEN, (
            f"V2: {len(before)} versions became {numbers}, changed: {has_changed}"
        )
        assert {slot: after[-1][slot] for slot in document.SLOTS} == content


def test_case_study():
    run_state_machine_as_test(CaseStudyMachine, settings=settings.get_profile("state-models"))


# The machine above finds these only by luck: a release is refused as soon as the releasing person wrote anything, and with
# four people writing at random most sequences end that way. Each case below is one sequence the machine may never reach.
FIGURE_OTHER = {**FIGURE, "basis": "Market-based"}
WRITES = {  # part -> (what the first person writes, what a second person writes over it)
    "reason": ({"reason": TEXTS["reason"][0]}, None, {"reason": TEXTS["reason"][1]}, None),
    "figure": ({}, FIGURE, {}, FIGURE_OTHER),
}


def write(doc, user, texts, figure):
    return document.edit(doc, user, version=doc["version"], texts=texts, figure=figure, figure_sent=figure is not None)


def release_by(doc, user, anonymous=False):
    inp = record(OUTCOMES[0])
    version = build(inp, doc, anonymous)
    sha = sha256_of(build(inp, document.new_doc(), anonymous).content)
    return document.release(
        doc, version, sha, anonymous=anonymous, sha256=version.sha256, user_id=user, role="approver" if user in APPROVERS else "analyst",
        at="2026-12-22T10:00:00+00:00", identity_checked=True,
    )  # fmt: skip


@pytest.mark.parametrize("part", sorted(WRITES))
@pytest.mark.parametrize("second", [None, *ANALYSTS, *APPROVERS])
@pytest.mark.parametrize("first", ANALYSTS + APPROVERS)
def test_c2_only_a_person_who_wrote_nothing_releases(part, first, second):
    """C2: an approver releases unless they wrote the text or the figure, or wrote over what someone else wrote."""
    texts, figure, texts_over, figure_over = WRITES[part]
    doc = write(document.new_doc(), first, texts, figure)
    if second:
        doc = write(doc, second, texts_over, figure_over)
    for approver in APPROVERS:
        try:
            release_by(doc, approver)
            released = True
        except ApprovalRefused:
            released = False
        wrote = approver in {first, second}
        assert released == (not wrote), f"C2: {approver} {'released' if released else 'was refused'} a {part} written by {first} and then {second}"


def test_c1_a_withdrawal_leaves_the_other_version_as_it_was():
    """C1: withdrawing the named version keeps the anonymous one and the other way round."""
    doc = write(document.new_doc(), "a1", {"reason": TEXTS["reason"][0]}, None)
    doc = release_by(release_by(doc, "p1", anonymous=False), "p2", anonymous=True)
    named, anonymous = copy.deepcopy(doc["released"]["named"]), copy.deepcopy(doc["released"]["anonymous"])
    assert named and anonymous, "C1: both versions are released"
    only_anonymous = document.withdraw(doc, anonymous=False)
    assert only_anonymous["released"] == {"named": None, "anonymous": anonymous}, f"C1: withdrawing the named version left {only_anonymous['released']}"
    only_named = document.withdraw(doc, anonymous=True)
    assert only_named["released"] == {"named": named, "anonymous": None}, f"C1: withdrawing the anonymous version left {only_named['released']}"
