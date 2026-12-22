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
