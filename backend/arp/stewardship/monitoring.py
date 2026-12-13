"""Stage 1 monitoring rules: which company data raises a trigger.

The rules are a ZEN decision table (`data/house_monitoring_policy.graph.json`,
hit policy `collect`, output path `triggers`), so one issuer can raise several
triggers. Each trigger has a type from the Trigger Event enum, a theme, a
severity, the rule that fired and a reason. Missing data never raises a
trigger: decision-table cells do not match null.

A trigger is matched to an open engagement on the same issuer and theme; an
unmatched trigger makes the issuer a selection candidate, and a person can open
an engagement from it.
"""

from __future__ import annotations

import ast
import operator
from collections import Counter
from collections.abc import Callable
from functools import cache

from arp.schemas.engagement import EngagementRecord, EscalationStage, IssueStatus
from arp.stewardship.style import load

OPEN = {IssueStatus.OPEN, IssueStatus.STALLED}
TYPES = {
    "vote_outcome",
    "controversy",
    "score_change",
    "holding_change",
    "commitment_missed",
    "engagement_stalled",
    "calendar",
    "manual",
}
SEVERITIES = {"low", "medium", "high"}


def load_graph() -> dict:
    return load("house_monitoring_policy.graph.json")


def open_engagements(records: list[EngagementRecord]) -> dict[tuple[str, str], str]:
    """(company_id, theme) -> the open (or stalled) engagement's issue_id, the last one where there are several."""
    return {(r.company_id, i.theme): i.issue_id for r in records for i in r.issues if i.status in OPEN}


@cache
def _split(path: str) -> list[str]:
    return path.split(".")


def _nest(flat: dict[str, object]) -> dict:
    out: dict = {}
    for key, value in flat.items():
        cur = out
        parts = _split(key)
        for p in parts[:-1]:
            cur = cur.setdefault(p, {})
        cur[parts[-1]] = value
    return out


def _parse_literal(expr: str) -> object:
    s = expr.strip()
    if s == "true":
        return True
    if s == "false":
        return False
    try:
        return ast.literal_eval(s)
    except (SyntaxError, ValueError, TypeError, RecursionError) as exc:
        raise ValueError(f"Invalid rule literal: {expr!r}") from exc


_COMPARES = (("<=", operator.le), (">=", operator.ge), ("<", operator.lt), (">", operator.gt))
_NOT_PARSED = object()


def _cell_test(expr: object) -> Callable[[object], bool] | None:
    """The test for one rule cell, or None when the cell matches every value."""
    if expr is None:
        return None
    text = expr if isinstance(expr, str) else str(expr)
    cell = text.strip()
    if not cell:
        return None
    for op, compare in _COMPARES:
        if cell.startswith(op):
            return _threshold_test(compare, cell[len(op) :].strip(), text)
    return _literal_test(cell)


# The two tests parse their cell when a value first needs it, not when the table is prepared: a null value never
# matches, and a threshold only looks at numbers. So a malformed cell raises exactly when a value reaches it.
def _threshold_test(compare: Callable[[float, float], bool], number: str, text: str) -> Callable[[object], bool]:
    threshold: float | None = None

    def test(value: object) -> bool:
        nonlocal threshold
        if value is None or isinstance(value, bool) or not isinstance(value, int | float):
            return False
        if threshold is None:
            try:
                threshold = float(number)
            except ValueError as exc:
                raise ValueError(f"Invalid numeric threshold: {text!r}") from exc
        return compare(value, threshold)

    return test


def _literal_test(cell: str) -> Callable[[object], bool]:
    target: object = _NOT_PARSED

    def test(value: object) -> bool:
        nonlocal target
        if value is None:
            return False
        if target is _NOT_PARSED:
            target = _parse_literal(cell)
        return isinstance(value, bool) == isinstance(target, bool) and value == target

    return test


def _malformed(error: Exception) -> Callable[[object], bool]:
    def fail(_value: object) -> bool:
        raise ValueError(f"Malformed decisionTableNode entry: {error}") from error

    return fail


def _read(ctx: dict, path: list[str]) -> object:
    cur: object = ctx
    for part in path:
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


class _Rules:
    """A decision table prepared once, then run against every issuer.

    Field paths are split and cells parsed once, not once per issuer and rule. Every error of the table still
    surfaces at the first issuer and rule that reaches it, with the message it always had.
    """

    def __init__(self, graph: dict) -> None:
        nodes = graph.get("nodes") if isinstance(graph, dict) else None
        if not isinstance(nodes, list):
            raise ValueError("Monitoring graph must contain a list of nodes")
        table = next((n for n in nodes if isinstance(n, dict) and n.get("type") == "decisionTableNode"), None)
        if not table or not isinstance(table.get("content"), dict):
            raise ValueError("Monitoring graph has no decisionTableNode")
        content = table["content"]
        inputs = content.get("inputs") or []
        self.outputs = content.get("outputs") or []
        rules = content.get("rules") or []
        if not (isinstance(inputs, list) and isinstance(self.outputs, list) and isinstance(rules, list)):
            raise ValueError("decisionTableNode inputs, outputs, and rules must be lists")
        self.paths = [self._path(inp) for inp in inputs]
        self.rules = [(self._tests(rule, inputs), rule) for rule in rules]
        self.triggers: list[dict | None] = [None] * len(rules)  # each rule's output, parsed on its first hit

    @staticmethod
    def _path(inp: object) -> list[str] | Exception:
        """An input's field path, or the error that reading its `field` or `id` raises."""
        try:
            path = inp["field"].split(".")  # type: ignore[index]
            hash(inp["id"])  # type: ignore[index]  # a rule cell is looked up by it, so it must be hashable
        except (KeyError, TypeError, AttributeError) as exc:
            return exc
        return path

    def _tests(self, rule: object, inputs: list) -> list[tuple[int, Callable[[object], bool]]] | None:
        """(input index, test) for each input of the rule that can fail, in input order; None if the rule is no object."""
        if not isinstance(rule, dict):
            return None
        tests = []
        for i, (inp, path) in enumerate(zip(inputs, self.paths, strict=True)):
            if isinstance(path, Exception):
                tests.append((i, _malformed(path)))
            elif test := _cell_test(rule.get(inp["id"])):
                tests.append((i, test))
        return tests

    def hits(self, ctx: dict) -> list[dict]:
        """The output of every rule that matches the issuer's context; the dicts are shared, so read-only."""
        values = [None if isinstance(p, Exception) else _read(ctx, p) for p in self.paths]
        hits = []
        for n, (tests, rule) in enumerate(self.rules):
            if tests is None:
                raise ValueError("Each decisionTableNode rule must be an object")
            if all(test(values[i]) for i, test in tests):
                if self.triggers[n] is None:
                    self.triggers[n] = self._trigger(rule)
                hits.append(self.triggers[n])
        return hits

    def _trigger(self, rule: dict) -> dict:
        try:
            return {
                o["field"]: _parse_literal("''" if rule.get(o["id"]) is None else str(rule.get(o["id"])))
                for o in self.outputs
            }
        except (KeyError, TypeError, AttributeError) as exc:
            raise ValueError(f"Malformed decisionTableNode entry: {exc}") from exc


def issuer_contexts(sample: dict, records: list[EngagementRecord]) -> list[dict]:
    """One context per issuer: holdings, company flags and engagement history."""
    history: dict[str, dict] = {}
    for r in records:
        open_issues = [i for i in r.issues if i.status in OPEN]
        history[r.company_id] = {
            "open_engagements": len(open_issues),
            "escalated": any(i.escalation_stage != EscalationStage.PRIVATE_ENGAGEMENT for i in open_issues),
        }
    return [
        {
            "issuer_id": i["issuer_id"],
            "name": i["name"],
            "holding": i.get("holding", {}),
            "issuer": {**_nest(i["fields"]), "region": i["region"], "sector": i["sector"]},
            "history": history.get(i["issuer_id"], {"open_engagements": 0, "escalated": False}),
        }
        for i in sample["issuers"]
    ]


def evaluate(graph: dict, sample: dict, records: list[EngagementRecord]) -> list[dict]:
    """Every trigger the rules raise on the sample, matched to open engagements."""
    open_by_theme = open_engagements(records)
    out = []
    rules: _Rules | None = None
    for c in issuer_contexts(sample, records):
        rules = rules or _Rules(graph)  # prepared on the first issuer: with none, a malformed graph raises nothing
        for t in rules.hits(c):
            if t.get("type") not in TYPES or t.get("severity") not in SEVERITIES or not t.get("theme"):
                raise ValueError(f"Monitoring rule {t.get('rule')!r} returned an invalid trigger for {c['issuer_id']}: {t}")
            out.append(
                {
                    "issuer_id": c["issuer_id"],
                    "company": c["name"],
                    "sector": c["issuer"]["sector"],
                    **{k: t.get(k) for k in ("type", "theme", "severity", "rule", "reason")},
                    "engagement_id": open_by_theme.get((c["issuer_id"], t["theme"])),
                    # raised by demo votes alone: no against-management vote outside the demo sources (owner, 15 Nov 2026)
                    "demo": t.get("rule") == "vote_against_management"
                    and not c["issuer"].get("vote", {}).get("against_management_non_demo"),
                }
            )
    return out


def preview(candidate: dict, active: dict, sample: dict, records: list[EngagementRecord]) -> dict:
    """What a candidate rule set would raise against the active one."""
    new, old = evaluate(candidate, sample, records), evaluate(active, sample, records)
    new_ids, old_ids = {t["issuer_id"] for t in new}, {t["issuer_id"] for t in old}
    names = {t["issuer_id"]: t["company"] for t in new + old}
    return {
        "companies": len(sample["issuers"]),
        "triggers_candidate": len(new),
        "triggers_active": len(old),
        "flagged_candidate": len(new_ids),
        "flagged_active": len(old_ids),
        "by_rule_candidate": dict(Counter(t["rule"] for t in new)),
        "by_rule_active": dict(Counter(t["rule"] for t in old)),
        "newly_flagged": [{"issuer_id": i, "company": names[i]} for i in sorted(new_ids - old_ids)],
        "no_longer_flagged": [{"issuer_id": i, "company": names[i]} for i in sorted(old_ids - new_ids)],
        "triggers": new,
    }
