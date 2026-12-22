"""The first house policy (arp/stewardship/data/am_house_voting_policy.json): the limits of the guidelines, checked
through the rules engine at and just past each limit. The numbers here come from the guidelines, not from the file."""

from __future__ import annotations

from datetime import date

import pytest

from arp.stewardship import voting_rules as vr
from arp.stewardship.config_store import validate_voting_guidelines
from arp.stewardship.style import load
from tests.test_voting_rules import decision, entries, fact

POLICY = load("am_house_voting_policy.json")
DIRECTOR = {
    "independent": True, "is_executive": False, "mandates": 2, "attendance_pct": 95, "director_since_year": 2023, "roles": "none",
}  # fmt: skip
BOARD = {
    "board_independence_pct": 80, "controlled_company": False, "key_committees_exist": True, "audit_committee_independence_pct": 100,
    "compensation_committee_independence_pct": 100, "nomination_committee_independence_pct": 100, "audit_chair_financial_expert": True,
    "chair_ceo_combined": False, "lead_independent_director": True, "chair_is_former_ceo": False, "women_on_board_pct": 40,
    "prior_say_on_pay_support_pct": 95, "dual_class": False, "ungc_fail": False, "controversy_severity": 1,
}  # fmt: skip
PAY = {
    "performance_period_years": 3, "bonus_exceeds_long_term": False, "fixed_pay_share_pct": 15, "long_term_share_pct": 65, "clawback_in_place": True, "malus_in_place": True,
    "ownership_guideline_in_place": True, "incentive_caps_in_place": True, "ceo_pay_peer_percentile": 45, "severance_multiple": 2,
    "single_trigger": False, "targets_disclosed": True, "individual_pay_disclosed": True, "pay_peer_group_disclosed": True,
    "undisclosed_discretion": False, "nonfinancial_metric_in_pay": True, "long_term_share_price_only": False,
}  # fmt: skip
AUDIT = {
    "non_audit_to_audit_fee_ratio": 0.2, "audit_fees_itemised": True, "auditor_tenure_years": 8, "auditor_retention_explained": True,
    "auditor_change_unexplained": False, "lead_partner_disclosed": True, "lead_partner_years": 3,
}  # fmt: skip
NOMINATION, CHAIR, PAY_CHAIR = ({"roles": f"{r}_chair"} for r in ("nomination_committee", "board", "compensation_committee"))


def vote(text, facts, director=None, market="DE", sector="Financials", **context):
    rows = [fact(k, v) for k, v in facts.items() if v is not None]
    rows += [fact(k, v, "Anna Berg") for k, v in (director or {}).items() if v is not None]
    return vr.evaluate_item(POLICY, vr.Item(text), rows, vr.MeetingContext(market, sector, date(2027, 5, 14), **context))


def elect(board=None, market="US", sector="Financials", **director):
    return vote("Elect Director: Anna Berg", {**BOARD, **(board or {})}, {**DIRECTOR, **director}, market, sector)


def test_the_policy_is_valid_and_every_kind_has_a_rule():
    validate_voting_guidelines(POLICY)
    checked = vr.check(POLICY)
    # transactions and takeover defences always go to a person, so neither needs a default
    assert checked.warnings == ["no default rule for takeover_defence", "no default rule for merger_acquisition"]


@pytest.mark.parametrize(("director", "board", "market", "direction"), [
    ({}, {}, "US", "for"),
    # independence: more than half of the board, 33% when controlled or in emerging markets; from year 11 not independent
    ({"independent": False}, {"board_independence_pct": 50}, "US", "against"),
    ({"independent": False}, {"board_independence_pct": 51}, "US", "for"),
    ({"director_since_year": 2016}, {"board_independence_pct": 50}, "US", "against"),
    ({"director_since_year": 2017}, {"board_independence_pct": 50}, "US", "for"),
    ({"independent": False}, {"board_independence_pct": 33, "controlled_company": True}, "US", "for"),
    ({"independent": False}, {"board_independence_pct": 32, "controlled_company": True}, "US", "against"),
    ({"independent": False}, {"board_independence_pct": 32}, "BR", "against"),
    ({"independent": False}, {"board_independence_pct": 33}, "BR", "for"),
    ({"independent": False}, {"board_independence_pct": 32}, "JP", "against"),
    ({"independent": False}, {"board_independence_pct": 33}, "JP", "refer"),
    ({"independent": False}, {"board_independence_pct": 40}, "JP", "refer"),
    # key committees: at least half independent, a financial expert in the chair, no executives on the audit committee
    ({"roles": "audit_committee_member", "independent": False}, {"audit_committee_independence_pct": 49}, "US", "against"),
    ({"roles": "audit_committee_member", "independent": False}, {"audit_committee_independence_pct": 50}, "US", "for"),
    ({"roles": "audit_committee_member", "independent": False, "is_executive": True}, {}, "US", "against"),
    (NOMINATION, {"compensation_committee_independence_pct": 49}, "US", "against"),
    (NOMINATION, {"audit_chair_financial_expert": False}, "US", "against"),
    ({}, {"key_committees_exist": False}, "US", "against"),
    # mandates: five seats, an executive three; the own seat of a CEO counts twice, so one external seat is the limit
    ({"mandates": 5, "weighted_mandates": 5}, {}, "US", "for"),
    ({"mandates": 6}, {}, "US", "against"),
    ({"mandates": 3, "weighted_mandates": 6}, {}, "US", "against"),
    ({"mandates": 3}, {}, "US", "refer"),  # doubled seats could matter and nobody counted them yet
    ({"is_executive": True, "independent": False, "mandates": 1}, {}, "US", "for"),
    ({"is_executive": True, "independent": False, "mandates": 2}, {}, "US", "refer"),
    ({"is_executive": True, "independent": False, "mandates": 4}, {}, "US", "against"),
    ({"is_executive": True, "independent": False, "mandates": 3, "weighted_mandates": 3}, {}, "US", "for"),
    ({"is_executive": True, "independent": False, "mandates": 3, "weighted_mandates": 4}, {}, "US", "against"),
    ({"is_executive": True, "independent": False, "mandates": 2, "weighted_mandates": 3}, {}, "US", "for"),
    # attendance
    ({"attendance_pct": 75}, {}, "US", "for"),
    ({"attendance_pct": 74}, {}, "US", "against"),
    ({"attendance_pct": 74, "attendance_explained": True}, {}, "US", "refer"),
    # women on the board: 30, 33 (GB), 25 (JP), at least one, no limit in the US
    (NOMINATION, {"women_on_board_pct": 0}, "US", "for"),
    (NOMINATION, {"women_on_board_pct": 29}, "DE", "against"),
    (NOMINATION, {"women_on_board_pct": 30}, "DE", "for"),
    (NOMINATION, {"women_on_board_pct": 32}, "GB", "against"),
    (NOMINATION, {"women_on_board_pct": 24}, "JP", "against"),
    (NOMINATION, {"women_on_board_pct": 25}, "JP", "for"),
    (NOMINATION, {"women_on_board_pct": 0}, "IN", "against"),
    (NOMINATION, {"women_on_board_pct": 10}, "IN", "for"),
    # last say on pay below 80% support, without a response
    (PAY_CHAIR, {"prior_say_on_pay_support_pct": 80, "dissent_addressed": False}, "US", "for"),
    (PAY_CHAIR, {"prior_say_on_pay_support_pct": 79, "dissent_addressed": False}, "US", "refer"),
    (PAY_CHAIR, {"prior_say_on_pay_support_pct": 79, "dissent_addressed": True}, "US", "for"),
    # the chair
    (CHAIR, {}, "US", "for"),
    ({**CHAIR, "independent": False}, {}, "US", "against"),
    (CHAIR, {"dual_class": True}, "US", "against"),
    (CHAIR, {"ungc_fail": True}, "US", "refer"),
    (CHAIR, {"chair_is_former_ceo": True}, "US", "refer"),
    ({**CHAIR, "is_executive": True, "independent": False, "mandates": 1},
     {"chair_ceo_combined": True, "lead_independent_director": False, "board_independence_pct": 50}, "US", "against"),
    ({**CHAIR, "is_executive": True, "independent": False, "mandates": 1}, {"chair_ceo_combined": True, "lead_independent_director": False}, "US", "for"),
    ({**CHAIR, "is_executive": True, "independent": False, "mandates": 1}, {"chair_is_former_ceo": True}, "US", "refer"),
    ({**CHAIR, "is_executive": True, "independent": False, "mandates": 1},
     {"chair_ceo_combined": True, "lead_independent_director": False, "board_independence_pct": 10}, "KY", "refer"),
    # a market on no list goes to an analyst, so does a missing fact
    ({}, {}, "KY", "refer"),
    ({"director_since_year": None}, {}, "US", "refer"),
    ({"director_since_year": 7}, {}, "US", "refer"),
    ({"director_since_year": 2028}, {}, "US", "refer"),
])  # fmt: skip
def test_director_elections(director, board, market, direction):
    result = elect(board, market, **director)
    assert result.evaluation.direction == direction, decision(result)


def test_a_proxy_statement_that_is_silent_on_control_or_executive_status_does_not_block():
    silent = {"controlled_company": None}
    assert elect(silent, is_executive=None).evaluation.direction == "for"
    assert elect(silent, **CHAIR).evaluation.direction == "for"
    assert elect({**silent, "board_independence_pct": 32}, independent=False).evaluation.direction == "against"
    assert (
        elect(is_executive=None, independent=False, mandates=3, weighted_mandates=4).evaluation.direction == "refer"
    )  # over the limit only for an executive


def test_climate_rules_need_a_high_emitting_sector():
    esg = {"scope1_2_disclosed": True, "framework_aligned": True, "scope3_disclosed": True, "interim_target": True}
    assert elect(esg, sector="Utilities", **CHAIR).evaluation.direction == "for"
    assert elect({**esg, "interim_target": False}, sector="Utilities", **CHAIR).evaluation.direction == "against"
    assert elect({**esg, "scope1_2_disclosed": False}, sector="Utilities", **CHAIR).evaluation.direction == "against"
    assert elect({**esg, "scope3_disclosed": False}, sector="Utilities", **CHAIR).evaluation.direction == "refer"


def test_escalated_engagement_and_contested_elections():
    facts, director = BOARD, {**DIRECTOR, **CHAIR}
    assert vote("Elect Director: Anna Berg", facts, director, "US", escalating=True).evaluation.direction == "against"
    assert vote("Elect Director: Anna Berg", facts, director, "US", contested=True).evaluation.direction == "refer"


@pytest.mark.parametrize(("change", "market", "direction"), [
    ({}, "DE", "for"),
    ({"performance_period_years": 2}, "DE", "against"),
    ({"bonus_exceeds_long_term": True}, "DE", "against"),
    ({"fixed_pay_share_pct": 51, "long_term_share_pct": 20}, "DE", "refer"),
    ({"fixed_pay_share_pct": None}, "DE", "for"),  # half of pay is long-term, so fixed pay cannot outweigh it
    ({"long_term_share_price_only": True}, "DE", "against"),
    ({"long_term_share_price_only": True}, "FR", "for"),
    ({"clawback_in_place": False}, "DE", "against"),
    ({"malus_in_place": False}, "DE", "against"),
    ({"ownership_guideline_in_place": False}, "DE", "against"),
    ({"incentive_caps_in_place": False}, "DE", "against"),
    ({"nonfinancial_metric_in_pay": False}, "DE", "against"),
    ({"nonfinancial_metric_in_pay": False}, "US", "for"),
    ({"severance_multiple": 3.1}, "DE", "refer"),
    ({"targets_disclosed": False}, "DE", "against"),
    ({"individual_pay_disclosed": False}, "DE", "against"),
    ({"individual_pay_disclosed": None}, "US", "for"),
    ({"pay_peer_group_disclosed": False}, "DE", "against"),
    ({"undisclosed_discretion": True}, "DE", "against"),
    ({"malus_in_place": None}, "DE", "refer"),
])  # fmt: skip
def test_pay(change, market, direction):
    result = vote("Advisory vote to approve executive compensation", {**PAY, **change}, market=market)
    assert (result.kind, result.evaluation.direction) == ("say_on_pay", direction), decision(result)


@pytest.mark.parametrize(("change", "market", "direction"), [
    ({}, "DE", "for"),
    ({"non_audit_to_audit_fee_ratio": 1.1}, "US", "refer"),
    ({"audit_fees_itemised": False}, "US", "against"),
    ({"auditor_tenure_years": 11}, "US", "for"),
    ({"auditor_tenure_years": 10, "auditor_retention_explained": False}, "US", "for"),
    ({"auditor_tenure_years": 11, "auditor_retention_explained": False}, "US", "against"),
    ({"auditor_tenure_years": 1, "auditor_change_unexplained": True}, "US", "against"),
    ({"auditor_change_unexplained": True}, "US", "against"),
    ({"auditor_change_unexplained": True}, "DE", "against"),
    ({"auditor_change_unexplained": None}, "US", "for"),
    ({"auditor_tenure_years": 1, "auditor_change_unexplained": None}, "US", "refer"),
    ({"lead_partner_disclosed": False}, "DE", "against"),
    ({"lead_partner_disclosed": False, "lead_partner_years": None}, "US", "for"),
    ({"lead_partner_years": 5}, "DE", "for"),
    ({"lead_partner_years": 6}, "DE", "against"),
])  # fmt: skip
def test_auditor(change, market, direction):
    result = vote("Ratify the appointment of Example LLP as auditors", {**AUDIT, **change}, market=market)
    assert (result.kind, result.evaluation.direction) == ("auditor_ratification", direction), decision(result)


@pytest.mark.parametrize(("text", "facts", "kind", "direction"), [
    ("Authorise issue of equity without pre-emptive rights", {"issuance_without_preemption_pct": 10}, "share_issuance", "for"),
    ("Authorise issue of equity without pre-emptive rights", {"issuance_without_preemption_pct": 10.1}, "share_issuance", "against"),
    ("Authorise issue of equity with pre-emptive rights", {"issuance_with_preemption_pct": 40, "issuance_authority_years": 3}, "share_issuance", "for"),
    ("Authorise issue of equity with pre-emptive rights", {"issuance_with_preemption_pct": 41, "issuance_authority_years": 1}, "share_issuance", "against"),
    ("Authorise issue of equity with pre-emptive rights", {"issuance_with_preemption_pct": 20, "issuance_authority_years": 4}, "share_issuance", "against"),
    ("Issue shares with or without preemptive rights", {"issuance_without_preemption_pct": 10, "issuance_with_preemption_pct": 80, "issuance_authority_years": 5},
     "share_issuance", "against"),
    ("Amend pre-emptive rights", {}, "share_issuance", "refer"),
    ("Authorise share repurchase programme", {"buyback_pct_of_shares": 10, "buyback_max_premium_pct": 10}, "share_buyback", "for"),
    ("Authorise share repurchase programme", {"buyback_pct_of_shares": 11, "buyback_max_premium_pct": 5}, "share_buyback", "against"),
    ("Authorise share repurchase programme", {"buyback_pct_of_shares": 5, "buyback_max_premium_pct": 11}, "share_buyback", "against"),
    ("Approve the shareholder rights plan", {}, "takeover_defence", "refer"),
    ("Redeem the poison pill", {}, "takeover_defence", "refer"),
    ("Approve the merger agreement", {}, "merger_acquisition", "refer"),
    ("Approve related party transaction", {"related_party_reviewed": False}, "related_party_transaction", "against"),
    ("Approve related party transaction", {"related_party_reviewed": True}, "related_party_transaction", "refer"),
    ("Approve fees of non-executive directors", {"nonexec_performance_pay": False, "nonexec_supplement_share_pct": 50, "individual_pay_disclosed": True},
     "non_executive_fees", "for"),
    ("Approve fees of non-executive directors", {"nonexec_supplement_share_pct": 51}, "non_executive_fees", "against"),
    ("Approve the financial statements", {"qualified_opinion": False, "material_weakness": False}, "financial_statements", "for"),
    ("Approve the financial statements", {"qualified_opinion": True, "material_weakness": False}, "financial_statements", "against"),
    ("Approve discharge of the management board", {"individual_pay_disclosed": False}, "discharge", "against"),
    ("Approve discharge of the management board", {"individual_pay_disclosed": True}, "discharge", "refer"),
    ("Approve the dividend", {}, "dividend_allocation", "refer"),
    ("Amend the articles of association", {}, "articles_amendment", "refer"),
    ("Approve the climate transition plan", {}, "say_on_climate", "refer"),
    ("Adjourn the meeting", {}, "other", "refer"),
])  # fmt: skip
def test_other_items(text, facts, kind, direction):
    result = vote(text, facts)
    assert (result.kind, result.evaluation.direction) == (kind, direction), decision(result)


@pytest.mark.parametrize(("text", "facts"), [
    ("Approve fees of non-executive directors", {"nonexec_performance_pay": False, "nonexec_supplement_share_pct": 20, "individual_pay_disclosed": False}),
    ("Advisory vote on executive compensation", {**PAY, "individual_pay_disclosed": False}),
])  # fmt: skip
def test_pay_in_a_market_on_no_list_goes_to_an_analyst(text, facts):
    assert vote(text, facts, market="MH").evaluation.direction == "refer"


def test_rules_switched_off_for_the_us_stay_visible_in_the_trace():
    trace = entries(elect(**NOMINATION))
    assert trace["board.gender_diversity.us"]["outcome"] == "skipped"


def test_every_live_rule_has_a_firing_test_case():
    parameters = {p["issue_id"]: p["parameters"] for p in POLICY["positions"]}
    fired = {t["rule_id"] for t in POLICY["tests"] if t["expect"] == "fired"}
    off = {r["rule_id"] for r in POLICY["rules"]} - fired
    assert off == {
        "board.gender_diversity.us",
        "pay.disclosure.individual_us",
        "pay.esg_metrics.us",
        "audit.auditor_tenure.partner_us",
    }
    assert parameters["board.gender_diversity"]["markets_with_higher_threshold"]["US"] is None
