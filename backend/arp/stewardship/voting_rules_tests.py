"""Test cases of a guideline version with rules (spec voting-rules-engine, slice 2): running them and finding the
rules that still need one. A test names a rule, gives facts (they count as grounded), market, sector and roles, and says
which outcome the rule must have. Pure functions; `PolicyStore.activate` uses `gate_message`."""

from __future__ import annotations

from datetime import date

from arp.stewardship import voting
from arp.stewardship.voting_rules import TEST_DIRECTOR, Item, MeetingContext, rule_outcome
from arp.stewardship.voting_rules_check import can_be_missing, has_null_parameter

NEEDED = ("fired", "passed", "missing")  # the outcomes every rule needs a test for


def _fact(index: int, key: str, value: object) -> dict:
    entry = voting.CATALOGUE[key]
    column = {"bool": "value_bool", "text": "value_text"}.get(entry["type"], "value_num")
    return {
        "fact_id": f"test_{index}", "fact_key": key, "grounded": True, "value_num": None, "value_bool": None, "value_text": None,
        "director_name": TEST_DIRECTOR if entry["level"] == "director" else None,
        "fiscal_period": "FY2025" if entry["period_field"] else None, column: value,
    }  # fmt: skip


def _day(rule: dict) -> date | None:
    bound = rule.get("valid_from") or rule.get("valid_to")
    return date.fromisoformat(bound) if bound else None


def _got(content: dict, rule: dict, case: dict) -> str:
    given = dict(case.get("facts") or {})
    if case.get("roles") is not None:
        given["roles"] = ",".join(case["roles"])
    facts = [_fact(i, key, value) for i, (key, value) in enumerate(given.items())]
    context = MeetingContext(
        market=case.get("market"), sector=case.get("sector"), meeting_date=_day(rule),
        escalating=bool(given.get("engagement_escalating")), contested=bool(given.get("contested_election")),
    )  # fmt: skip
    return rule_outcome(content, rule, Item(str(given.get("item_text") or "")), facts, context)


def run_tests(content: dict) -> list[dict]:
    """Every test of the version with what its rule gave."""
    rules = {r["rule_id"]: r for r in content["rules"]}
    out = []
    for case in content.get("tests") or []:
        got = _got(content, rules[case["rule_id"]], case)
        out.append({"rule_id": case["rule_id"], "name": case.get("name", ""), "expect": case["expect"], "got": got, "ok": got == case["expect"]})
    return out


def untested(content: dict, results: list[dict]) -> list[dict]:
    """The rules that lack a test for an outcome they need. A rule skipped for a null parameter needs none."""
    positions = {p["issue_id"]: p for p in content["positions"]}
    have = {(t["rule_id"], t["expect"]) for t in results}
    out = []
    for rule in content["rules"]:
        if has_null_parameter(rule, positions):
            continue
        needs = [o for o in NEEDED if (o != "passed" or rule.get("fires_if")) and (o != "missing" or (rule.get("fires_if") and can_be_missing(rule)))]
        if missing := [o for o in needs if (rule["rule_id"], o) not in have]:
            out.append({"rule_id": rule["rule_id"], "needs": missing})
    return out


def counted(content: dict) -> list[dict]:
    """The test results that count: those of rules that are not skipped for a null parameter."""
    positions = {p["issue_id"]: p for p in content["positions"]}
    skipped = {r["rule_id"] for r in content["rules"] if has_null_parameter(r, positions)}
    return [t for t in run_tests(content) if t["rule_id"] not in skipped]


def gate_message(content: dict) -> str | None:
    """The refusal to activate a version whose rules are not tested, else None."""
    results = counted(content)
    n = sum(len(u["needs"]) for u in untested(content, results))
    m = sum(not t["ok"] for t in results)
    return f"Rules are not tested: {n} tests missing, {m} failing" if n or m else None
