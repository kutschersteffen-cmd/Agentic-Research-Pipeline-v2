"""The rule format of a voting guideline version and its validation (spec voting-rules-engine, slice 1).

`check(content)` is pure: it returns the errors that stop a version from being saved and the warnings that do not.
The engine that runs the rules is `arp.stewardship.voting_rules`."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from arp.stewardship import voting
from arp.stewardship.voting_kinds import KINDS

LEVELS = ("constraint", "exception", "house", "default")
RESULTS = ("for", "against", "abstain", "withhold", "refer")
ON_MISSING = ("refer", "against", "pass")
TOPICS = ("environment", "social", "audit")  # what a responsible person answers for (spec proxy-desk-rules-builder)
FALLBACKS = ("refer", "nomination_committee_chair", "board_chair")  # where a rule goes when nobody responsible is up
COMPARE_OPS = ("<", "<=", ">", ">=", "==", "!=")
OPS = (*COMPARE_OPS, "contains_any", "is_not_true")
MAX_DEPTH = 3
EU_MEMBERS = frozenset(
    ["AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE"]
)  # fmt: skip
_COUNTRY = re.compile(r"[A-Z]{2}")


class Checked(dict):
    """`{"errors": [...], "warnings": [...]}` that also reads as attributes."""

    @property
    def errors(self) -> list[str]:
        return self["errors"]

    @property
    def warnings(self) -> list[str]:
        return self["warnings"]


ALWAYS_VALUED = ("item_text", "contested_election", "engagement_escalating")  # facts every item has a value for
TEST_OUTCOMES = ("fired", "passed", "missing", "not_applicable", "skipped", "excepted")
CONDITIONS = ("when", "fires_if", "unless")


def criteria_of(content: dict) -> dict[str, dict]:
    """The facts a version's rules may read: the catalogue and the own criteria of the version, by key."""
    own = content.get("criteria")
    return {**voting.CATALOGUE, **{c["key"]: c for c in own if isinstance(c, dict) and isinstance(c.get("key"), str)}} if isinstance(own, list) else dict(voting.CATALOGUE)


def leaves(node: Any) -> list[dict]:
    """The leaf conditions of a condition tree (empty for none)."""
    if not isinstance(node, dict):
        return []
    group = next((g for g in ("all", "any") if g in node), None)
    return [leaf for child in node[group] for leaf in leaves(child)] if group else [node]


def can_be_missing(rule: dict) -> bool:
    """Whether a rule can end `missing`: it names a role, market or sector, or reads a fact that may be absent."""
    if rule.get("roles") or rule.get("markets") or rule.get("sectors"):
        return True
    return any(leaf["op"] != "is_not_true" and leaf["fact"] not in ALWAYS_VALUED for part in CONDITIONS for leaf in leaves(rule.get(part)))


def rule_keys(rule: dict) -> set[str]:
    """The fact keys a rule reads: in its conditions, also as the limit of a comparison with another criterion."""
    keys = set()
    for part in CONDITIONS:
        for leaf in leaves(rule.get(part)):
            keys.add(leaf["fact"])
            if isinstance(leaf.get("value"), dict) and "fact" in leaf["value"]:
                keys.add(leaf["value"]["fact"])
    return keys


def is_off(rule: dict) -> bool:
    """Whether a rule is switched off in its version: it is not run, and its tests are kept but not required."""
    return rule.get("enabled", True) is False


def has_null_parameter(rule: dict, positions: dict[str, dict]) -> bool:
    """Whether a parameter the rule reads is null in this version, which skips the rule."""
    parameters = (positions.get(rule["issue_id"]) or {}).get("parameters") or {}
    refs = [leaf["value"]["param"] for part in CONDITIONS for leaf in leaves(rule.get(part)) if isinstance(leaf.get("value"), dict) and "param" in leaf["value"]]
    return any(param_value(parameters, ref)[1] is None for ref in refs)


def is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def param_value(parameters: dict, name: str) -> tuple[bool, Any]:
    """(whether the dotted parameter exists, its value)."""
    node: Any = parameters
    for part in name.split("."):
        if not isinstance(node, dict) or part not in node:
            return False, None
        node = node[part]
    return True, node


def _iso(value: Any) -> date | None:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _value_error(key: str, op: str, kind: str, value: Any) -> list[str]:
    if op == "contains_any":
        good = isinstance(value, list) and value and all(isinstance(v, str) for v in value)
        return [] if good else [f"'contains_any' on '{key}' needs a list of texts"]
    typed = {"number": is_number(value), "bool": isinstance(value, bool), "text": isinstance(value, str)}[kind]
    return [] if typed else [f"the value for '{key}' must be a {kind}"]


def _fact_value_errors(key: str, kind: str, other: Any, entries: dict[str, dict]) -> list[str]:
    """A number condition may compare with another criterion: `{"fact": "<key>"}`."""
    if not isinstance(other, str) or other not in entries:
        return [f"unknown fact key '{other}'"]
    if kind != "number" or entries[other]["type"] != "number":
        return [f"the value for '{other}' must be a number criterion"]
    return []


def _leaf_errors(leaf: dict, parameters: dict, entries: dict[str, dict]) -> list[str]:
    key, op, value = leaf.get("fact"), leaf.get("op"), leaf.get("value")
    entry = entries.get(key) if isinstance(key, str) else None
    if entry is None:
        return [f"unknown fact key '{key}'"]
    if op not in OPS:
        return [f"unknown operator '{op}'"]
    kind = entry["type"]
    fits = {"number": COMPARE_OPS, "bool": ("==", "!=", "is_not_true"), "text": ("==", "!=", "contains_any")}[kind]
    if op not in fits:
        return [f"operator '{op}' does not fit the {kind} fact '{key}'"]
    unknown = sorted(set(leaf) - {"fact", "op", "value"})
    if unknown:
        return [f"unknown key '{unknown[0]}' in a condition on '{key}'"]
    if op == "is_not_true":
        return [] if value is None else [f"operator 'is_not_true' takes no value (fact '{key}')"]
    if isinstance(value, dict) and set(value) == {"fact"}:
        return _fact_value_errors(key, kind, value["fact"], entries)
    if isinstance(value, dict):
        ok, found = param_value(parameters, str(value.get("param")))
        if not ok:
            return [f"unknown parameter '{value.get('param')}'"]
        # Only null switches a check off; any other value must have the type the fact needs.
        return [] if found is None else _value_error(f"{value['param']}", op, kind, found)
    return _value_error(key, op, kind, value)


def _condition_errors(node: Any, parameters: dict, entries: dict[str, dict], depth: int = 1) -> list[str]:
    if not isinstance(node, dict):
        return ["a condition must be an object"]
    group = next((g for g in ("all", "any") if g in node), None)
    if group is None:
        return _leaf_errors(node, parameters, entries)
    if set(node) != {group}:
        return ["a group has exactly one of 'all' or 'any'"]
    if depth > MAX_DEPTH:
        return [f"conditions nest at most {MAX_DEPTH} deep"]
    children = node[group]
    if not isinstance(children, list) or not children:
        return [f"'{group}' needs a non-empty list"]
    return [e for child in children for e in _condition_errors(child, parameters, entries, depth + 1)]


def _scope_errors(rule: dict) -> list[str]:
    errors = []
    kinds, roles = rule.get("kinds"), rule.get("roles") or []
    if not isinstance(kinds, list) or not kinds:
        errors.append("kinds needs at least one kind")
    errors += [f"unknown kind '{k}'" for k in kinds or [] if k not in KINDS]
    errors += [f"unknown role '{r}'" for r in roles if r not in voting.ROLES]
    if roles and kinds and kinds != ["director_election"]:
        errors.append("roles only fit the kind director_election")
    errors += [f"unknown market '{m}'" for m in rule.get("markets") or [] if m != "EU" and not _COUNTRY.fullmatch(str(m))]
    start, end = rule.get("valid_from"), rule.get("valid_to")
    for name, bound in (("valid_from", start), ("valid_to", end)):
        if bound is not None and _iso(bound) is None:
            errors.append(f"{name} must be an ISO date")
    if _iso(start) and _iso(end) and _iso(start) > _iso(end):
        errors.append("valid_from is after valid_to")
    return errors


RULE_KEYS = frozenset(
    ["rule_id", "issue_id", "level", "kinds", "roles", "markets", "sectors", "valid_from", "valid_to", "when", "fires_if", "unless", "result", "on_missing", "overrides", "rationale",
     "enabled", "name", "responsible"]
)  # fmt: skip
RESPONSIBLE_KEYS = frozenset(["topic", "members", "if_unknown", "if_not_up"])
_LISTS = ("kinds", "roles", "markets", "sectors", "overrides")


def _shape_errors(rule: dict) -> list[str]:
    """Keys and list fields the other checks can rely on."""
    errors = [f"unknown key '{k}'" for k in sorted(set(rule) - RULE_KEYS, key=str)]
    errors += [f"{k} must be a list of texts" for k in _LISTS if rule.get(k) is not None and not (isinstance(rule[k], list) and all(isinstance(v, str) for v in rule[k]))]
    if not isinstance(rule.get("issue_id"), str):
        errors.append("issue_id must be a text")
    if not isinstance(rule.get("enabled", True), bool):
        errors.append("enabled must be true or false")
    name = rule.get("name")
    if name is not None and not (isinstance(name, str) and 1 <= len(name) <= 80):
        errors.append("name must be a text of 1 to 80 characters")
    return errors


def _responsible_errors(rule: dict) -> list[str]:
    spec = rule.get("responsible")
    if spec is None:
        return []
    if not isinstance(spec, dict):
        return ["responsible must be an object"]
    errors = [f"unknown key '{k}' in responsible" for k in sorted(set(spec) - RESPONSIBLE_KEYS, key=str)]
    if spec.get("topic") not in TOPICS:
        errors.append(f"responsible needs a topic: {', '.join(TOPICS)}")
    if spec.get("members", "chair") not in ("chair", "all"):
        errors.append("members must be chair or all")
    if spec.get("if_unknown", "refer") not in FALLBACKS:
        errors.append(f"if_unknown must be one of {', '.join(FALLBACKS)}")
    if spec.get("if_not_up", "nomination_committee_chair") not in (*FALLBACKS, "next_election"):
        errors.append(f"if_not_up must be one of {', '.join((*FALLBACKS, 'next_election'))}")
    if rule.get("roles"):
        errors.append("use either roles or responsible")
    if rule.get("kinds") != ["director_election"]:
        errors.append("responsible only fits the kind director_election")
    if rule.get("result") == "for":
        errors.append("a rule for a responsible person cannot recommend for")
    return errors


def _rule_errors(rule: dict, positions: dict[str, dict], rules_by_id: dict[str, dict], entries: dict[str, dict]) -> list[str]:
    if shape := _shape_errors(rule):
        return shape
    level, result = rule.get("level"), rule.get("result")
    errors = [f"unknown issue_id '{rule.get('issue_id')}'"] if not isinstance(rule.get("issue_id"), str) or rule["issue_id"] not in positions else []
    if level not in LEVELS:
        errors.append(f"unknown level '{level}'")
    if level == "exception" and result is not None:
        errors.append("an exception has no result")
    elif level != "exception" and result not in RESULTS:
        errors.append(f"unknown result '{result}'")
    if rule.get("on_missing", "refer") not in ON_MISSING:
        errors.append(f"unknown on_missing '{rule.get('on_missing')}'")
    parameters = (positions.get(rule.get("issue_id")) or {}).get("parameters") or {}
    for part in CONDITIONS:
        if rule.get(part) is not None:
            errors += _condition_errors(rule[part], parameters, entries)
    if level == "exception" and rule.get("unless") is not None:
        errors.append("an exception has no unless")
    errors += _scope_errors(rule) + _responsible_errors(rule)
    overrides = rule.get("overrides") or []
    if overrides and level != "exception":
        errors.append("overrides only fit an exception")
    for target in overrides:
        if target not in rules_by_id:
            errors.append(f"overrides unknown rule '{target}'")
        elif rules_by_id[target].get("level") in ("constraint", "exception"):
            errors.append(f"an exception cannot override the {rules_by_id[target]['level']} '{target}'")
    return errors


def _warnings(positions: list[dict], rules: list[dict]) -> list[str]:
    checking = {r.get("issue_id") for r in rules if r.get("level") in ("house", "default")}
    out = [f"uncovered: {p['issue_id']}" for p in positions if p.get("required", True) and p["issue_id"] not in checking]
    defaults = {k for r in rules if r.get("level") == "default" for k in r.get("kinds") or []}
    kinds = [k for r in rules if r.get("level") != "default" for k in r.get("kinds") or []]
    return out + [f"no default rule for {k}" for k in dict.fromkeys(kinds) if k not in defaults]


def _fact_value_ok(entries: dict[str, dict], key: str, value: Any) -> bool:
    kind = entries[key]["type"]
    return {"number": is_number(value), "bool": isinstance(value, bool), "text": isinstance(value, str)}[kind]


def _test_shape_errors(case: dict, name: str) -> list[str]:
    errors = [f"{name}: {key} must be text" for key in ("rule_id", "name", "market", "sector") if case.get(key) is not None and not isinstance(case[key], str)]
    if not isinstance(case.get("facts") or {}, dict):
        errors.append(f"{name}: facts must be an object")
    roles = case.get("roles")
    if roles is not None and not (isinstance(roles, list) and all(isinstance(r, str) for r in roles)):
        errors.append(f"{name}: roles must be a list of texts")
    return errors


def _test_errors(case: Any, rule_ids: set[str], entries: dict[str, dict]) -> list[str]:
    if not isinstance(case, dict):
        return ["a test must be an object"]
    name = f"Test {case.get('rule_id')} / {case.get('name')}"
    if shape := _test_shape_errors(case, name):
        return shape
    errors = []
    if case.get("rule_id") not in rule_ids:
        errors.append(f"{name}: unknown rule")
    if case.get("expect") not in TEST_OUTCOMES:
        errors.append(f"{name}: expect must be one of {', '.join(TEST_OUTCOMES)}")
    facts = case.get("facts") or {}
    errors += [f"{name}: unknown fact key '{k}'" for k in facts if k not in entries]
    errors += [f"{name}: the value of '{k}' must be a {entries[k]['type']}" for k, v in facts.items()
               if k in entries and not _fact_value_ok(entries, k, v)]  # fmt: skip
    errors += [f"{name}: unknown role '{r}'" for r in case.get("roles") or [] if r not in voting.ROLES]
    return errors


def check(content: dict) -> Checked:
    """Errors and warnings of the rules in a version's content (the positions are checked elsewhere)."""
    rules = content.get("rules")
    if not isinstance(rules, list) or not all(isinstance(r, dict) for r in rules):
        return Checked(errors=["rules must be a list of rule objects"], warnings=[])
    listed = content.get("positions")
    if not isinstance(listed, list) or not all(isinstance(p, dict) and isinstance(p.get("issue_id"), str) for p in listed):
        return Checked(errors=["positions must be a list of positions with an issue_id"], warnings=[])
    own = content.get("criteria")
    if own is not None and not (isinstance(own, list) and all(isinstance(c, dict) and isinstance(c.get("key"), str) and c.get("type") in ("number", "bool") for c in own)):
        return Checked(errors=["criteria must be a list of criteria with a key and the type number or bool"], warnings=[])
    entries = criteria_of(content)
    positions = {p["issue_id"]: p for p in listed}
    ids = [r["rule_id"] for r in rules if isinstance(r.get("rule_id"), str)]
    by_id = {r["rule_id"]: r for r in rules if isinstance(r.get("rule_id"), str)}
    errors = [f"rule_id '{i}' is used twice" for i in dict.fromkeys(ids) if ids.count(i) > 1]
    errors += ["every rule needs a rule_id" for r in rules if not isinstance(r.get("rule_id"), str) or not r["rule_id"]]
    for rule in rules:
        errors += [f"Rule {rule.get('rule_id')}: {e}" for e in _rule_errors(rule, positions, by_id, entries)]
    tests = content.get("tests") or []
    if not isinstance(tests, list):
        errors.append("tests must be a list of tests")
        tests = []
    errors += [e for case in tests for e in _test_errors(case, set(by_id), entries)]
    errors += [f"Position {i}: required must be true or false" for i, p in positions.items() if not isinstance(p.get("required", True), bool)]
    return Checked(errors=errors, warnings=[] if errors else _warnings(content.get("positions") or [], rules))
