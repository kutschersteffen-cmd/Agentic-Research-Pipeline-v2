"""The rules engine of the voting guidelines (spec voting-rules-engine, slice 1): rules as data inside a guideline
version, run on one ballot item with its grounded facts, giving a direction and the rule trace behind it.

Pure functions: facts, the version's content and what the database knows about the meeting come in as arguments, nothing
is read or written here (`arp.domains.stewardiq.vote_store` does the reading). A version whose content has no `rules` key
runs today's `arp.stewardship.voting.evaluate`, unchanged. A recommendation only, no vote leaves the system.

"For" is never a fallback: it comes from a rule that fired, and only when every required position that covers the item
was checked. A missing fact sends the item to an analyst."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from typing import Any

from arp.stewardship import voting
from arp.stewardship.style import load
from arp.stewardship.voting_kinds import classify, covers
from arp.stewardship.voting_rules_check import EU_MEMBERS, check, is_number, param_value

__all__ = ["Item", "MeetingContext", "Result", "check", "classify", "deciding_issue_ids", "evaluate_item", "starter"]

_BASIS = ("proxy statement", "other document", "computed", "context", "not disclosed")  # the later, the weaker
_LIVE = ("fired", "undisclosed")
_ORDER_WORDS = {"<": ("below", "at or above"), "<=": ("at or below", "above"), ">": ("above", "within"), ">=": ("at or above", "below")}
_UNKNOWNS = ("roles", "market", "sector")
TEST_DIRECTOR = "Test Director"  # the director whose facts a rule test gives


@dataclass(frozen=True)
class Item:
    description: str | None
    categories: tuple[str, ...] | list[str] = ()
    proponent: str | None = None


@dataclass(frozen=True)
class MeetingContext:
    """What the database knows about the meeting of an item, beyond its facts."""

    market: str | None = None
    sector: str | None = None
    meeting_date: date | None = None
    escalating: bool = False
    contested: bool = False


@dataclass(frozen=True)
class Result:
    kind: str
    director: str | None
    evaluation: voting.Evaluation


# --- What a fact key gives ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Got:
    """The value of a fact key for one item; `value` None means missing."""

    value: Any = None
    ids: tuple[str, ...] = ()
    basis: str | None = None


def _show(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    text = voting._fmt(round(value, 2) if isinstance(value, float) else value)
    return text if len(text) <= 60 else text[:59] + "…"


class _Values:
    """The facts of one item: stored facts, and the keys the engine derives from the ballot, the sector or other facts."""

    def __init__(self, kind: str, director: str | None, item: Item, facts: list[dict], context: MeetingContext) -> None:
        self.facts = voting.Context(kind, director, facts, {}, context.escalating)
        self.item, self.context = item, context

    def roles(self) -> set[str] | None:
        return self.facts.roles()

    def get(self, key: str) -> Got:
        entry = voting.CATALOGUE[key]
        if key == "item_text":
            return Got(self.item.description or "")
        if key == "contested_election":
            return Got(self.context.contested)
        if key == "engagement_escalating":
            return Got(self.context.escalating)
        if key == "non_audit_to_audit_fee_ratio":
            return self._fee_ratio()
        if self.facts.fact(key) is not None:  # a grounded fact beats a derived value
            return self._stored(key)
        if key == "board_tenure_years":
            return self._tenure()
        if key == "prior_say_on_pay_dissent_pct":
            return self._dissent()
        return self._sector(entry) if "true_for" in entry else self._stored(key)

    def _stored(self, key: str) -> Got:
        fact, ids = self.facts.fact(key), self.facts.ids(key)
        if fact is None:
            return Got(None, ids)
        column = {"bool": "value_bool", "text": "value_text"}.get(voting.CATALOGUE[key]["type"], "value_num")
        return Got(fact[column], ids, "proxy statement")

    def _dissent(self) -> Got:
        support = self._stored("prior_say_on_pay_support_pct")
        return Got(None if support.value is None else 100 - support.value, support.ids, "computed")

    def _tenure(self) -> Got:
        since, day = self._stored("director_since_year"), self.context.meeting_date
        if since.value is None or day is None or not 1900 <= since.value <= day.year:  # "7" read as a year is no year
            return Got(None, since.ids, "computed")
        return Got(day.year - since.value, since.ids, "computed")

    def _sector(self, entry: dict) -> Got:
        sector = (self.context.sector or "").strip().casefold()
        for value, labels in ((True, entry["true_for"]), (False, entry["false_for"])):
            if sector in (label.casefold() for label in labels):
                return Got(value, (), "context")
        return Got(None)

    def _fee_ratio(self) -> Got:
        """From the two fee facts when both exist (each with its fiscal period), else the stored ratio."""
        audit, other = self.facts.fact("audit_fees"), self.facts.fact("non_audit_fees")
        if audit is None or other is None:
            return self._stored("non_audit_to_audit_fee_ratio")
        ids = self.facts.ids("audit_fees", "non_audit_fees")
        same_period = audit.get("fiscal_period") == other.get("fiscal_period")
        if not same_period or not audit["value_num"] or audit["value_num"] <= 0 or other["value_num"] is None:
            return Got(None, ids)
        return Got(other["value_num"] / audit["value_num"], ids, "computed")


# --- One condition -----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Eval:
    truth: bool | None  # None: a fact is missing, or a parameter is null (`skipped`)
    missing: tuple[str, ...] = ()
    ids: tuple[str, ...] = ()
    basis: tuple[str, ...] = ()
    skipped: bool = False
    leaf: tuple[str | None, str | None, str] | None = None  # value, limit and reason of the leaf that decided


_ALWAYS = _Eval(True, leaf=(None, None, "applies without a condition"))


def _unique(parts: Any) -> tuple:
    return tuple(dict.fromkeys(p for group in parts for p in group))


def _limit(spec: Any, parameters: dict) -> tuple[Any, bool]:
    """(the value to compare with, whether the rule is skipped because its parameter is null)."""
    if isinstance(spec, dict):
        _, value = param_value(parameters, spec["param"])
        return value, value is None
    return spec, False


def _compare(op: str, value: Any, limit: Any) -> bool:
    if op == "contains_any":
        return any(word.lower() in str(value).lower() for word in limit)
    if op in ("==", "!="):
        same = value.casefold() == limit.casefold() if isinstance(value, str) and isinstance(limit, str) else value == limit
        return same == (op == "==")
    return {"<": value < limit, "<=": value <= limit, ">": value > limit, ">=": value >= limit}[op]


def _reason(key: str, op: str, value: Any, limit: Any, truth: bool) -> str:
    shown = _show(value)
    if op in _ORDER_WORDS:
        return f"{key} {shown} is {_ORDER_WORDS[op][0 if truth else 1]} the limit {_show(limit)}"
    if op == "contains_any":
        return f"{key} {'contains' if truth else 'contains none of'} {_show(limit)}"
    return f"{key} {shown} {'matches' if truth else 'differs from'} {_show(limit)}"


def _leaf(leaf: dict, values: _Values, parameters: dict) -> _Eval:
    key, op = leaf["fact"], leaf["op"]
    got = values.get(key)
    base = {"ids": got.ids, "basis": (got.basis,) if got.basis else ()}
    limit, skipped = _limit(leaf.get("value"), parameters)
    if skipped or (op in _ORDER_WORDS and not is_number(limit)):
        return _Eval(None, skipped=True, **base)
    if op == "is_not_true":
        return _Eval(got.value is not True, leaf=(_show(got.value), None, f"{key} is {_show(got.value) or 'not stated'}"), **base)
    if got.value is None:
        return _Eval(None, missing=(key,), **base)
    truth = _compare(op, got.value, limit)
    return _Eval(truth, leaf=(_show(got.value), _show(limit), _reason(key, op, got.value, limit, truth)), **base)


def _eval(node: dict, values: _Values, parameters: dict) -> _Eval:
    """Three-valued: `all` is false when a part is false, else missing when a part is; `any` is true when a part is true,
    else missing when a part is."""
    group = "all" if "all" in node else "any" if "any" in node else None
    if group is None:
        return _leaf(node, values, parameters)
    parts = [_eval(child, values, parameters) for child in node[group]]
    decisive = group == "any"  # the truth value that settles the group
    hit = next((p for p in parts if p.truth is decisive), None)
    if hit is not None:
        truth, leaf = decisive, hit.leaf
    elif any(p.truth is None for p in parts):
        truth, leaf = None, None
    else:
        truth, leaf = not decisive, parts[0].leaf
    missing = _unique(p.missing for p in parts if p.truth is None) if truth is None else ()
    return _Eval(truth, missing, _unique(p.ids for p in parts), _unique(p.basis for p in parts),
                 any(p.skipped for p in parts), leaf)  # fmt: skip


# --- One rule ----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Entry:
    """One line of the trace: the outcome of a rule, or of a position nothing checks."""

    issue_id: str
    outcome: str
    reason: str
    rule_id: str | None = None
    level: str | None = None
    fact_ids: tuple[str, ...] = ()
    result: str | None = None  # the rule's result when it fired; `against` when it counts as undisclosed
    value: str | None = None
    limit: str | None = None
    basis: str | None = None
    rationale: str | None = None
    missing: tuple[str, ...] = ()
    overrides: tuple[str, ...] = ()

    def as_dict(self) -> dict:
        return {"issue_id": self.issue_id, "outcome": self.outcome, "reason": self.reason, "fact_ids": list(self.fact_ids),
                "rule_id": self.rule_id, "level": self.level, "result": self.result, "value": self.value, "limit": self.limit,
                "basis": self.basis, "rationale": self.rationale}  # fmt: skip


def _in_period(rule: dict, day: date | None) -> bool:
    start, end = rule.get("valid_from"), rule.get("valid_to")
    if day is None:
        return start is None and end is None
    return (start is None or date.fromisoformat(start) <= day) and (end is None or day <= date.fromisoformat(end))


def _markets(names: list[str]) -> set[str]:
    return {m for name in names for m in (EU_MEMBERS if name == "EU" else {name})}


def _scope(rule: dict, values: _Values) -> tuple[bool, list[str]]:
    """(whether the rule applies to this item, the things it names that are not known)."""
    context, unknown = values.context, []
    if rule.get("roles"):
        roles = values.roles()
        if roles is None:
            unknown.append("roles")
        elif not roles & set(rule["roles"]):
            return False, []
    if rule.get("markets"):
        if context.market is None:
            unknown.append("market")
        elif context.market not in _markets(rule["markets"]):
            return False, []
    if rule.get("sectors"):
        if context.sector is None:
            unknown.append("sector")
        elif context.sector.casefold() not in (s.casefold() for s in rule["sectors"]):
            return False, []
    return True, unknown


def _missing_text(key: str) -> str:
    return f"{key}: not known" if key in _UNKNOWNS else f"{key}: no grounded fact"


def _basis(stages: tuple[str, ...]) -> str | None:
    return max(stages, key=_BASIS.index) if stages else None


def _rule_entry(rule: dict, kind: str, values: _Values, positions: dict[str, dict]) -> Entry | None:
    """The trace entry of a rule on this item; None when the rule does not apply to its kind, role, market, sector or date."""
    if kind not in rule["kinds"] or not _in_period(rule, values.context.meeting_date):
        return None
    applies, unknown = _scope(rule, values)
    if not applies:
        return None
    parameters = positions[rule["issue_id"]].get("parameters") or {}
    when = _eval(rule["when"], values, parameters) if rule.get("when") else _ALWAYS
    fires = _eval(rule["fires_if"], values, parameters) if rule.get("fires_if") else _ALWAYS
    base = {"issue_id": rule["issue_id"], "rule_id": rule["rule_id"], "level": rule["level"], "rationale": rule.get("rationale"),
            "fact_ids": _unique((when.ids, fires.ids)), "basis": _basis(_unique((when.basis, fires.basis))),
            "overrides": tuple(rule.get("overrides") or ())}  # fmt: skip
    if when.truth is False and not when.skipped:
        return Entry(outcome="not_applicable", reason=when.leaf[2], **base)
    if when.skipped or fires.skipped:
        return Entry(outcome="skipped", reason="the parameter is null in the active guidelines", **base)
    missing = (*unknown, *(when.missing if when.truth is None else ()), *(fires.missing if fires.truth is None else ()))
    if missing:
        return Entry(outcome="missing", reason="; ".join(_missing_text(k) for k in missing), missing=missing, **base)
    value, limit, reason = fires.leaf
    outcome = "fired" if fires.truth else "passed"
    return Entry(outcome=outcome, reason=reason, result=rule.get("result") if fires.truth else None, value=value, limit=limit, **base)


def _lift(entries: list[Entry]) -> list[Entry]:
    """Rules that a fired exception names are `excepted`."""
    lifted = {t for e in entries if e.level == "exception" and e.outcome == "fired" for t in e.overrides}
    return [replace(e, outcome="excepted") if e.rule_id in lifted and e.outcome in _LIVE else e for e in entries]


# --- Direction ---------------------------------------------------------------------------------------------------


def _live(entries: list[Entry], level: str) -> list[Entry]:
    return [e for e in entries if e.level == level and e.outcome in _LIVE]


def _settle(live: list[Entry], label: str) -> tuple[str, str]:
    """The one result the entries agree on, else `refer` with the conflict."""
    results = {e.result for e in live}
    if len(results) == 1:
        return live[0].result, f"{label}: {', '.join(e.rule_id for e in live)}"
    return "refer", "conflict: " + ", ".join(f"{e.rule_id} ({e.result})" for e in live)


def _missing_reason(entries: list[Entry]) -> tuple[str, str]:
    return "refer", "missing: " + ", ".join(_unique(e.missing for e in entries))


def _blocking(entries: list[Entry]) -> list[Entry]:
    """Missing constraints, and missing exceptions that would lift a rule which fired."""
    fired = {e.rule_id for e in entries if e.outcome in _LIVE}
    return [e for e in entries if e.outcome == "missing" and (e.level == "constraint" or (e.level == "exception" and fired & set(e.overrides)))]


def _direction(entries: list[Entry], unchecked: list[str], kind: str) -> tuple[str, str]:
    """The first step that applies (spec "Direction")."""
    if constraints := _live(entries, "constraint"):
        return _settle(constraints, "constraint")
    if blocked := _blocking(entries):
        return _missing_reason(blocked)
    houses = _live(entries, "house")
    settled = _settle(houses, "house rule") if houses else None
    if settled and settled[0] != "for":
        return settled
    if missing := [e for e in entries if e.level == "house" and e.outcome == "missing"]:
        return _missing_reason(missing)
    if unchecked:
        return "refer", "not checked: " + ", ".join(unchecked)
    if settled:
        return settled
    if defaults := _live(entries, "default"):
        return _settle(defaults, "default")
    if missing := [e for e in entries if e.level == "default" and e.outcome == "missing"]:
        return _missing_reason(missing)
    return "refer", f"no default rule for {kind}"


def _not_checked(positions: list[dict], entries: list[Entry], kind: str, roles: set[str] | None) -> list[Entry]:
    """The positions that cover this item and that no house or default rule has an entry for."""
    checked = {e.issue_id for e in entries if e.level in ("house", "default")}
    return [Entry(p["issue_id"], "not_checked", "no rule checks this position") for p in positions
            if p["issue_id"] not in checked and covers(p["vote_target"], kind, roles)]  # fmt: skip


def _evaluate(content: dict, kind: str, values: _Values) -> voting.Evaluation:
    positions = {p["issue_id"]: p for p in content["positions"]}
    entries = [e for rule in content["rules"] if (e := _rule_entry(rule, kind, values, positions)) is not None]
    entries = _lift(entries)
    unchecked = _not_checked(content["positions"], entries, kind, values.roles())
    required = [e.issue_id for e in unchecked if positions[e.issue_id].get("required", True)]
    direction, reason = _direction(entries, required, kind)
    decision = {"issue_id": "engine.decision", "outcome": "decided", "reason": reason, "fact_ids": [], "rule_id": None,
                "level": None, "result": None, "value": None, "limit": None, "basis": None, "rationale": None}  # fmt: skip
    return voting.Evaluation(direction, [e.as_dict() for e in (*entries, *unchecked)] + [decision])


def evaluate_item(content: dict, item: Item, facts: list[dict], context: MeetingContext) -> Result:
    """The kind, the director and the evaluation of one ballot item under a guideline version. `facts` of the meeting come
    oldest first. The content decides the engine: with a `rules` key the rules run, else today's twelve checks."""
    if "rules" not in content:
        kind, director = voting.classify(item.description, list(item.categories), item.proponent)
        return Result(kind, director, voting.evaluate(kind, director, facts, content["positions"], context.escalating))
    kind, director = classify(item.description, list(item.categories), item.proponent)
    return Result(kind, director, _evaluate(content, kind, _Values(kind, director, item, facts, context)))


def starter(positions: list[dict] | None = None) -> dict:
    """The bundled starter rules on top of `positions` (default: the bundled draft positions). An illustrative draft like
    the positions, not an approved house policy."""
    if positions is None:
        positions = load("house_voting_policy_draft.json")["positions"]
    return {"positions": positions, **load("house_voting_rules_draft.json")}


def deciding_issue_ids(trace: list[dict], direction: str) -> list[str]:
    """The positions behind a recommendation: the entries that fired (or count as undisclosed), are not defaults and
    gave the policy direction. An entry without a `level` (a version without rules) counts when it fired."""
    ids = [t["issue_id"] for t in trace if _decides(t, direction)]
    return list(dict.fromkeys(ids))


def deciding_rule_ids(trace: list[dict], direction: str) -> list[str]:
    """The rules (the position for a version without rules) behind a direction, as `deciding_issue_ids` names positions."""
    return list(dict.fromkeys(t.get("rule_id") or t["issue_id"] for t in trace if _decides(t, direction)))


def conflict_rule_ids(trace: list[dict]) -> list[str]:
    """The constraints that disagree, when the decision of this trace is a conflict (else none)."""
    if not trace or not str(trace[-1].get("reason", "")).startswith("conflict: "):
        return []
    return [t["rule_id"] for t in trace if t.get("level") == "constraint" and t["outcome"] in _LIVE]


def _decides(entry: dict, direction: str) -> bool:
    if "level" not in entry:
        return entry["outcome"] == "fired"
    return entry["outcome"] in _LIVE and entry["level"] != "default" and entry["result"] == direction


def rule_outcome(content: dict, rule: dict, item: Item, facts: list[dict], context: MeetingContext) -> str:
    """The outcome of one rule on one item (`no_entry` when the rule does not apply to it); what the rule tests run."""
    positions = {p["issue_id"]: p for p in content["positions"]}
    values = _Values(rule["kinds"][0], TEST_DIRECTOR, item, facts, context)
    entry = _rule_entry(rule, rule["kinds"][0], values, positions)
    return entry.outcome if entry else "no_entry"
