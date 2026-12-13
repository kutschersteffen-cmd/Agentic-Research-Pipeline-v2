"""stewardiq-stewardos slice 1: the voting engine (arp/stewardship/voting.py), the sign-off statuses and the audit
chain (arp/domains/stewardiq/vote_workflow.py) as pure functions, no database."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from arp.domains.stewardiq import vote_workflow as wf
from arp.domains.stewardiq.rbac import ApprovalRefused
from arp.stewardship import voting
from arp.stewardship.config_store import PolicyStore, validate_voting_guidelines

DRAFT = Path(voting.__file__).parent / "data" / "house_voting_policy_draft.json"
POSITIONS = json.loads(DRAFT.read_text())["positions"]
NOW = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


def fact(key, value, director=None, grounded=True, fid=None):
    field = "value_bool" if isinstance(value, bool) else "value_text" if isinstance(value, str) else "value_num"
    return {
        "fact_id": fid or f"f_{key}_{director}", "director_name": director, "fact_key": key, "grounded": grounded,
        "value_num": None, "value_bool": None, "value_text": None, field: value,
    }  # fmt: skip


def director(name, **facts):
    return [fact(k, v, name) for k, v in facts.items()]


def run(kind, facts=(), name=None, positions=POSITIONS, escalating=False):
    return voting.evaluate(kind, name, list(facts), positions, escalating)


def outcomes(result):
    return {t["issue_id"]: t["outcome"] for t in result.trace}


def test_draft_is_the_default_guidelines():  # AC-1
    assert len(POSITIONS) == 46
    assert PolicyStore(Path("/nonexistent")).content("voting_guidelines", 0)["positions"] == POSITIONS


@pytest.mark.parametrize(
    ("description", "categories", "proponent", "expected"),
    [
        ("Election of Directors Leon J. Topalian", ["DIRECTOR ELECTIONS"], "issuer", ("director_election", "Leon J. Topalian")),
        ("DIRECTOR: Leon J. Topalian", [], "issuer", ("director_election", "Leon J. Topalian")),
        ("Elect Director Anna Berg", [], None, ("director_election", "Anna Berg")),
        ("Re-elect Jane Doe as Director", [], None, ("director_election", "Jane Doe")),
        ("Election of Class II director to serve until the 2027 Annual Meeting 2027 Richard D. Kinder", [], None, ("director_election", "Richard D. Kinder")),
        ("Election of 11 nominated directors, each for a one year term expiring in 2027 Richard D. Kinder", ["DIRECTOR ELECTIONS"], "issuer", ("director_election", "Richard D. Kinder")),  # AC-5c, the N-PX text
        ("Elect Director", [], None, ("director_election", None)),
        ("Advisory Vote to Ratify Named Executive Officers' Compensation", [], "issuer", ("say_on_pay", None)),
        ("Anything", ["SECTION 14A SAY-ON-PAY VOTES"], "issuer", ("say_on_pay", None)),
        ("Ratify KPMG LLP as Auditors", [], "issuer", ("auditor_ratification", None)),
        ("Ratify the accounting firm", [], "issuer", ("auditor_ratification", None)),
        ("Authorize Issue of Shares without Pre-emptive Rights", ["CAPITAL STRUCTURE"], "issuer", ("share_issuance", None)),
        ("Report on Climate Lobbying", ["ENVIRONMENT OR CLIMATE"], "shareholder", ("shareholder_proposal_environmental", None)),
        ("Report on Workforce Pay Gaps", ["HUMAN RIGHTS OR HUMAN CAPITAL/WORKFORCE"], "security holder", ("shareholder_proposal_social", None)),
        ("Diversity report", ["DIVERSITY, EQUITY, AND INCLUSION"], "shareholder", ("shareholder_proposal_social", None)),
        ("Independent chair", ["CORPORATE GOVERNANCE"], "shareholder", ("shareholder_proposal_governance", None)),
        ("Approve Reverse Stock Split", [], "issuer", ("other", None)),
        ("ELECT CHAIR OF MEETING", [], None, ("other", None)),  # AC-115: the text rule needs the word "director"
        ("Elect Madeleine Rydberger as Chairman of Meeting", [], None, ("other", None)),
        ("Re-elect John Smith as Director", [], None, ("director_election", "John Smith")),
        ("ELECTION OF AUDITOR", [], None, ("auditor_ratification", None)),  # AC-191
        ("Appoint PricewaterhouseCoopers as Auditor", [], None, ("auditor_ratification", None)),
        ("ELECTION OF BOARD MEMBERS - KATE SWANN", [], None, ("other", None)),
        ("Appoint Statutory Auditor Mizuno, Akihisa", [], None, ("other", None)),  # AC-199
        ("Appoint PwC as Auditors for the Sustainability Reporting", [], None, ("other", None)),
        ("RATIFY DELOITTE GMBH AS AUDITOR FOR SUSTAINABILITY REPORTING FOR FISCAL YEAR 2025", [], None, ("other", None)),
        ("Reappoint KPMG LLP as Auditors", [], None, ("auditor_ratification", None)),
    ],
)
def test_classify(description, categories, proponent, expected):  # AC-5, AC-10d, AC-10j
    assert voting.classify(description, categories, proponent) == expected


def test_director_without_facts_is_referred():  # AC-10e
    result = run("director_election", name="Ann Lee")
    assert result.direction == "refer"
    assert outcomes(result)["board.overboarding"] == "missing" and outcomes(result)["board.attendance"] == "missing"
    assert outcomes(result)["board.independence"] == "missing"  # no roles known: every role check is missing
    assert "roles" in next(t for t in result.trace if t["issue_id"] == "board.independence")["reason"]


SCOPE = {"issue_id": "pilot.scope", "outcome": "out_of_scope", "fact_ids": [],
         "reason": "Only director elections and auditor ratification get an automatic direction"}  # fmt: skip


def test_kinds_outside_the_pilot_are_referred_with_their_checks_in_the_trace():  # AC-110, AC-112, AC-114
    other = run("other")
    assert other.direction == "refer"
    assert other.trace == [{"issue_id": "general.default_management", "outcome": "passed", "reason": "follows management", "fact_ids": []}, SCOPE]
    pay = run("say_on_pay", [fact("ceo_pay_peer_percentile", 99)])
    assert pay.direction == "refer" and outcomes(pay)["pay.quantum"] == "fired" and pay.trace[-1] == SCOPE
    issuance = run("share_issuance", [fact("issuance_without_preemption_pct", 5)])
    assert issuance.direction == "refer" and outcomes(issuance)["capital.share_issuance"] == "passed" and issuance.trace[-1] == SCOPE
    assert "pilot.scope" not in outcomes(run("auditor_ratification"))


def test_fee_facts_use_their_ratio_and_fiscal_periods():  # AC-140, AC-141, AC-192, AC-215, AC-216
    def fees(audit, non_audit, audit_period="FY2025", non_audit_period="FY2025"):
        return [{**fact("audit_fees", audit), "fiscal_period": audit_period}, {**fact("non_audit_fees", non_audit), "fiscal_period": non_audit_period}]

    ok = run("auditor_ratification", fees(10, 2))
    fee = next(t for t in ok.trace if t["issue_id"] == "audit.non_audit_fees")
    assert (fee["outcome"], fee["reason"], fee["fact_ids"]) == ("passed", "0.2 from FY2025 fees", ["f_audit_fees_None", "f_non_audit_fees_None"])
    assert outcomes(run("auditor_ratification", fees(10, 15)))["audit.non_audit_fees"] == "fired"
    differ = run("auditor_ratification", fees(10, 2, non_audit_period="FY2024") + [fact("non_audit_to_audit_fee_ratio", 0.4)])
    fee = next(t for t in differ.trace if t["issue_id"] == "audit.non_audit_fees")
    assert (fee["outcome"], fee["reason"]) == ("missing", "Fee periods differ: audit_fees FY2025, non_audit_fees FY2024")
    assert differ.direction == "refer"
    for non_audit_period in ("FY2025", "FY2024"):  # no audit fees: that case comes before the periods
        zero = next(t for t in run("auditor_ratification", fees(0, 2, non_audit_period=non_audit_period)).trace if t["issue_id"] == "audit.non_audit_fees")
        assert (zero["outcome"], zero["reason"]) == ("missing", "audit_fees must be above 0")
    both = run("auditor_ratification", fees(10, 2, non_audit_period="FY2024") + [fact("auditor_tenure_years", 25)])
    assert outcomes(both)["audit.non_audit_fees"] == "missing" and outcomes(both)["audit.auditor_tenure"] == "fired"
    assert both.direction == "against"
    one = run("auditor_ratification", [fact("non_audit_to_audit_fee_ratio", 1.5), fees(10, 2)[0]])  # one fee fact: the stored ratio
    assert outcomes(one)["audit.non_audit_fees"] == "fired"


def test_committee_independence_fires():  # AC-10g
    facts = director("A", roles="audit_committee_member", independent=False, mandates=1, attendance_pct=90) + [fact("audit_committee_independence_pct", 60)]
    assert outcomes(run("director_election", facts, "A"))["board.committee_independence"] == "fired"
    # an independent director does not sit on this check
    facts = director("A", roles="audit_committee_member", independent=True, mandates=1, attendance_pct=90)
    assert "board.committee_independence" not in outcomes(run("director_election", facts, "A"))


def test_gender_diversity_fires_and_independence_passes():  # AC-10h
    facts = director("A", roles="nomination_committee_chair", mandates=1, attendance_pct=90) + [fact("women_on_board_pct", 20), fact("board_independence_pct", 80)]
    got = outcomes(run("director_election", facts, "A"))
    assert got["board.gender_diversity"] == "fired" and got["board.independence"] == "passed"


def test_responsiveness_fires_on_dissent():  # AC-10i
    facts = director("A", roles="compensation_committee_chair", mandates=1, attendance_pct=90) + [fact("prior_say_on_pay_support_pct", 60)]
    assert outcomes(run("director_election", facts, "A"))["board.responsiveness"] == "fired"


def test_share_issuance_fires():  # AC-10j
    result = run("share_issuance", [fact("issuance_without_preemption_pct", 25)])
    assert outcomes(result)["capital.share_issuance"] == "fired" and result.direction == "refer"  # outside the pilot


def test_controlled_company_uses_its_own_limit():  # AC-10k
    facts = director("A", roles="nomination_committee_chair", mandates=1, attendance_pct=90)
    facts += [fact("board_independence_pct", 45), fact("controlled_company", True), fact("women_on_board_pct", 40)]
    assert outcomes(run("director_election", facts, "A"))["board.independence"] == "passed"


def test_parameter_set_to_null_skips_the_check():  # AC-14
    positions = [{**p, "parameters": {**p["parameters"], "min_attendance_pct": None}} if p["issue_id"] == "board.attendance" else p for p in POSITIONS]
    facts = director("A", roles="board_chair", mandates=1, attendance_pct=10)
    result = run("director_election", facts, "A", positions=positions)
    assert outcomes(result)["board.attendance"] == "skipped" and result.direction == "for"


def test_check_without_its_position_is_skipped_in_the_trace():
    positions = [p for p in POSITIONS if p["issue_id"] != "pay.quantum"]
    result = run("say_on_pay", [fact("ceo_pay_peer_percentile", 99)], positions=positions)
    assert outcomes(result)["pay.quantum"] == "skipped" and result.direction == "refer"


def test_ungrounded_fact_never_decides():  # AC-12
    facts = [fact("mandates", 9, "A", grounded=False, fid="bad"), fact("attendance_pct", 10, "A", grounded=False)]
    facts += director("A", roles="board_chair")
    result = run("director_election", facts, "A")
    assert outcomes(result)["board.attendance"] == "missing"
    assert next(t for t in result.trace if t["issue_id"] == "board.overboarding")["fact_ids"] == ["bad"]


def test_latest_grounded_fact_wins_and_directors_are_matched_by_casefold_name():
    facts = [fact("attendance_pct", 10, "anna berg", fid="old"), fact("attendance_pct", 99, " ANNA BERG ", fid="new")]
    facts += director("Anna Berg", roles="board_chair", mandates=1)
    got = outcomes(run("director_election", facts, "Anna Berg"))
    assert got["board.attendance"] == "passed"
    assert outcomes(run("director_election", facts, "Carl Dahl"))["board.attendance"] == "missing"  # another director's facts are not used


def test_engagement_escalation_fires_for_the_board_chair():  # AC-13
    facts = director("A", roles="board_chair", mandates=1, attendance_pct=90)
    assert outcomes(run("director_election", facts, "A", escalating=True))["stewardship.engagement_escalation"] == "fired"
    assert outcomes(run("director_election", facts, "A"))["stewardship.engagement_escalation"] == "passed"


def test_not_checked_positions_and_case_by_case_refer():  # AC-7b, AC-10a, AC-10c
    chair = director("A", roles="nomination_committee_chair", mandates=1, attendance_pct=90) + [fact("board_independence_pct", 80), fact("women_on_board_pct", 50)]
    got = outcomes(run("director_election", chair, "A"))
    assert got["board.tenure_refreshment"] == got["board.election_practices"] == "not_checked"
    assert run("shareholder_proposal_environmental").direction == "refer"  # outside the pilot (AC-111)
    assert outcomes(run("shareholder_proposal_environmental"))["climate.shareholder_proposals"] == "not_checked"
    social = run("shareholder_proposal_social")
    assert social.direction == "refer"
    assert [t["issue_id"] for t in social.trace] == ["social.workforce", "social.shareholder_proposals", "pilot.scope"]  # draft order


def test_trace_follows_the_checks_table_order():
    facts = director("A", roles="board_chair,nomination_committee_chair", mandates=1, attendance_pct=90)
    facts += [fact("board_independence_pct", 80), fact("women_on_board_pct", 50)]
    ids = [t["issue_id"] for t in run("director_election", facts, "A").trace]
    assert ids[:5] == ["board.independence", "board.overboarding", "board.attendance", "board.gender_diversity", "stewardship.engagement_escalation"]


def test_guideline_validation():  # AC-3
    validate_voting_guidelines(json.loads(DRAFT.read_text()))
    bad = json.loads(DRAFT.read_text())
    bad["positions"][3]["rationale"] = ""
    with pytest.raises(ValueError, match="board.overboarding needs a rationale"):
        validate_voting_guidelines(bad)
    bad = json.loads(DRAFT.read_text())
    bad["positions"][1]["issue_id"] = bad["positions"][0]["issue_id"]
    with pytest.raises(ValueError, match="listed twice"):
        validate_voting_guidelines(bad)
    for change, message in [({"action": "maybe"}, "action must be one of"), ({"vote_target": ""}, "vote_target"), ({"parameters": []}, "parameters")]:
        bad = json.loads(DRAFT.read_text())
        bad["positions"][0].update(change)
        with pytest.raises(ValueError, match=message):
            validate_voting_guidelines(bad)
    with pytest.raises(ValueError, match="lists positions"):
        validate_voting_guidelines({})


# --- Sign-off ----------------------------------------------------------------------------------------------------


def rec(**changes):
    base = {
        "rec_id": "r1", "item_id": "i1", "meeting_id": "m1", "policy_version": 0, "item_kind": "other", "director_name": None,
        "policy_direction": "for", "final_direction": "for", "status": "evaluated", "trace": [], "evaluated_by": "analyst1",
        "override_by": None, "override_reason": None, "approved_by": None, "approved_at": None, "created_at": NOW, "updated_at": NOW,
    }  # fmt: skip
    return {**base, **changes}


def test_approve_refuses_the_model_actor():  # AC-19d
    with pytest.raises(ApprovalRefused, match="Rule R1: the reserved actor 'model' cannot approve"):
        wf.approve(rec(), "model", "approver", NOW)


def test_approve_needs_a_second_approver():  # AC-19a, AC-19b, AC-19c
    with pytest.raises(ApprovalRefused, match="Four-eyes rule: approve vote recommendation needs an approver who is not an author"):
        wf.approve(rec(evaluated_by="approver1"), "approver1", "approver", NOW)
    with pytest.raises(ApprovalRefused, match="Requires role 'approver' for approve vote recommendation"):
        wf.approve(rec(), "analyst1", "analyst", NOW)
    done = wf.approve(rec(evaluated_by="approver1"), "Approver2", "approver", NOW)
    assert (done["status"], done["approved_by"], done["approved_at"]) == ("approved", "approver2", NOW)


def test_refer_and_approved_recommendations_cannot_be_approved():  # AC-19e, AC-19h, AC-19i
    with pytest.raises(wf.VoteRefused, match="A refer recommendation needs an override first") as e:
        wf.approve(rec(status="refer", policy_direction="refer", final_direction="refer"), "approver1", "approver", NOW)
    assert e.value.status == 409
    done = rec(status="approved", approved_by="approver1")
    for call in (lambda: wf.approve(done, "approver2", "approver", NOW), lambda: wf.request_override(done, "against", "x" * 25, "approver2", NOW)):
        with pytest.raises(wf.VoteRefused, match="Approved recommendations are final") as e:
            call()
        assert e.value.status == 409


def test_override_rules_and_reject():  # AC-18a, AC-18b, AC-19f, AC-19j
    for direction, reason in [("against", "too short"), ("sideways", "x" * 25)]:
        with pytest.raises(wf.VoteRefused) as e:
            wf.request_override(rec(), direction, reason, "analyst1", NOW)
        assert e.value.status == 422
    asked = wf.request_override(rec(policy_direction="for"), "against", " " + "x" * 25 + " ", "analyst1", NOW)
    assert (asked["status"], asked["final_direction"], asked["override_by"], asked["override_reason"]) == ("override_requested", "against", "analyst1", "x" * 25)
    with pytest.raises(ApprovalRefused, match="Four-eyes rule: reject override needs an approver who is not an author"):
        wf.reject_override({**asked, "override_by": "approver1"}, "approver1", "approver", NOW)
    back = wf.reject_override(asked, "approver1", "approver", NOW)
    assert (back["status"], back["final_direction"], back["override_by"], back["override_reason"]) == ("evaluated", "for", None, None)
    with pytest.raises(wf.VoteRefused, match="No override is waiting"):
        wf.reject_override(rec(), "approver1", "approver", NOW)
    refer = wf.request_override(rec(status="refer", policy_direction="refer", final_direction="refer"), "for", "x" * 25, "analyst1", NOW)
    assert wf.reject_override(refer, "approver1", "approver", NOW)["status"] == "refer"


def test_evaluation_creates_changes_and_skips():  # AC-15, AC-17b, AC-19g
    item = {"rec_id": "r1", "item_id": "i1", "meeting_id": "m1", "item_kind": "other", "director_name": None}
    ev = voting.Evaluation("for", [])
    outcome, row = wf.after_evaluation(None, ev, item, 0, "analyst1", NOW)
    assert outcome == "evaluated" and row["evaluated_by"] == "analyst1" and row["created_at"] == NOW
    assert wf.after_evaluation(row, ev, item, 0, "approver1", NOW) == ("unchanged", None)  # evaluated_by stays
    changed = wf.after_evaluation(row, voting.Evaluation("against", []), item, 0, "approver1", NOW)[1]
    assert changed["evaluated_by"] == "approver1" and changed["final_direction"] == "against"
    assert wf.after_evaluation(row, ev, item, 1, "analyst1", NOW)[0] == "evaluated"  # a new guideline version
    assert wf.after_evaluation({**row, "status": "approved"}, ev, item, 0, "a", NOW) == ("skipped_approved", None)
    assert wf.after_evaluation({**row, "status": "override_requested"}, ev, item, 0, "a", NOW) == ("skipped_override", None)


# --- Audit chain -------------------------------------------------------------------------------------------------


def chain(n=3):
    events, prev = [], None
    for i in range(1, n + 1):
        prev = wf.make_event(prev, i * 2, "r1", "evaluate", "analyst1", "analyst", NOW, None if i == 1 else rec(), rec(status="evaluated"))
        events.append(prev)
    return events


def test_chain_is_valid_and_links_from_genesis():  # AC-20
    events = chain()
    assert events[0]["prev_hash"] == wf.GENESIS and events[1]["prev_hash"] == events[0]["hash"]
    assert wf.broken_events(events) == []


@pytest.mark.parametrize("field", ["before", "actor_role", "at", "actor", "after", "rec_id", "action", "event_id"])
def test_chain_detects_a_changed_column(field):  # AC-21
    events = chain()
    new = {"before": {"x": 1}, "at": NOW.replace(year=2025), "event_id": 3}.get(field, "tampered")
    events[1] = {**events[1], field: new}
    assert events[1]["event_id"] in wf.broken_events(events)


def test_chain_detects_a_removed_or_reordered_event():
    events = chain()
    assert wf.broken_events([events[0], events[2]]) == [events[2]["event_id"]]
    assert wf.broken_events([{**events[0], "prev_hash": "x"}, *events[1:]])[0] == events[0]["event_id"]
