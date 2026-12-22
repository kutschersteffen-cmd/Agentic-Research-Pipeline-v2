"""voting-rules-engine slice 1: the rules engine (arp/stewardship/voting_rules.py), kinds and rule validation as pure
functions, no database."""

from __future__ import annotations

import copy
from datetime import date

import pytest

from arp.stewardship import voting_rules as vr
from arp.stewardship.config_store import validate_voting_guidelines

STARTER = vr.starter()
DAY = date(2025, 5, 14)
US = vr.MeetingContext(market="US", sector="Financials", meeting_date=DAY)


def fact(key, value, director=None, grounded=True, period=None):
    field = "value_bool" if isinstance(value, bool) else "value_text" if isinstance(value, str) else "value_num"
    return {
        "fact_id": f"f_{key}_{director}", "director_name": director, "fact_key": key, "grounded": grounded, "fiscal_period": period,
        "value_num": None, "value_bool": None, "value_text": None, field: value,
    }  # fmt: skip


def facts_of(company=None, **director_facts):
    """Company facts as a dict, director facts (for Anna Berg) as keywords."""
    return [fact(k, v) for k, v in (company or {}).items()] + [fact(k, v, "Anna Berg") for k, v in director_facts.items()]


def without(content, *rule_ids):
    return {**content, "rules": [r for r in content["rules"] if r["rule_id"] not in rule_ids]}


def run(text, facts=(), *, content=STARTER, proponent=None, categories=(), context=US):
    return vr.evaluate_item(content, vr.Item(text, categories, proponent), list(facts), context)


def decision(result) -> str:
    return result.evaluation.trace[-1]["reason"]


def entries(result) -> dict:
    return {t.get("rule_id") or t["issue_id"]: t for t in result.evaluation.trace}


def small(rules, positions=None):
    """A version with a few rules on one position `p.x` that has the parameter `limit` 10."""
    positions = positions or [{"issue_id": "p.x", "action": "for", "vote_target": "other", "parameters": {"limit": 10}, "rationale": "r"}]
    return {"positions": positions, "rules": [{"issue_id": "p.x", "level": "house", "kinds": ["other"], "result": "against", **r} for r in rules]}


# Everything a board chair of a Financials company needs for the starter rules to pass.
CHAIR = {"roles": "board_chair", "independent": True, "is_executive": False, "mandates": 2, "attendance_pct": 95}
CHAIR_COMPANY = {
    "chair_is_former_ceo": False, "chair_ceo_combined": False, "controversy_severity": 1, "human_rights_severity": 1, "ungc_fail": False,
    "scope1_2_disclosed": True, "scope3_disclosed": True, "framework_aligned": True,
}  # fmt: skip


def chair_facts():
    return facts_of(CHAIR_COMPANY, **CHAIR)


# --- The starter rules -------------------------------------------------------------------------------------------


def test_starter_is_valid_and_covers_every_position():  # AC-3
    checked = vr.check(STARTER)
    assert checked.errors == [] and not [w for w in checked.warnings if w.startswith("uncovered:")]
    assert len(STARTER["positions"]) == 46 and checked["warnings"] == checked.warnings


def test_board_chair_with_unknown_controversy_goes_to_an_analyst():  # AC-4
    facts = facts_of(**{k: v for k, v in CHAIR.items() if k not in ("roles",)}, roles="board_chair")
    result = run("Elect Director Anna Berg", facts, categories=["DIRECTOR ELECTIONS"])
    assert result.evaluation.direction == "refer"
    assert decision(result).startswith("missing: ") and "controversy_severity" in decision(result)


def test_a_position_without_rule_is_not_checked():  # AC-5, AC-6
    content = without(STARTER, "gov.controversy_accountability")
    result = run("Elect Director Anna Berg", chair_facts(), content=content, categories=["DIRECTOR ELECTIONS"])
    assert (result.evaluation.direction, decision(result)) == ("refer", "not checked: gov.controversy_accountability")
    relaxed = copy.deepcopy(content)
    next(p for p in relaxed["positions"] if p["issue_id"] == "gov.controversy_accountability")["required"] = False
    result = run("Elect Director Anna Berg", chair_facts(), content=relaxed, categories=["DIRECTOR ELECTIONS"])
    assert result.evaluation.direction == "for"
    assert entries(result)["gov.controversy_accountability"]["outcome"] == "not_checked"


def plain_director(**more):
    return facts_of(roles="", mandates=2, attendance_pct=95, is_executive=False, **more)


def test_director_without_roles_follows_the_default():  # AC-7
    result = run("Elect Director Anna Berg", plain_director(), categories=["DIRECTOR ELECTIONS"])
    assert (result.evaluation.direction, decision(result)) == ("for", "default: default.director_election")


def test_overboarding_fires_with_value_and_limit():  # AC-8
    facts = facts_of(roles="", mandates=6, attendance_pct=95, is_executive=False)
    result = run("Elect Director Anna Berg", facts, categories=["DIRECTOR ELECTIONS"])
    entry = entries(result)["board.overboarding.non_executive"]
    assert (result.evaluation.direction, decision(result)) == ("against", "house rule: board.overboarding.non_executive")
    assert (entry["value"], entry["limit"], entry["level"], entry["result"]) == ("6", "5", "house", "against")
    assert entry["reason"] == "mandates 6 is above the limit 5" and entry["rationale"]


def nomination_chair(women):
    base = {"roles": "nomination_committee_chair", "mandates": 2, "attendance_pct": 95, "is_executive": False}
    company = {"women_on_board_pct": women, "controlled_company": False, "board_independence_pct": 70, "average_tenure_years": 5,
               "staggered_board": False, "majority_voting": True}  # fmt: skip
    return facts_of(company, **base)


def test_eu_threshold_applies_to_eu_markets_only():  # AC-9, AC-10, AC-11
    facts = nomination_chair(35)
    eu = run("Elect Director Anna Berg", facts, categories=["DIRECTOR ELECTIONS"], context=vr.MeetingContext(market="DE", sector="Financials", meeting_date=DAY))
    assert entries(eu)["board.gender_diversity.eu"]["outcome"] == "fired" and eu.evaluation.direction == "against"
    us = run("Elect Director Anna Berg", facts, categories=["DIRECTOR ELECTIONS"])
    assert "board.gender_diversity.eu" not in entries(us) and us.evaluation.direction == "for"
    unknown = run("Elect Director Anna Berg", facts, categories=["DIRECTOR ELECTIONS"], context=vr.MeetingContext(sector="Financials", meeting_date=DAY))
    assert entries(unknown)["board.gender_diversity.eu"]["outcome"] == "missing"
    assert (unknown.evaluation.direction, decision(unknown)) == ("refer", "missing: market")


def test_two_house_rules_with_different_results_conflict():  # AC-12
    content = small([{"rule_id": "a", "result": "for"}, {"rule_id": "b", "result": "against"}])
    result = run("Transact other business", content=content)
    assert result.evaluation.direction == "refer" and decision(result) == "conflict: a (for), b (against)"


def exception_content(fact_key="lead_independent_director"):
    exception = {"rule_id": "exc.leave", "issue_id": "board.attendance", "level": "exception", "kinds": ["director_election"],
                 "fires_if": {"fact": fact_key, "op": "==", "value": True}, "overrides": ["board.attendance"], "rationale": "Leave of absence."}  # fmt: skip
    return {**STARTER, "rules": [*STARTER["rules"], exception]}


def test_an_exception_lifts_a_rule_and_a_missing_one_blocks():  # AC-13, AC-14
    low = {"roles": "", "mandates": 2, "attendance_pct": 60, "is_executive": False}
    with_fact = facts_of({"lead_independent_director": True}, **low)
    result = run("Elect Director Anna Berg", with_fact, content=exception_content(), categories=["DIRECTOR ELECTIONS"])
    assert entries(result)["board.attendance"]["outcome"] == "excepted" and result.evaluation.direction == "for"
    result = run("Elect Director Anna Berg", facts_of(**low), content=exception_content(), categories=["DIRECTOR ELECTIONS"])
    assert result.evaluation.direction == "refer"


def test_a_fired_constraint_beats_a_house_rule():  # AC-15
    content = small([{"rule_id": "ban", "level": "constraint", "result": "abstain"}, {"rule_id": "house", "result": "against"}])
    assert run("Transact other business", content=content).evaluation.direction == "abstain"


def test_a_rule_applies_from_its_first_day():  # AC-16
    content = small([{"rule_id": "later", "valid_from": "2027-01-01"}])
    before = run("Other", content=content, context=vr.MeetingContext(market="US", meeting_date=date(2026, 12, 31)))
    on_day = run("Other", content=content, context=vr.MeetingContext(market="US", meeting_date=date(2027, 1, 1)))
    assert "later" not in entries(before) and entries(on_day)["later"]["outcome"] == "fired"


def test_any_and_all_with_a_missing_leaf():  # AC-17
    true_leaf = {"fact": "chair_ceo_combined", "op": "==", "value": True}
    false_leaf = {"fact": "dual_class", "op": "==", "value": True}
    missing_leaf = {"fact": "staggered_board", "op": "==", "value": True}
    content = small([{"rule_id": "any", "fires_if": {"any": [true_leaf, missing_leaf]}},
                     {"rule_id": "all", "fires_if": {"all": [false_leaf, missing_leaf]}}])  # fmt: skip
    result = run("Other", [fact("chair_ceo_combined", True), fact("dual_class", False)], content=content)
    assert (entries(result)["any"]["outcome"], entries(result)["all"]["outcome"]) == ("fired", "passed")


def test_null_parameter_skips_the_rule():
    content = small([{"rule_id": "lim", "fires_if": {"fact": "payout_ratio_pct", "op": ">", "value": {"param": "limit"}}}])
    content["positions"][0]["parameters"]["limit"] = None
    assert entries(run("Other", [fact("payout_ratio_pct", 90)], content=content))["lim"]["outcome"] == "skipped"


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("Approve Pre-emptive Rights Issue", "share_issuance"), ("Approve 2027 Omnibus Stock Plan", "equity_plan"),
        ("Authorize Share Repurchase Program", "share_buyback"), ("Approve Related Party Transaction with X", "related_party_transaction"),
        ("Adopt Rights Plan", "takeover_defence"), ("Approve Merger Agreement", "merger_acquisition"),
        ("Approve Remuneration of Directors", "non_executive_fees"), ("Approve fees of the Supervisory Board members compensation", "non_executive_fees"),
        ("Approve Remuneration Report", "remuneration_policy"), ("Approve Climate Transition Plan", "say_on_climate"),
        ("Accept Financial Statements", "financial_statements"), ("Approve Discharge of Board", "discharge"),
        ("Approve Allocation of Income and Dividends", "dividend_allocation"), ("Approve Dual Class Recapitalization", "capital_structure"),
        ("Amend Bylaws", "articles_amendment"), ("Transact Other Business", "other"),
    ],
)  # fmt: skip
def test_classify_refines_other_items(text, kind):  # AC-18
    assert vr.classify(text, [], "issuer")[0] == kind


def test_classify_keeps_known_kinds():  # AC-19
    assert vr.classify("Elect Director Jane Doe", [], None)[0] == "director_election"
    assert vr.classify("Authorize Issue of Shares without Pre-emptive Rights", [], "issuer")[0] == "share_issuance"
    assert vr.classify("Approve Reverse Stock Split", [], "issuer")[0] == "other"


def test_contested_election_is_always_referred():  # AC-22
    context = vr.MeetingContext(market="US", sector="Financials", meeting_date=DAY, contested=True)
    result = run("Elect Director Anna Berg", plain_director(), categories=["DIRECTOR ELECTIONS"], context=context)
    assert (result.evaluation.direction, decision(result)) == ("refer", "constraint: board.contested")


def test_cases_for_an_analyst():  # AC-23, AC-23a, AC-23b, AC-23c
    merger = run("Approve Merger Agreement with X Corp")
    assert (merger.evaluation.direction, decision(merger)) == ("refer", "house rule: capital.mergers_acquisitions")
    other = run("Transact Other Business")
    assert (other.evaluation.direction, decision(other)) == ("refer", "no default rule for other")
    issue = run("Authorise Issue of Equity without Pre-emptive Rights")
    assert (issue.kind, decision(issue)) == ("share_issuance", "missing: issuance_without_preemption_pct")
    freq = run("Advisory Vote on the Frequency of Future Advisory Votes on Executive Compensation", proponent="issuer")
    assert (freq.evaluation.direction, decision(freq)) == ("refer", "no default rule for say_on_pay_frequency")


def test_fee_ratio_comes_from_the_fees_before_a_stored_ratio():  # AC-23d
    facts = [fact("audit_fees", 10, period="FY2026"), fact("non_audit_fees", 12, period="FY2026"), fact("non_audit_to_audit_fee_ratio", 0.4)]
    entry = entries(run("Ratify KPMG LLP as Auditors", facts, proponent="issuer"))["audit.non_audit_fees"]
    assert (entry["outcome"], entry["value"]) == ("fired", "1.2")
    only_ratio = entries(run("Ratify KPMG LLP as Auditors", [fact("non_audit_to_audit_fee_ratio", 0.4)], proponent="issuer"))
    assert only_ratio["audit.non_audit_fees"]["outcome"] == "passed"


def test_fee_ratio_is_compared_unrounded():  # AC-23d
    facts = [fact("audit_fees", 1000, period="FY2026"), fact("non_audit_fees", 1004, period="FY2026")]
    content = copy.deepcopy(STARTER)
    next(p for p in content["positions"] if p["issue_id"] == "audit.non_audit_fees")["parameters"]["max_non_audit_to_audit_ratio"] = 1.0
    entry = entries(run("Ratify KPMG LLP as Auditors", facts, proponent="issuer", content=content))["audit.non_audit_fees"]
    assert entry["outcome"] == "fired"


def test_a_shareholder_proposal_position_without_rule_is_not_checked():  # AC-23e
    result = run("Report on Lobbying", content=without(STARTER, "gov.tax_transparency"), proponent="shareholder")
    assert (result.evaluation.direction, decision(result)) == ("refer", "not checked: gov.tax_transparency")
    complete = run("Report on Lobbying", proponent="shareholder")
    assert (complete.evaluation.direction, decision(complete)) == ("for", "house rule: gov.lobbying_political")


def test_version_without_rules_runs_the_old_engine():  # AC-1
    positions = STARTER["positions"]
    result = vr.evaluate_item({"positions": positions}, vr.Item("Elect Director Anna Berg", ["DIRECTOR ELECTIONS"], "issuer"), [], US)
    assert all("rule_id" not in t for t in result.evaluation.trace) and result.kind == "director_election"


def test_sector_and_prior_dissent_are_derived():
    content = small([
        {"rule_id": "hot", "fires_if": {"fact": "high_emitter", "op": "==", "value": True}},
        {"rule_id": "dissent", "fires_if": {"fact": "prior_say_on_pay_dissent_pct", "op": ">", "value": 20}},
    ])  # fmt: skip
    utilities = vr.MeetingContext(market="US", sector="utilities", meeting_date=DAY)
    got = entries(run("Other", [fact("prior_say_on_pay_support_pct", 70)], content=content, context=utilities))
    assert (got["hot"]["outcome"], got["dissent"]["outcome"], got["dissent"]["value"]) == ("fired", "fired", "30")
    none = entries(run("Other", content=content, context=vr.MeetingContext(market="US")))
    assert none["hot"]["outcome"] == none["dissent"]["outcome"] == "missing"


# --- Validation ----------------------------------------------------------------------------------------------------


def broken(**change):
    return small([{"rule_id": "r1", "fires_if": {"fact": "payout_ratio_pct", "op": ">", "value": 1}, **change}])


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"fires_if": {"fact": "ceo_tweets", "op": ">", "value": 1}}, "unknown fact key 'ceo_tweets'"),
        ({"fires_if": {"fact": "payout_ratio_pct", "op": "contains_any", "value": ["x"]}}, "does not fit the number fact"),
        ({"fires_if": {"fact": "payout_ratio_pct", "op": ">", "value": {"param": "nope"}}}, "unknown parameter 'nope'"),
        ({"level": "exception"}, "an exception has no result"),
        ({"result": None}, "unknown result 'None'"),
        ({"kinds": ["spaceship"]}, "unknown kind 'spaceship'"),
        ({"roles": ["janitor"], "kinds": ["director_election"]}, "unknown role 'janitor'"),
        ({"valid_from": "2027-02-01", "valid_to": "2027-01-01"}, "valid_from is after valid_to"),
        ({"overrides": ["r1"]}, "overrides only fit an exception"),
        ({"on_missing": "shrug"}, "unknown on_missing 'shrug'"),
        ({"issue_id": "nowhere"}, "unknown issue_id 'nowhere'"),
    ],
)  # fmt: skip
def test_check_names_what_is_wrong(change, message):
    errors = vr.check(broken(**change)).errors
    assert any(message in e for e in errors), errors


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"fires_if": {"fact": "payout_ratio_pct", "op": ">", "value": {"param": "limit"}}, "parameter": "text"}, "must be a number"),
        ({"fires_if": {"fact": "payout_ratio_pct", "op": ">", "value": {"param": "limit"}}, "parameter": True}, "must be a number"),
        ({"fires_if": {"fact": "item_text", "op": "contains_any", "value": {"param": "limit"}}, "parameter": 5}, "needs a list of texts"),
        ({"fire_if": {"fact": "payout_ratio_pct", "op": ">", "value": 1}}, "unknown key 'fire_if'"),
        ({"fires_if": {"fact": "payout_ratio_pct", "op": ">", "value": 1, "unit": "x"}}, "unknown key 'unit'"),
        ({"fires_if": {"all": [{"fact": "payout_ratio_pct", "op": ">", "value": 1}], "any": []}}, "exactly one of"),
        ({"roles": 5}, "roles must be a list of texts"),
        ({"overrides": 5}, "overrides must be a list of texts"),
        ({"kinds": [["a"]]}, "kinds must be a list of texts"),
        ({"issue_id": ["x"]}, "issue_id must be a text"),
        ({"sectors": "Energy"}, "sectors must be a list of texts"),
    ],
)  # fmt: skip
def test_check_refuses_wrong_types_and_unknown_keys(change, message):
    change = dict(change)
    if "parameter" in change:
        content = broken(**change)
        content["positions"][0]["parameters"]["limit"] = change["parameter"]
        content["rules"][0].pop("parameter")
    else:
        content = broken(**change)
    errors = vr.check(content).errors
    assert any(message in e for e in errors), errors


def test_a_null_parameter_still_switches_a_check_off():
    content = small([{"rule_id": "r1", "fires_if": {"fact": "payout_ratio_pct", "op": ">", "value": {"param": "limit"}}}])
    content["positions"][0]["parameters"]["limit"] = None
    assert vr.check(content).errors == []


def test_check_refuses_deep_nesting_and_double_ids():
    deep = {"fact": "payout_ratio_pct", "op": ">", "value": 1}
    for _ in range(4):
        deep = {"all": [deep]}
    assert any("nest at most 3" in e for e in vr.check(broken(fires_if=deep)).errors)
    twice = small([{"rule_id": "r1"}, {"rule_id": "r1"}])
    assert any("used twice" in e for e in vr.check(twice).errors)


def test_check_warns_and_keeps_saving_possible():
    warnings = vr.check(small([{"rule_id": "r1"}], [{"issue_id": "p.x", "action": "for", "vote_target": "other", "parameters": {}, "rationale": "r"},
                                                    {"issue_id": "p.y", "action": "for", "vote_target": "other", "parameters": {}, "rationale": "r"}])).warnings  # fmt: skip
    assert "uncovered: p.y" in warnings and "no default rule for other" in warnings


def test_saving_validates_the_rules_too():  # AC-21 (unit part)
    bad = copy.deepcopy(STARTER)
    bad["rules"][0]["fires_if"] = {"fact": "ceo_tweets", "op": ">", "value": 1}
    with pytest.raises(ValueError, match="ceo_tweets"):
        validate_voting_guidelines(bad)
    validate_voting_guidelines(STARTER)


# --- Direction rules and rule scope (review of slice 1) ----------------------------------------------------------

BIG = {"fact": "payout_ratio_pct", "op": ">", "value": 100}


def test_a_missing_constraint_refers():  # AC-12
    content = small([{"rule_id": "c1", "level": "constraint", "fires_if": BIG}, {"rule_id": "r2", "fires_if": None, "result": "for"}])
    result = run("Other", content=content)
    assert (result.evaluation.direction, decision(result)) == ("refer", "missing: payout_ratio_pct")
    assert run("Other", [fact("payout_ratio_pct", 5)], content=content).evaluation.direction == "for"


def test_a_missing_exception_matters_only_when_its_target_fired():  # AC-13
    content = small([{"rule_id": "r1", "fires_if": BIG}, {"rule_id": "e1", "level": "exception", "result": None, "overrides": ["r1"], "fires_if": {"fact": "tsr_gap_pct", "op": "<", "value": 0}},
                     {"rule_id": "r2", "fires_if": None, "result": "for"}])  # fmt: skip
    assert run("Other", [fact("payout_ratio_pct", 5)], content=content).evaluation.direction == "for"
    fired = run("Other", [fact("payout_ratio_pct", 500)], content=content)
    assert (fired.evaluation.direction, decision(fired)) == ("refer", "missing: tsr_gap_pct")


def test_a_rule_outside_its_dates_or_sector_does_not_apply():
    content = small([{"rule_id": "old", "valid_to": "2025-01-01", "fires_if": None}, {"rule_id": "later", "valid_from": "2025-06-01", "fires_if": None},
                     {"rule_id": "current", "valid_from": "2025-05-14", "valid_to": "2025-05-14", "fires_if": None},
                     {"rule_id": "energy", "sectors": ["energy"], "fires_if": None}])  # fmt: skip
    got = entries(run("Other", content=content))
    assert {k: v["outcome"] for k, v in got.items() if k in ("old", "later", "current", "energy")} == {"current": "fired"}  # the others have no entry
    energy = vr.MeetingContext(market="US", sector="Energy", meeting_date=DAY)
    assert entries(run("Other", content=content, context=energy))["energy"]["outcome"] == "fired"


def test_is_not_true_holds_for_a_fact_that_is_not_stated():
    content = small([{"rule_id": "r1", "fires_if": {"fact": "controlled_company", "op": "is_not_true"}}])
    assert entries(run("Other", content=content))["r1"]["outcome"] == "fired"
    assert entries(run("Other", [fact("controlled_company", True)], content=content))["r1"]["outcome"] == "passed"


def test_fees_of_different_periods_are_not_compared():
    facts = [fact("audit_fees", 10, period="FY2025"), fact("non_audit_fees", 12, period="FY2026")]
    assert entries(run("Ratify KPMG LLP as Auditors", facts, proponent="issuer"))["audit.non_audit_fees"]["outcome"] == "missing"
