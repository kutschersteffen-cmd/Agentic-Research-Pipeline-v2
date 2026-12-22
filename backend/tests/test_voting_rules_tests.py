"""voting-rules-engine slice 2: the tests inside a guideline version and the rules that still lack one, as pure functions."""

from __future__ import annotations

import copy

from arp.stewardship import voting_rules as vr
from arp.stewardship import voting_rules_tests as rt

STARTER = vr.starter()


def test_starter_is_fully_tested():  # AC-25
    results = rt.run_tests(STARTER)
    assert vr.check(STARTER).errors == [] and rt.untested(STARTER, results) == []
    assert results and all(t["ok"] for t in results) and rt.gate_message(STARTER) is None


def test_a_missing_test_is_named():  # AC-26
    content = {**STARTER, "tests": [t for t in STARTER["tests"] if not (t["rule_id"] == "board.attendance" and t["expect"] == "missing")]}
    assert rt.untested(content, rt.run_tests(content)) == [{"rule_id": "board.attendance", "needs": ["missing"]}]
    assert rt.gate_message(content) == "Rules are not tested: 1 tests missing, 0 failing"


def test_a_rule_skipped_for_a_null_parameter_needs_no_test():  # AC-26a
    content = copy.deepcopy(STARTER)
    next(p for p in content["positions"] if p["issue_id"] == "board.attendance")["parameters"]["min_attendance_pct"] = None
    content["tests"] = [t for t in content["tests"] if t["rule_id"] != "board.attendance"]
    assert rt.untested(content, rt.run_tests(content)) == [] and rt.gate_message(content) is None


def test_a_failing_test_counts():  # AC-27 (unit part)
    content = copy.deepcopy(STARTER)
    next(t for t in content["tests"] if t["rule_id"] == "board.attendance" and t["expect"] == "passed")["facts"] = {"attendance_pct": 10}
    assert rt.gate_message(content) == "Rules are not tested: 0 tests missing, 1 failing"


def test_rules_that_never_miss_need_no_missing_test():
    always = [r["rule_id"] for r in STARTER["rules"] if not r.get("fires_if") or not vr_can_miss(r)]
    assert "board.contested" in always and "capital.mergers_acquisitions" in always and "board.attendance" not in always


def vr_can_miss(rule):
    from arp.stewardship.voting_rules_check import can_be_missing

    return can_be_missing(rule)


def test_check_names_a_bad_test():
    content = {**STARTER, "tests": [{"rule_id": "nope", "name": "x", "facts": {"ceo_tweets": 1}, "roles": ["janitor"], "expect": "maybe"}]}
    errors = vr.check(content).errors
    assert any("unknown rule" in e for e in errors) and any("expect must be one of" in e for e in errors)
    assert any("ceo_tweets" in e for e in errors) and any("janitor" in e for e in errors)


def small(**rule):
    """A version with one attendance rule (plus what the caller changes) and a tested pair of cases."""
    base = {"rule_id": "r", "issue_id": "board.attendance", "level": "house", "kinds": ["director_election"], "result": "against", "on_missing": "refer",
            "fires_if": {"fact": "attendance_pct", "op": "<", "value": 75}}  # fmt: skip
    position = {"issue_id": "board.attendance", "action": "against", "vote_target": "director_election", "parameters": {"min_attendance_pct": 75}}
    return {"positions": [position], "rules": [{**base, **rule}], "tests": []}


def outcome(content, **case):
    content["tests"] = [{"rule_id": "r", "name": "t", "facts": {"attendance_pct": 70}, "expect": "fired", **case}]
    return rt.run_tests(content)[0]["got"]


def test_a_test_carries_market_sector_and_roles_to_the_rule():
    content = small(markets=["EU"], sectors=["Financials"], roles=["audit_committee_member"])
    assert outcome(content) == "missing"
    assert outcome(content, market="DE", sector="Financials", roles=["audit_committee_member"]) == "fired"
    assert outcome(content, market="US", sector="Financials", roles=["audit_committee_member"]) == "no_entry"
    assert outcome(content, market="DE", sector="Utilities", roles=["audit_committee_member"]) == "no_entry"
    assert outcome(content, market="DE", sector="Financials", roles=["board_chair"]) == "no_entry"


def test_a_test_runs_on_a_day_inside_the_dates_of_its_rule():
    assert outcome(small(valid_from="2026-01-01")) == "fired"
    assert outcome(small(valid_to="2020-01-01")) == "fired"
    assert outcome(small(valid_from="2026-01-01", valid_to="2026-12-31")) == "fired"


def test_failing_tests_of_a_rule_skipped_for_a_null_parameter_do_not_count():
    content = small(fires_if={"fact": "attendance_pct", "op": "<", "value": {"param": "min_attendance_pct"}})
    content["positions"][0]["parameters"]["min_attendance_pct"] = None
    content["tests"] = [{"rule_id": "r", "name": "t", "facts": {"attendance_pct": 70}, "expect": "passed"}]
    assert rt.counted(content) == [] and rt.gate_message(content) is None


def test_a_rule_can_be_missing_by_scope_or_by_a_fact_that_may_be_absent():
    from arp.stewardship.voting_rules_check import can_be_missing

    assert can_be_missing({"markets": ["EU"], "fires_if": {"fact": "item_text", "op": "==", "value": "x"}})
    assert can_be_missing({"sectors": ["Financials"]}) and can_be_missing({"roles": ["board_chair"]})
    assert not can_be_missing({"fires_if": {"fact": "is_executive", "op": "is_not_true"}})
    assert can_be_missing({"fires_if": {"fact": "attendance_pct", "op": "<", "value": 1}})


def test_a_fact_of_the_wrong_type_is_an_error():
    content = small()
    content["tests"] = [{"rule_id": "r", "name": "t", "facts": {"attendance_pct": "70"}, "expect": "fired"}]
    assert vr.check(content).errors == ["Test r / t: the value of 'attendance_pct' must be a number"]
