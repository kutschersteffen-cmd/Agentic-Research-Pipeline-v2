"""Engagement case studies, slice 1 (spec engagement-case-studies): content, problems, editing and release rules.
No database: the record is built in memory (see case_study_helpers)."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from arp.domains.stewardiq import case_studies  # noqa: F401  (the package imports)
from arp.domains.stewardiq.case_studies import document
from arp.domains.stewardiq.case_studies.content import build, sha256_of
from arp.domains.stewardiq.rbac import ApprovalRefused
from arp.schemas.engagement import (
    ActivityType,
    Commitment,
    Contact,
    CorrespondenceEntry,
    CorrespondenceType,
    EscalationStage,
    EscalationTransition,
    IssueStatus,
    MilestoneStage,
    MilestoneTransition,
    Objective,
    ObjectiveType,
)
from tests.case_study_helpers import A, B, codes, content_of, doc_with, fact, inputs_x, issue_x


def test_the_record_as_it_stands_has_no_problems_ac1_2_3_4():
    version = content_of(inputs_x())
    c = version.content
    assert c["reason"] == "No target for scope 1 emissions."
    assert c["next_step"] == "The engagement is closed."
    assert "Set a 2030 target" in c["goal"] and "2026-06-30" in c["goal"]
    assert all(s in c["result"] for s in ("Target of 30 % published.", "Report 2025", "Target set."))
    assert [(e["date"], e["text"]) for e in c["timeline"]] == [
        ("2025-02-03", "Opened"), ("2025-04-10", "Commitment made"), ("2025-04-10", "Meeting"),
        ("2026-04-20", "Commitment verified"), ("2026-05-04", "Closed"),
    ]  # fmt: skip
    assert "Met Erika Muster." not in json.dumps(c) and version.problems == []


def test_a_missing_reason_or_goal_is_a_gap_ac5_6():
    assert codes(content_of(inputs_x(issue_x(rationale="")))) == [("gap", "reason")]
    assert codes(content_of(inputs_x(issue_x(objectives=[])))) == [("gap", "goal")]
    assert (
        content_of(inputs_x(issue_x(rationale="", source_detail="Controversy screen"))).content["reason"] == "Controversy screen"
    )


def test_people_are_removed_from_the_record_and_checked_in_texts_ac7_8_9_10_11():
    def with_outcome(text: str):
        objective = Objective(description="d", objective_type=ObjectiveType.STRATEGIC, outcome=text)
        return content_of(inputs_x(issue_x(objectives=[objective])))

    assert "Chair agreed." in with_outcome("Erika Muster agreed.").content["result"]
    assert with_outcome("Erika Muster agreed.").problems == []
    one = with_outcome("Ms Muster agreed.")
    assert [(p["code"], p["value"]) for p in one.problems] == [("person", "Muster")]
    named = replace(
        inputs_x(),
        record=inputs_x().record.model_copy(
            update={"contacts": [inputs_x().record.contacts[0].model_copy(update={"name": "Li Wu"})]}
        ),
    )
    assert ("person", "reason") in codes(content_of(named, doc_with({"reason": ("Li Wu agreed.", [A])})))
    assert ("person", "reason") in codes(content_of(inputs_x(), doc_with({"reason": ("Logger agreed.", [A])})))
    closing = issue_x(
        correspondence=[
            CorrespondenceEntry(
                type=CorrespondenceType.OTHER, summary="Outcome (closed): Agreed with logger_one.", logged_by="logger_one"
            )
        ]
    )
    assert "Agreed with a colleague." in content_of(inputs_x(closing)).content["result"]


def test_a_word_of_four_letters_only_counts_in_the_same_case():
    contact = inputs_x().record.contacts[0].model_copy(update={"name": "Hans Hahn"})
    inp = replace(inputs_x(), record=inputs_x().record.model_copy(update={"contacts": [contact]}))
    assert ("person", "reason") in codes(content_of(inp, doc_with({"reason": ("Mr Hahn agreed.", [A])})))
    assert ("person", "reason") not in codes(content_of(inp, doc_with({"reason": ("The hahn agreed.", [A])})))


def test_an_open_issue_says_ongoing_and_what_comes_next_ac12_13():
    open_commitment = Commitment(text="Publish a target", made_at="2026-01-01T00:00:00+00:00", target_date="2026-12-01")
    version = content_of(inputs_x(issue_x(status=IssueStatus.OPEN, commitments=[open_commitment], correspondence=[])))
    assert version.content["header"]["status"] == "Ongoing"
    assert "Publish a target" in version.content["next_step"] and "2026-12-01" in version.content["next_step"]
    assert ("gap", "next_step") in codes(
        content_of(inputs_x(issue_x(status=IssueStatus.OPEN, commitments=[], correspondence=[])))
    )


def test_a_long_timeline_keeps_the_first_the_last_and_six_by_kind_ac14():
    activities = [
        CorrespondenceEntry(date=f"2025-12-{d:02d}T09:00:00+00:00", type=CorrespondenceType.CALL, summary="call")
        for d in range(1, 31)
    ]
    milestones = [
        MilestoneTransition(stage=MilestoneStage.CONTACTED, changed_at=f"2025-0{m}-15T09:00:00+00:00") for m in (4, 5, 6, 7, 8)
    ]
    steps = [
        EscalationTransition(
            stage=EscalationStage.ESCALATION_TO_CHAIR, changed_at=f"2025-{m:02d}-20T09:00:00+00:00", decided_by="x"
        )
        for m in (9, 10)
    ]
    issue = issue_x(
        status=IssueStatus.OPEN, commitments=[], correspondence=activities, milestone_history=milestones, escalation_history=steps
    )
    c = content_of(inputs_x(issue)).content
    texts = [e["text"] for e in c["timeline"]]
    assert len(texts) == 8 and texts[0] == "Opened" and texts[-1] == "Call"
    assert texts.count("Escalation: escalation to chair") == 2 and texts.count("Milestone: contacted") == 4
    assert [e["date"] for e in c["timeline"] if e["text"] == "Milestone: contacted"] == [f"2025-0{m}-15" for m in (5, 6, 7, 8)]
    assert c["timeline_more"] == "and 30 further entries"


def test_a_closed_issue_without_a_status_event_has_no_close_date_ac15():
    c = content_of(inputs_x(replace(inputs_x(), closed_on=None).issue, closed_on=None)).content
    assert c["timeline"][-1]["text"] == "Closed, date not recorded" and c["header"]["period"].endswith("to closed")
    typed = issue_x(
        correspondence=[
            CorrespondenceEntry(
                date="2025-05-01T00:00:00+00:00",
                type=CorrespondenceType.OTHER,
                summary="s",
                activity_type=ActivityType.AGM_INTERVENTION,
            )
        ]
    )
    assert "Agm intervention" in [e["text"] for e in content_of(inputs_x(typed)).content["timeline"]]


def test_influence_levels_come_from_the_reported_view_only_ac16_17():
    assert "Influence level" not in content_of(inputs_x()).content["result"]
    assert "Influence level 4." in content_of(replace(inputs_x(), levels={"obj_1": "4"})).content["result"]


def test_a_text_of_the_record_that_is_too_long_is_a_problem_ac18():
    long = Objective(description="x" * 3000, objective_type=ObjectiveType.STRATEGIC)
    assert ("too_long", "goal") in codes(content_of(inputs_x(issue_x(objectives=[long]))))


def test_numbers_in_a_persons_text_must_come_from_the_record_ac22_23_24():
    def numbers(text: str):
        return [p["value"] for p in content_of(inputs_x(), doc_with({"result": (text, [A])})).problems if p["code"] == "number"]

    assert numbers("Emissions fell by 45 %.") == ["45"]
    assert numbers("Emissions fell by 20 %.") == ["20"]  # 20 is only the day of 2026-04-20
    assert numbers("Scope 1 had no target.") == [] and numbers("Since 2025, 30 % of 1,000.") == ["1,000"]
    assert numbers("On 2026-04-20 and 2026-05-04 and 2026-05-05.") == [
        "05",
        "05",
    ]  # a full date of the record is fine; of another day only its year is


def test_a_phrase_of_the_blocklist_and_a_simulated_or_restricted_case_block_ac41_42_43():
    blocklist = {"phrases": [{"phrase": "world-leading", "category": "overclaiming"}]}
    inp = replace(inputs_x(), blocklist=blocklist)
    assert ("phrase", "reason") in codes(content_of(inp, doc_with({"reason": ("A world leading plan.", [A])})))
    assert ("simulated", "issue") in codes(content_of(inputs_x(issue_x(data_source="mock_voice_seed"))))
    assert ("restricted", "issue") in codes(content_of(replace(inputs_x(), restricted=True)))


def _figure(**over) -> dict:
    return {"field_id": "scope1", "basis": "", "year_from": 2024, "year_to": 2026, "authors": [A], **over}


def test_the_figure_shows_both_values_and_the_change_ac27_28_32():
    facts = {2024: fact(100.0), 2026: fact(80.0)}
    c = content_of(replace(inputs_x(), facts=facts), doc_with(figure=_figure())).content["figure"]
    assert (c["from"]["value"], c["to"]["value"], c["to"]["unit"], c["change"]) == (100.0, 80.0, "t", "-20.0 %")
    assert c["to"]["source"] == "Alpha Steel Annual Report"
    zero = content_of(replace(inputs_x(), facts={2024: fact(0.0), 2026: fact(80.0)}), doc_with(figure=_figure()))
    assert zero.content["figure"]["change"] == "n/a" and zero.problems == []


@pytest.mark.parametrize(
    "facts",
    [
        {2024: fact(100.0), 2026: fact(80.0, "EUR")},  # AC-29 two units
        {2024: fact(100.0), 2026: fact(80.0, status="pending_review")},  # AC-30
        {2024: fact(100.0), 2026: fact(80.0, internal_only=True)},  # AC-31
        {2024: fact(100.0), 2026: fact(80.0, simulated=True)},
        {2024: fact(100.0), 2026: fact(None)},
        {2024: fact(100.0), 2026: None},
    ],
)
def test_a_figure_that_cannot_be_used_is_a_problem_and_shows_no_value_ac29_30_31(facts):
    version = content_of(replace(inputs_x(), facts=facts), doc_with(figure=_figure()))
    assert [c for c, _ in codes(version)] == ["figure"] and version.content["figure"] is None
    assert "80" not in json.dumps(version.content)


def test_the_anonymous_text_has_one_article_before_the_company():
    inp = inputs_x(issue_x(rationale="A letter to the Alpha Steel AG board. The Alpha Steel AG chair answered."))
    assert content_of(inp, anonymous=True).content["reason"] == "A letter to the company board. The company chair answered."


def test_the_anonymous_version_names_nobody_ac48_49_50_51_52():
    evidence = Commitment(
        text="Publish a target", made_at="2025-04-10T09:00:00+00:00", status="verified", validated_at="2026-04-20T09:00:00+00:00",
        evidence='Alpha Steel Annual Report, page 12: "Target set"',
    )  # fmt: skip
    inp = inputs_x(issue_x(commitments=[evidence], rationale="Alpha Steel AG (DE000A0TEST1) has no target."))
    anon = content_of(inp, anonymous=True)
    assert anon.problems == [] and anon.content["header"]["company"] == "Steel company"
    assert "Alpha" not in json.dumps(anon.content) and "DE000A0TEST1" not in json.dumps(anon.content)
    assert anon.content["reason"] == "the company (the company) has no target."
    assert 'Verified: Publish a target ("Target set").' in anon.content["result"]
    colon = evidence.model_copy(update={"evidence": 'Alpha Steel Annual Report: "Target set"'})
    assert (
        'Publish a target ("Target set").' in content_of(inputs_x(issue_x(commitments=[colon])), anonymous=True).content["result"]
    )
    assert (
        content_of(replace(inputs_x(), record=inputs_x().record.model_copy(update={"sector": None})), anonymous=True).content[
            "header"
        ]["company"]
        == "A company"
    )
    named = content_of(inp)
    assert "Alpha Steel AG" in named.content["reason"]


def test_the_source_of_a_figure_is_generic_in_the_anonymous_version_ac50():
    inp = replace(inputs_x(), facts={2024: fact(100.0), 2026: fact(80.0, from_provider=True)})
    figure = content_of(inp, doc_with(figure=_figure()), anonymous=True).content["figure"]
    assert (figure["from"]["source"], figure["to"]["source"]) == ("Company report", "Data provider")


def test_what_still_points_to_the_company_is_a_problem_ac53_54_55_56():
    def anon_codes(name: str, text: str, ident: tuple = ()):
        inp = replace(inputs_x(), names=(name,), identifiers=ident)
        return content_of(inp, doc_with({"reason": (text, [A])}), anonymous=True), content_of(
            inp, doc_with({"reason": (text, [A])})
        )

    anon, named = anon_codes("Thyssen Krupp AG", "Krupp agreed.")
    assert [(p["code"], p["value"]) for p in anon.problems] == [("name", "Krupp")] and named.problems == []
    assert ("name", "Aker") in [(p["code"], p["value"]) for p in anon_codes("Aker BP ASA", "Aker agreed.")[0].problems]
    assert ("name", "reason") in codes(anon_codes("Alpha Steel AG", "See DE000A0TEST1.")[0])
    assert anon_codes("ALL Corp", "All sites are covered.", ("ALL",))[0].content["reason"] == "All sites are covered."


def test_an_edit_needs_the_current_version_and_remembers_who_wrote_ac19_20_21_25():
    doc = document.edit(
        document.new_doc(), A, version=0, texts={"reason": "Emissions had no target."}, figure=None, figure_sent=False
    )
    assert doc["version"] == 1 and doc["texts"]["reason"] == {"value": "Emissions had no target.", "authors": [A]}
    with pytest.raises(document.VersionConflict):
        document.edit(doc, A, version=0, texts={}, figure=None, figure_sent=False)
    same = document.edit(doc, B, version=1, texts={"reason": "Emissions had no target."}, figure=None, figure_sent=False)
    assert same["texts"]["reason"]["authors"] == [A]  # saving the stored value again adds nobody
    changed = document.edit(
        same, B, version=2, texts={"reason": "Emissions had no clear target."}, figure=None, figure_sent=False
    )
    assert changed["texts"]["reason"]["authors"] == [A, B] and document.authors(changed) == [A, B]
    back = document.edit(changed, A, version=3, texts={"reason": None}, figure=None, figure_sent=False)
    assert back["texts"] == {} and back["version"] == 4
    with pytest.raises(ValueError, match="longer than 600"):
        document.edit(doc, A, version=1, texts={"reason": "x" * 601}, figure=None, figure_sent=False)


def _release(
    doc: dict, user: str, role: str, *, anonymous: bool = False, inp=None, sha: str | None = None, checked: bool = False
):
    inp = inp or inputs_x()
    version = build(inp, doc, anonymous)
    return document.release(
        doc, version, sha256_of(build(inp, document.new_doc(), anonymous).content), anonymous=anonymous,
        sha256=sha or version.sha256, user_id=user, role=role, at="2026-12-22T10:00:00+00:00", identity_checked=checked,
    )  # fmt: skip


def test_nobody_releases_what_they_wrote_ac33_34_35_37_38():
    doc = doc_with({"reason": ("Emissions had no target.", [A])})
    with pytest.raises(ApprovalRefused, match="Four-eyes rule: releasing a case study needs an approver who is not an author"):
        _release(doc_with({"reason": ("Emissions had no target.", [A]), "goal": ("Set a target.", [B])}), B, "approver")
    with pytest.raises(ApprovalRefused):
        _release(doc, A, "analyst")
    released = _release(doc, B, "approver")
    assert released["released"]["named"]["by"] == B and released["released"]["anonymous"] is None
    later = {**released, "texts": {**released["texts"], "goal": {"value": "Set a target.", "authors": ["analyst_c"]}}}
    with pytest.raises(ApprovalRefused):
        _release(later, A, "approver")  # A wrote the reason that stands in the content
    shared = doc_with({"reason": ("Emissions had no target.", [B, A])})
    with pytest.raises(ApprovalRefused):
        _release(shared, B, "approver")
    nothing = _release(document.new_doc(), B, "approver")
    assert document.edit(nothing, A, version=0, texts={}, figure=None, figure_sent=False)["version"] == 1


def test_a_release_checks_content_problems_and_identity_in_that_order_ac39_40_57():
    doc = doc_with({"reason": ("Emissions had no target.", [A])})
    with pytest.raises(document.StaleContent):
        _release(doc, B, "approver", sha="0" * 64)
    gap = inputs_x(issue_x(rationale=""))
    with pytest.raises(document.HasProblems) as problem:
        _release(document.new_doc(), B, "approver", inp=gap)
    assert problem.value.problems == [{"code": "gap", "part": "reason", "value": ""}]
    with pytest.raises(document.IdentityUnchecked):
        _release(doc, B, "approver", anonymous=True)
    assert _release(doc, B, "approver", anonymous=True, checked=True)["released"]["anonymous"]["by"] == B


def test_a_released_version_stays_while_the_record_and_the_texts_move_ac44_45_46_47():
    doc = _release(doc_with({"reason": ("Emissions had no target.", [A])}), B, "approver")
    frozen = doc["released"]["named"]
    edited = document.edit(doc, A, version=0, texts={"goal": "Set a clear target."}, figure=None, figure_sent=False)
    assert edited["released"]["named"] == frozen
    inp = inputs_x()
    record_now = sha256_of(build(inp, document.new_doc(), False).content)
    assert frozen["record_sha256"] == record_now  # a person's text does not count
    moved = inputs_x(
        issue_x(
            objectives=[Objective(description="Set a 2030 target", objective_type=ObjectiveType.STRATEGIC, outcome="Changed.")]
        )
    )
    assert frozen["record_sha256"] != sha256_of(build(moved, document.new_doc(), False).content)
    both = _release(doc, B, "approver", anonymous=True, checked=True)
    assert document.withdraw(both, anonymous=True)["released"] == {"named": frozen, "anonymous": None}
    with pytest.raises(document.NothingReleased):
        document.withdraw(doc, anonymous=True)


def test_numbers_with_a_unit_attached_are_numbers_too_ac22():
    def numbers(text: str):
        return [p["value"] for p in content_of(inputs_x(), doc_with({"result": (text, [A])})).problems if p["code"] == "number"]

    assert (
        numbers("Emissions fell by 45kt.") == ["45"]
        and numbers("It paid EUR 45m.") == ["45"]
        and numbers("About 12.5bn in total.") == ["12.5"]
    )
    assert numbers("Identifier GB000OLDALP1 and CO2 are no numbers.") == []


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("Eni S.p.A.", "Eni agreed."),
        ("HP, Inc.", "HP agreed."),
        ("NN Group N.V.", "NN Group agreed."),
        ("Foo p.l.c.", "Foo agreed."),
        ("ASM International N.V.", "ASM International agreed."),
    ],
)
def test_a_company_is_known_without_its_legal_form_ac52_53(name: str, text: str):
    inp = replace(inputs_x(), names=(name,), identifiers=())
    anon = content_of(inp, doc_with({"reason": (text, [A])}), anonymous=True)
    assert anon.problems == [] and anon.content["reason"] == "the company agreed."


def test_a_contact_without_a_name_does_not_block_a_release():
    record = inputs_x().record.model_copy(update={"contacts": [Contact(name="  ", role="Chair"), *inputs_x().record.contacts]})
    assert content_of(replace(inputs_x(), record=record), doc_with({"reason": ("A plain reason.", [A])})).problems == []


def test_activities_of_one_day_are_ordered_by_time_not_by_name_ac14():
    day = "2025-06-01"
    calls = [
        CorrespondenceEntry(date=f"{day}T{hour}:00:00+00:00", type=CorrespondenceType.CALL, summary=hour) for hour in ("15", "08")
    ]
    meeting = CorrespondenceEntry(date=f"{day}T11:00:00+00:00", type=CorrespondenceType.MEETING, summary="m")
    issue = issue_x(status=IssueStatus.OPEN, commitments=[], correspondence=[*calls, meeting])
    assert [e["text"] for e in content_of(inputs_x(issue)).content["timeline"]][1:] == ["Call", "Meeting", "Call"]


def test_the_closing_text_is_only_said_for_a_closed_issue_ac3():
    assert "Target set." in content_of(inputs_x()).content["result"]
    reopened = issue_x(status=IssueStatus.OPEN)
    assert "Target set." not in content_of(inputs_x(reopened)).content["result"]


def test_a_figure_needs_two_different_years():
    figure = {"field_id": "scope1", "basis": "", "year_from": 2024, "year_to": 2024}
    with pytest.raises(ValueError, match="two different years"):
        document.edit(document.new_doc(), A, version=0, texts={}, figure=figure, figure_sent=True)


def test_a_change_that_rounds_to_zero_has_no_minus_sign_ac28():
    facts = {2024: fact(100000.0), 2026: fact(99999.99)}
    assert content_of(replace(inputs_x(), facts=facts), doc_with(figure=_figure())).content["figure"]["change"] == "0.0 %"
