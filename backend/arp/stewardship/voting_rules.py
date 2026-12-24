"""The rules engine of the voting guidelines (spec voting-rules-engine, slice 1): rules as data inside a guideline
version, run on one ballot item with its grounded facts, giving a direction and the rule trace behind it.

Pure functions: facts, the version's content and what the database knows about the meeting come in as arguments, nothing
is read or written here (`arp.domains.stewardiq.vote_store` does the reading). A version whose content has no `rules` key
runs today's `arp.stewardship.voting.evaluate`, unchanged. A recommendation only, no vote leaves the system.

"For" is never a fallback: it comes from a rule that fired, and only when every required position that covers the item
was checked. A missing fact sends the item to an analyst."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any

from arp.stewardship import voting
from arp.stewardship.style import load
from arp.stewardship.voting_kinds import classify, covers
from arp.stewardship.voting_rules_check import EU_MEMBERS, check, criteria_of, is_number, param_value

__all__ = ["Item", "MeetingContext", "Result", "check", "classify", "deciding_issue_ids", "evaluate_item", "rule_entry", "starter", "unplaced"]

_BASIS = ("proxy statement", "other document", "analyst", "computed", "context", "not disclosed")  # the later, the weaker
_LIVE = ("fired", "undisclosed")
_ORDER_WORDS = {"<": ("below", "at or above"), "<=": ("at or below", "above"), ">": ("above", "within"), ">=": ("at or above", "below")}
_UNKNOWNS = ("roles", "market", "sector")
TEST_DIRECTOR = "Test Director"  # the director whose facts a rule test gives
MIN_PEERS = 5  # sector peers needed for `ceo_pay_peer_percentile`
TENURE_LIMIT = "max_tenure_for_independence_years"  # the position parameter that ends a director's independence,
TENURE_LIMIT_POSITIONS = ("board.independence", "board.tenure_refreshment")  # in the first of these positions that has it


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
    # Slice 4: what the database knows beyond the facts. None means "not known" (the fact is missing).
    peer_pay: dict[str, tuple[float, ...]] = field(default_factory=dict)  # fiscal period -> CEO pay of the sector peers
    nominees: tuple[str, ...] = ()  # the directors up for election at this meeting
    missed_commitments: int | None = None
    months_without_progress: int | None = None
    esg: dict[str, bool] = field(default_factory=dict)  # fact key -> published value, for the keys that have one
    not_found: frozenset[tuple[str, str | None]] = (
        frozenset()
    )  # (fact key, director or None) a search read every source for and did not find
    # Spec proxy-desk-rules-builder: the committees the proxy statement names (name, topics, chair, members, page, quote), the years in a
    # row our own votes went against management under one guideline, and pay growth minus shareholder return in points.
    committees: tuple[dict, ...] = ()
    years_against: int | None = None
    pay_tsr_gap_pts: float | None = None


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
    formula: str | None = None  # the sum behind a computed value, in numbers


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

    def __init__(self, kind: str, director: str | None, item: Item, facts: list[dict], context: MeetingContext,
                 tenure_limit: float | None = None, criteria: dict[str, dict] | None = None) -> None:  # fmt: skip
        self.facts = voting.Context(kind, director, facts, {}, context.escalating)
        self.item, self.context, self.all_facts, self.tenure_limit, self.director = item, context, facts, tenure_limit, director
        self.entries = criteria or voting.CATALOGUE  # the catalogue and the own criteria of the version

    def roles(self) -> set[str] | None:
        return self.facts.roles()

    def not_found(self, key: str) -> bool:
        """Whether a search read every source for this fact (of this director, for a director fact) and did not find it."""
        mine = (self.director or "").strip().casefold()
        return any(k == key and (d is None or d.casefold() == mine) for k, d in self.context.not_found)

    def get(self, key: str) -> Got:
        entry = self.entries[key]
        if entry.get("source") == "calculated" and self.facts.fact(key) is None:  # only a test stores one: it stands in for the calculation
            return self._calculated(entry)
        if key == "item_text":
            return Got(self.item.description or "")
        if key == "contested_election":
            return Got(self.context.contested)
        if key == "engagement_escalating":
            return Got(self.context.escalating)
        if key == "non_audit_to_audit_fee_ratio":
            return self._fee_ratio()
        if key == "board_independence_pct" and self.tenure_limit is not None and (computed := self._board_independence()).value is not None:
            # A tenure limit can only lower the share: the stated one counts long-serving directors as independent. The computed one covers
            # only the directors on this ballot, the stated one the whole board (a staggered board elects some seats). The lower one counts.
            stored = self._stored(key)
            return stored if stored.value is not None and stored.value < computed.value else computed
        if self.facts.fact(key) is not None:  # a grounded fact beats a derived value
            return self._stored(key)
        if key == "board_tenure_years":
            return self._tenure()
        if (computed := self._derived(key)) is not None:
            return computed
        if entry.get("sources") == ["esg"]:
            return self._esg(key)
        return self._sector(entry) if "true_for" in entry else self._stored(key)

    def _derived(self, key: str) -> Got | None:
        """A value computed from other facts or from what the database knows; None when `key` has no such rule."""
        context = self.context
        if key == "prior_say_on_pay_dissent_pct":
            return self._dissent()
        if key in _FORMULAS:
            return getattr(self, _FORMULAS[key])()
        if key == "missed_commitments":
            return Got(context.missed_commitments, (), "context")
        if key == "months_without_progress":
            return Got(context.months_without_progress, (), "context")
        if key == "repeat_years_against":
            return Got(context.years_against, (), "context")
        if key == "pay_tsr_gap_pts":
            return Got(context.pay_tsr_gap_pts, (), "context")
        if key == "is_executive":
            return self._executive()
        return None

    def _executive(self) -> Got | None:
        """An independent director holds no executive role; for any other director nothing is derived."""
        independent = self._stored("independent")
        if independent.value is not True:
            return None
        return Got(False, independent.ids, "computed", "an independent director holds no executive role")

    def _calculated(self, entry: dict) -> Got:
        """An own criterion calculated from two number criteria; missing when a part is missing or the divisor is 0."""
        a, b = self.get(entry["a"]), self.get(entry["b"])
        ids = _unique((a.ids, b.ids))
        if a.value is None or b.value is None or (entry["op"] == "/" and b.value == 0):
            return Got(None, ids)
        value = {"+": a.value + b.value, "-": a.value - b.value, "*": a.value * b.value, "/": a.value / b.value if b.value else 0}[entry["op"]]
        return Got(value, ids, "computed", f"{_show(a.value)} {entry['op']} {_show(b.value)} = {_show(value)}")

    def _esg(self, key: str) -> Got:
        value = self.context.esg.get(key)
        return Got(value, (), None if value is None else "context")

    def _stored(self, key: str) -> Got:
        fact, ids = self.facts.fact(key), self.facts.ids(key)
        if fact is None:
            return Got(None, ids)
        column = {"bool": "value_bool", "text": "value_text"}.get(self.entries[key]["type"], "value_num")
        other = fact.get("document_form") not in (None, "DEF 14A")  # a 10-K found by a search for missing facts
        basis = "analyst" if fact.get("source") == "analyst" else "other document" if other else "proxy statement"
        return Got(fact[column], ids, basis)

    def _dissent(self) -> Got:
        support = self._stored("prior_say_on_pay_support_pct")
        return Got(None if support.value is None else 100 - support.value, support.ids, "computed")

    def _tenure(self) -> Got:
        since, day = self._stored("director_since_year"), self.context.meeting_date
        if since.value is None or day is None or not 1900 <= since.value <= day.year:  # "7" read as a year is no year
            return Got(None, since.ids, "computed")
        return Got(day.year - since.value, since.ids, "computed")

    @staticmethod
    def _years_in_office(mine: list[dict], day: date | None) -> float | None:
        """The years a director has served by the meeting, from the newest start year of `mine`; None when it is missing or no year."""
        since = [f["value_num"] for f in mine if f["fact_key"] == "director_since_year" and f["value_num"] is not None]
        if not since or day is None or not 1900 <= since[-1] <= day.year:
            return None
        return day.year - since[-1]

    def _numbers(self, *keys: str) -> tuple[list[float], tuple[str, ...]] | None:
        """The values of these company facts and their fact ids, or None when one of them is missing."""
        facts = [self.facts.fact(k) for k in keys]
        if any(f is None or f["value_num"] is None for f in facts):
            return None
        return [f["value_num"] for f in facts], self.facts.ids(*keys)  # type: ignore[index]

    def _same_period(self, *keys: str) -> bool:
        return len({(self.facts.fact(k) or {}).get("fiscal_period") for k in keys}) == 1

    def _plan_dilution(self) -> Got:
        got = self._numbers("plan_new_shares", "plan_available_shares", "awards_outstanding", "shares_outstanding")
        if got is None or got[0][3] <= 0:
            return Got(None, got[1] if got else ())
        (new, available, awards, shares), ids = got
        value = (new + available + awards) / shares * 100
        return Got(
            value,
            ids,
            "computed",
            f"({_show(new)} + {_show(available)} + {_show(awards)}) / {_show(shares)} × 100 = {_show(value)}",
        )

    def _tsr_gap(self) -> Got:
        got = self._numbers("tsr_company_value", "tsr_peer_value")
        if got is None or not self._same_period("tsr_company_value", "tsr_peer_value") or got[0][1] <= 0:
            return Got(None, got[1] if got else ())
        (company, peers), ids = got
        value = (company - peers) / peers * 100
        return Got(value, ids, "computed", f"({_show(company)} - {_show(peers)}) / {_show(peers)} × 100 = {_show(value)}")

    def _pay_percentile(self) -> Got:
        pay = self.facts.fact("ceo_total_pay")
        if pay is None or pay["value_num"] is None:
            return Got(None)
        ids, peers = self.facts.ids("ceo_total_pay"), self.context.peer_pay.get(pay.get("fiscal_period") or "", ())
        if len(peers) < MIN_PEERS:
            return Got(None, ids)
        lower = sum(p < pay["value_num"] for p in peers)
        value = round(lower / len(peers) * 100)
        return Got(value, ids, "computed", f"{lower} of {len(peers)} sector peers earn less, × 100 = {value}")

    def _board_independence(self) -> Got:
        names = list(dict.fromkeys(n.strip() for n in self.context.nominees if n and n.strip()))
        if not names:
            return Got(None)
        ids: list[str] = []
        independent = untested = 0
        for name in names:
            mine = [
                f for f in self.all_facts if f["grounded"] and (f["director_name"] or "").strip().casefold() == name.casefold()
            ]
            flag = [f for f in mine if f["fact_key"] == "independent"]
            if not flag:
                return Got(None, tuple(ids))
            ids += [f["fact_id"] for f in mine if f["fact_key"] in ("independent", "director_since_year")]
            years = self._years_in_office(mine, self.context.meeting_date)
            untested += self.tenure_limit is not None and years is None
            independent += bool(flag[-1]["value_bool"]) and not (self.tenure_limit is not None and years is not None and years > self.tenure_limit)
        value = independent / len(names) * 100
        formula = f"{independent} of {len(names)} nominees independent × 100 = {_show(value)}"
        if untested:
            formula += f"; {untested} without a usable start year, not tested against the tenure limit"
        return Got(value, tuple(ids), "computed", formula)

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
        ratio = other["value_num"] / audit["value_num"]
        return Got(ratio, ids, "computed", f"{_show(other['value_num'])} / {_show(audit['value_num'])} = {_show(ratio)}")


_FORMULAS = {"plan_dilution_pct": "_plan_dilution", "tsr_gap_pct": "_tsr_gap", "ceo_pay_peer_percentile": "_pay_percentile",
             "board_independence_pct": "_board_independence"}  # fmt: skip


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


def _compare_facts(leaf: dict, got: Got, other: Got, other_key: str, base: dict) -> _Eval:
    """A condition that compares a fact with another one; a missing side is a missing fact."""
    key, op = leaf["fact"], leaf["op"]
    base = {"ids": _unique((base["ids"], other.ids)), "basis": _unique((base["basis"], (other.basis,) if other.basis else ()))}
    if missing := tuple(k for k, g in ((key, got), (other_key, other)) if g.value is None):
        return _Eval(None, missing=missing, **base)
    truth = _compare(op, got.value, other.value)
    reason = f"{_reason(key, op, got.value, other.value, truth)} ({other_key})"
    return _Eval(truth, leaf=(_show(got.value), _show(other.value), reason), **base)


def _leaf(leaf: dict, values: _Values, parameters: dict) -> _Eval:
    key, op = leaf["fact"], leaf["op"]
    got = values.get(key)
    base = {"ids": got.ids, "basis": (got.basis,) if got.basis else ()}
    spec = leaf.get("value")
    if isinstance(spec, dict) and "fact" in spec:
        return _compare_facts(leaf, got, values.get(spec["fact"]), spec["fact"], base)
    limit, skipped = _limit(spec, parameters)
    if skipped or (op in _ORDER_WORDS and not is_number(limit)):
        return _Eval(None, skipped=True, **base)
    if op == "is_not_true":
        return _Eval(got.value is not True, leaf=(_show(got.value), None, f"{key} is {_show(got.value) or 'not stated'}"), **base)
    if got.value is None:
        return _Eval(None, missing=(key,), **base)
    truth = _compare(op, got.value, limit)
    reason = _reason(key, op, got.value, limit, truth) + (f" ({got.formula})" if got.formula else "")
    return _Eval(truth, leaf=(_show(got.value), _show(limit), reason), **base)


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
    responsible: dict | None = None  # who the rule holds accountable: topic, committee, persons, page, quote, fallback

    def as_dict(self) -> dict:
        out = {"issue_id": self.issue_id, "outcome": self.outcome, "reason": self.reason, "fact_ids": list(self.fact_ids),
               "rule_id": self.rule_id, "level": self.level, "result": self.result, "value": self.value, "limit": self.limit,
               "basis": self.basis, "rationale": self.rationale}  # fmt: skip
        return {**out, "responsible": self.responsible} if self.responsible else out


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


# --- Who a rule holds accountable -------------------------------------------------------------------------------


def _name(text: str | None) -> str:
    """A person's name as compared: trimmed, white space collapsed, without regard to case."""
    return " ".join((text or "").split()).casefold()


@dataclass(frozen=True)
class _Placement:
    """Where a rule with `responsible` stands in a meeting: the directors it runs on, or why it stands on no item."""

    targets: tuple[str, ...]
    info: dict  # the `responsible` of the trace entry
    refer_reason: str | None = None  # set when the rule's result moves to `refer`
    nowhere: tuple[str, str] | None = None  # (kind, reason) of the unplaced finding when no item carries the rule


def _holder(role: str, context: MeetingContext, facts: list[dict]) -> str | None:
    """The director up for election with this role, by the roles of their facts; None when nobody is known to hold it."""
    for name in dict.fromkeys(context.nominees):
        roles = voting.Context("director_election", name, facts, {}, False).roles()
        if roles and role in roles:
            return name
    return None


def _place(rule: dict, context: MeetingContext, facts: list[dict]) -> _Placement:
    spec = rule["responsible"]
    topic, everyone = spec["topic"], spec.get("members", "chair") == "all"
    committees = [c for c in context.committees if topic in (c.get("topics") or ())]
    persons = list(dict.fromkeys(p for c in committees for p in (c["chair"], *((c.get("members") or ()) if everyone else ())) if p))
    info = {"topic": topic, "committee": ", ".join(c["name"] for c in committees) or None, "persons": persons,
            "page": next((c.get("page") for c in committees if c.get("page") is not None), None),
            "quote": next((c.get("quote") for c in committees if c.get("quote")), None), "fallback": None}  # fmt: skip
    up_names = {_name(n): n for n in context.nominees}
    if up := [up_names[_name(p)] for p in persons if _name(p) in up_names]:
        return _Placement(tuple(up), info)
    names = ", ".join(persons)
    if committees:
        choice, why = spec.get("if_not_up", "nomination_committee_chair"), f"{names} not up for election"
    else:
        choice, why = spec.get("if_unknown", "refer"), f"no committee is named for {topic}"
    if choice == "next_election":
        return _Placement((), info, nowhere=("next_election", f"Kept for the next election of {names}"))
    role = "board_chair" if choice == "refer" else choice
    holder = _holder(role, context, facts)
    if holder is None and role != "board_chair":  # the role is not known, or its holder is not up: the board chair takes its place
        role, holder = "board_chair", _holder("board_chair", context, facts)
    if holder is None:
        return _Placement((), info, nowhere=("no_item", "No ballot item carries this finding"))
    return _Placement((holder,), {**info, "fallback": role}, why if choice == "refer" else None)


def _stands(rule: dict, values: _Values) -> _Placement | None:
    """The placement of a rule with `responsible` when it runs on the director of this item, else None."""
    placement = _place(rule, values.context, values.all_facts)
    return placement if _name(values.director) in {_name(t) for t in placement.targets} else None


# --- One rule, continued ---------------------------------------------------------------------------------------


def _rule_entry(rule: dict, kind: str, values: _Values, positions: dict[str, dict], *, anywhere: bool = False) -> Entry | None:
    """The trace entry of a rule on this item; None when the rule does not apply to its kind, role, market, sector or date, or
    when it holds somebody else responsible. `anywhere` runs a rule with `responsible` on no director (for unplaced findings)."""
    if kind not in rule["kinds"] or not _in_period(rule, values.context.meeting_date):
        return None
    applies, unknown = _scope(rule, values)
    if not applies:
        return None
    head = {"issue_id": rule["issue_id"], "rule_id": rule["rule_id"], "level": rule["level"], "rationale": rule.get("rationale"),
            "overrides": tuple(rule.get("overrides") or ())}  # fmt: skip
    if rule.get("enabled", True) is False:
        return Entry(outcome="switched_off", reason="switched off in this policy", **head)
    placed = None
    if rule.get("responsible") and not anywhere and (placed := _stands(rule, values)) is None:
        return None
    parameters = positions[rule["issue_id"]].get("parameters") or {}
    when = _eval(rule["when"], values, parameters) if rule.get("when") else _ALWAYS
    fires = _eval(rule["fires_if"], values, parameters) if rule.get("fires_if") else _ALWAYS
    base = {**head, "fact_ids": _unique((when.ids, fires.ids)), "basis": _basis(_unique((when.basis, fires.basis))),
            "responsible": placed.info if placed else None}  # fmt: skip
    if when.truth is False and not when.skipped:
        return Entry(outcome="not_applicable", reason=when.leaf[2], **base)
    if when.skipped or fires.skipped:
        return Entry(outcome="skipped", reason="the parameter is null in the active guidelines", **base)
    missing = (*unknown, *(when.missing if when.truth is None else ()), *(fires.missing if fires.truth is None else ()))
    if missing:
        if not unknown and rule.get("on_missing", "refer") != "refer" and all(values.not_found(k) for k in missing):
            return _undisclosed(rule, missing, base)
        return Entry(outcome="missing", reason="; ".join(_missing_text(k) for k in missing), missing=missing, **base)
    value, limit, reason = fires.leaf
    if fires.truth and rule.get("unless"):
        unless = _eval(rule["unless"], values, parameters)
        base = {**base, "fact_ids": _unique((when.ids, fires.ids, unless.ids)), "basis": _basis(_unique((when.basis, fires.basis, unless.basis)))}
        if unless.skipped:
            return Entry(outcome="skipped", reason="the parameter is null in the active guidelines", **base)
        if unless.truth is None:
            return Entry(outcome="missing", reason="; ".join(_missing_text(k) for k in unless.missing), missing=unless.missing, **base)
        if unless.truth:
            return Entry(outcome="excepted", reason=f"{reason}, but {unless.leaf[2]}", value=value, limit=limit, **base)
    if fires.truth and placed and placed.refer_reason:
        return Entry(outcome="fired", reason=placed.refer_reason, result="refer", value=value, limit=limit, **base)
    outcome = "fired" if fires.truth else "passed"
    return Entry(outcome=outcome, reason=reason, result=rule.get("result") if fires.truth else None, value=value, limit=limit, **base)


def _undisclosed(rule: dict, missing: tuple[str, ...], base: dict) -> Entry:
    """A rule whose facts a search did not find anywhere: `on_missing` says whether that counts against or as passed."""
    said = f"not disclosed: {', '.join(missing)}"
    base = {**base, "basis": "not disclosed"}
    if rule["on_missing"] == "against":
        return Entry(outcome="undisclosed", reason=said, result="against", missing=missing, **base)
    return Entry(outcome="passed", reason=f"{said}; counts as passed", missing=missing, **base)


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


def _not_checked(positions: list[dict], entries: list[Entry], kind: str, roles: set[str] | None, rules: list[dict]) -> list[Entry]:
    """The positions that cover this item and that no house or default rule has an entry for. A position with a rule for a
    responsible person counts as checked on the items where that rule does not stand."""
    checked = {e.issue_id for e in entries if e.level in ("house", "default")} | {r["issue_id"] for r in rules if r.get("responsible")}
    return [Entry(p["issue_id"], "not_checked", "no rule checks this position") for p in positions
            if p["issue_id"] not in checked and covers(p["vote_target"], kind, roles)]  # fmt: skip


def tenure_limit(positions: dict[str, dict]) -> float | None:
    """The years after which a director no longer counts as independent in the computed board independence, if the version sets one."""
    for issue_id in TENURE_LIMIT_POSITIONS:
        limit = ((positions.get(issue_id) or {}).get("parameters") or {}).get(TENURE_LIMIT)
        if is_number(limit):
            return limit
    return None


def _rule_entries(content: dict, kind: str, values: _Values) -> list[Entry]:
    positions = {p["issue_id"]: p for p in content["positions"]}
    return _lift([e for rule in content["rules"] if (e := _rule_entry(rule, kind, values, positions)) is not None])


def _evaluate(content: dict, kind: str, values: _Values) -> voting.Evaluation:
    positions = {p["issue_id"]: p for p in content["positions"]}
    entries = _rule_entries(content, kind, values)
    unchecked = _not_checked(content["positions"], entries, kind, values.roles(), content["rules"])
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
    kind, director, values = _values_of(content, item, facts, context)
    return Result(kind, director, _evaluate(content, kind, values))


def _values_of(content: dict, item: Item, facts: list[dict], context: MeetingContext) -> tuple[str, str | None, _Values]:
    kind, director = classify(item.description, list(item.categories), item.proponent)
    limit = tenure_limit({p["issue_id"]: p for p in content["positions"]})
    return kind, director, _Values(kind, director, item, facts, context, limit, criteria_of(content))


def fact_value(content: dict, item: Item, facts: list[dict], context: MeetingContext, key: str) -> Any:
    """The value the rules of this version compare for the item, stored or computed; None when it is missing."""
    return _values_of(content, item, facts, context)[2].get(key).value


def missing_facts(content: dict, item: Item, facts: list[dict], context: MeetingContext) -> list[tuple[str, str | None]]:
    """(fact key, director) of every fact a rule of this item lacks, also where an earlier search found it nowhere: what a
    search for missing facts looks for. Empty for a version without rules."""
    if "rules" not in content:
        return []
    kind, director, values = _values_of(content, item, facts, context)
    known = values.entries
    keys = _unique(_parts(k, known) for e in _rule_entries(content, kind, values) for k in e.missing)
    return [(k, director if known.get(k, {}).get("level") == "director" else None) for k in keys if k not in ("market", "sector")]


def _parts(key: str, known: dict[str, dict]) -> tuple[str, ...]:
    """The keys a search can look for to give `key`: a calculated criterion is looked for by its two parts."""
    entry = known.get(key, {})
    return (entry["a"], entry["b"]) if entry.get("source") == "calculated" else (key,)


def rule_entry(content: dict, item: Item, facts: list[dict], context: MeetingContext, rule_id: str) -> Entry | None:
    """What one rule gives on one item; None when it does not apply to the item. For trying a rule."""
    kind, _director, values = _values_of(content, item, facts, context)
    return next((e for e in _rule_entries(content, kind, values) if e.rule_id == rule_id), None)


def unplaced(content: dict, facts: list[dict], context: MeetingContext) -> list[dict]:
    """The findings of rules for a responsible person that stand on no item of the meeting: the rule's conditions are true or lack a
    fact, and the person is not up (`next_election`) or nobody can be held in their place (`no_item`)."""
    positions = {p["issue_id"]: p for p in content["positions"]}
    values = _Values("director_election", None, Item(None), facts, context, tenure_limit(positions), criteria_of(content))
    out = []
    for rule in content.get("rules") or []:
        if not rule.get("responsible") or rule.get("enabled", True) is False:
            continue
        placement = _place(rule, context, facts)
        entry = _rule_entry(rule, "director_election", values, positions, anywhere=True) if placement.nowhere else None
        if entry is not None and entry.outcome in ("fired", "undisclosed", "missing"):
            kind, reason = placement.nowhere
            out.append({"rule_id": rule["rule_id"], "kind": kind, "missing": list(entry.missing), "reason": reason, "persons": placement.info["persons"]})
    return out


def proposal(content: dict, item: Item, facts: list[dict], context: MeetingContext) -> str | None:
    """The direction the item would get if the missing entries were left out and no position had to be checked: what an analyst
    can start from. None for a merger, a contested election, a version without rules and an item with no default rule."""
    if "rules" not in content:
        return None
    kind, director = classify(item.description, list(item.categories), item.proponent)
    if kind == "merger_acquisition" or (kind == "director_election" and context.contested):
        return None
    values = _Values(kind, director, item, facts, context, tenure_limit({p["issue_id"]: p for p in content["positions"]}), criteria_of(content))
    entries = [e for e in _rule_entries(content, kind, values) if e.outcome != "missing"]
    return _direction(entries, [], kind)[0] if any(e.level == "default" for e in entries) else None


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
    values = _Values(rule["kinds"][0], TEST_DIRECTOR, item, facts, context, tenure_limit(positions), criteria_of(content))
    entry = _rule_entry(rule, rule["kinds"][0], values, positions)
    return entry.outcome if entry else "no_entry"
