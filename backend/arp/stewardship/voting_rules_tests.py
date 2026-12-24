"""Test cases of a guideline version with rules (spec voting-rules-engine, slice 2): running them and finding the
rules that still need one. A test names a rule, gives facts (they count as grounded), market, sector and roles, and says
which outcome the rule must have. Pure functions; `PolicyStore.activate` uses `gate_message`."""

from __future__ import annotations

from datetime import date

from arp.stewardship.voting_rules import TEST_DIRECTOR, Item, MeetingContext, rule_outcome
from arp.stewardship.voting_rules_check import (
    ALWAYS_VALUED,
    can_be_missing,
    criteria_of,
    has_null_parameter,
    is_number,
    is_off,
    leaves,
    param_value,
)

NEEDED = ("fired", "passed", "missing")  # the outcomes every rule needs a test for


def _fact(index: int, key: str, value: object, entries: dict[str, dict]) -> dict:
    entry = entries[key]
    column = {"bool": "value_bool", "text": "value_text"}.get(entry["type"], "value_num")
    return {
        "fact_id": f"test_{index}", "fact_key": key, "grounded": True, "value_num": None, "value_bool": None, "value_text": None,
        "director_name": TEST_DIRECTOR if entry["level"] == "director" else None,
        "fiscal_period": "FY2025" if entry.get("period_field") else None, column: value,
    }  # fmt: skip


def _day(rule: dict) -> date | None:
    bound = rule.get("valid_from") or rule.get("valid_to")
    return date.fromisoformat(bound) if bound else None


def _got(content: dict, rule: dict, case: dict) -> str:
    given = dict(case.get("facts") or {})
    if case.get("roles") is not None:
        given["roles"] = ",".join(case["roles"])
    entries = criteria_of(content)
    facts = [_fact(i, key, value, entries) for i, (key, value) in enumerate(given.items())]
    committee = {"name": "Test Committee", "topics": [(rule.get("responsible") or {}).get("topic")], "chair": TEST_DIRECTOR, "members": [TEST_DIRECTOR]}
    context = MeetingContext(
        market=case.get("market"), sector=case.get("sector"), meeting_date=_day(rule),
        escalating=bool(given.get("engagement_escalating")), contested=bool(given.get("contested_election")),
        nominees=(TEST_DIRECTOR,) if case.get("responsible") else (), committees=(committee,) if case.get("responsible") else (),
    )  # fmt: skip
    return rule_outcome(content, rule, Item(str(given.get("item_text") or "")), facts, context)


def outcome_of(content: dict, case: dict) -> str:
    """The outcome the rule of one test gives."""
    return _got(content, next(r for r in content["rules"] if r["rule_id"] == case["rule_id"]), case)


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
        if has_null_parameter(rule, positions) or is_off(rule):
            continue
        needs = [o for o in NEEDED if (o != "passed" or rule.get("fires_if")) and (o != "missing" or (rule.get("fires_if") and can_be_missing(rule)))]
        if missing := [o for o in needs if (rule["rule_id"], o) not in have]:
            out.append({"rule_id": rule["rule_id"], "needs": missing})
    return out


def counted(content: dict) -> list[dict]:
    """The test results that count: those of rules that are not skipped for a null parameter or switched off."""
    positions = {p["issue_id"]: p for p in content["positions"]}
    skipped = {r["rule_id"] for r in content["rules"] if has_null_parameter(r, positions) or is_off(r)}
    return [t for t in run_tests(content) if t["rule_id"] not in skipped]


def gate_message(content: dict) -> str | None:
    """The refusal to activate a version whose rules are not tested, else None."""
    results = counted(content)
    n = sum(len(u["needs"]) for u in untested(content, results))
    m = sum(not t["ok"] for t in results)
    return f"Rules are not tested: {n} tests missing, {m} failing" if n or m else None


# --- Tests made from a rule (spec proxy-desk-rules-builder) ----------------------------------------------------


def _step(limit: float) -> float:
    """One step past a limit: 0.01 for a limit with decimals, else 1."""
    return 0.01 if isinstance(limit, float) and limit != int(limit) else 1


def _set(leaf: dict, truth: bool, parameters: dict, entries: dict[str, dict], facts: dict) -> bool:
    """Put into `facts` a value that makes this condition `truth` (numbers on the limit or one step past it, yes/no values to
    what the condition asks for or its opposite); False when no such value can be made (a text, a null limit)."""
    key, op, spec = leaf["fact"], leaf["op"], leaf.get("value")
    if entries[key]["type"] == "text":
        return False
    if op == "is_not_true":
        facts[key] = not truth
        return True
    if isinstance(spec, dict) and "fact" in spec:
        limit = facts.setdefault(spec["fact"], 10)
    else:
        limit = param_value(parameters, spec["param"])[1] if isinstance(spec, dict) else spec
    if entries[key]["type"] == "bool":
        if not isinstance(limit, bool):
            return False
        facts[key] = limit if (op == "==") == truth else not limit
        return True
    if not is_number(limit):
        return False
    step = _step(limit)
    past = {("<", True): -step, ("<=", False): step, (">", True): step, (">=", False): -step, ("==", False): step, ("!=", True): step}
    value = round(limit + past.get((op, truth), 0), 6)
    facts[key] = int(value) if value == int(value) else value
    return True


def _make(node: dict | None, truth: bool, parameters: dict, entries: dict[str, dict], facts: dict) -> bool:
    """Facts that make a condition tree `truth`: all children for `all` true and `any` false, else the first one decides."""
    if node is None:
        return True
    group = next((g for g in ("all", "any") if g in node), None)
    if group is None:
        return _set(node, truth, parameters, entries, facts)
    children = node[group] if (group == "all") == truth else node[group][:1]
    return all(_make(child, truth, parameters, entries, facts) for child in children)


def _case(rule: dict, name: str, expect: str, facts: dict) -> dict:
    case: dict = {"rule_id": rule["rule_id"], "name": name, "expect": expect, "facts": facts, "generated": True}
    if rule.get("roles"):
        case["roles"] = [rule["roles"][0]]
    if rule.get("markets"):
        case["market"] = "DE" if rule["markets"][0] == "EU" else rule["markets"][0]
    if rule.get("sectors"):
        case["sector"] = rule["sectors"][0]
    if rule.get("responsible"):
        case["responsible"] = True
    return case


def generated_tests(content: dict, rule_id: str) -> list[dict]:
    """Up to three tests of a rule: one that fires, one that passes and one with a missing fact. Each is run, and one that does not
    give its outcome is left out, so a rule that cannot be tested this way stays untested. A rule with a condition on a text gets none."""
    rule = next(r for r in content["rules"] if r["rule_id"] == rule_id)
    positions = {p["issue_id"]: p for p in content["positions"]}
    if is_off(rule) or has_null_parameter(rule, positions):
        return []
    entries, parameters = criteria_of(content), (positions.get(rule["issue_id"]) or {}).get("parameters") or {}
    if any(entries[leaf["fact"]]["type"] == "text" for part in ("when", "fires_if", "unless") for leaf in leaves(rule.get(part))):
        return []
    cases = []
    for name, expect, truth in (("Fires", "fired", True), ("Passes", "passed", False), ("A fact is missing", "missing", None)):
        facts: dict = {}
        ok = _make(rule.get("when"), True, parameters, entries, facts)
        if truth is False:
            ok = ok and rule.get("fires_if") is not None and _make(rule["fires_if"], False, parameters, entries, facts)
        else:
            ok = ok and _make(rule.get("fires_if"), True, parameters, entries, facts) and _make(rule.get("unless"), False, parameters, entries, facts)
        if truth is None:
            first = next((x for x in leaves(rule.get("fires_if")) if x["op"] != "is_not_true" and x["fact"] not in ALWAYS_VALUED), None)
            ok = ok and first is not None
            if ok:
                facts.pop(first["fact"], None)
        if ok:
            cases.append(_case(rule, name, expect, facts))
    return [c for c in cases if _got(content, rule, c) == c["expect"]]
