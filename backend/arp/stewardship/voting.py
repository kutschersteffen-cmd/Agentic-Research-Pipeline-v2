"""The voting-guidelines engine (spec stewardiq-stewardos, slice 1): sorts a ballot item into a kind, runs the twelve
automatic checks against grounded governance facts and returns a direction with the rule trace behind it.

Pure functions: facts, guideline positions and the escalation flag come in as arguments, nothing is read or written
here (`arp.domains.stewardiq.vote_store` does the reading). A recommendation only, no vote leaves the system."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from arp.stewardship.style import load

ROLES = ("board_chair", "nomination_committee_chair", "compensation_committee_chair", "audit_committee_member")
# Every fact key lives once in `data/vote_fact_catalogue.json` (spec voting-rules-engine); the tuples below are derived.
CATALOGUE: dict[str, dict] = {e["key"]: e for e in load("vote_fact_catalogue.json")}
_POSTED_BY_HAND = ("DEF 14A", "10-K", "8-K", "analyst")  # a key with none of these sources is computed or read from context


def _keys(level: str, *, period: bool) -> tuple[str, ...]:
    return tuple(k for k, e in CATALOGUE.items() if e["level"] == level and bool(e["period_field"]) == period
                 and any(s in _POSTED_BY_HAND for s in e["sources"]))  # fmt: skip


COMPANY_FACT_KEYS = _keys("company", period=False)
DIRECTOR_FACT_KEYS = _keys("director", period=False)
PERIOD_FACT_KEYS = _keys("company", period=True)  # company facts that need a fiscal period (amendment A5)
FACT_KEYS = COMPANY_FACT_KEYS + DIRECTOR_FACT_KEYS + PERIOD_FACT_KEYS
BOOL_FACT_KEYS = tuple(k for k in FACT_KEYS if CATALOGUE[k]["type"] == "bool")
TEXT_FACT_KEYS = tuple(k for k in FACT_KEYS if CATALOGUE[k]["type"] == "text")
ESCALATION_STAGES = ("vote_against_management", "file_or_cofile_resolution", "public_statement")
DIRECTIONS = ("for", "against", "abstain", "withhold")
PILOT_KINDS = ("director_election", "auditor_ratification")  # the only kinds with an automatic direction (A1)

# A position covers an item when its `vote_target` is the item's kind, or this extra target of the kind.
_ALSO_COVERS = {"say_on_pay": "remuneration_policy"}
_SOCIAL_CATEGORIES = ("human rights or human capital/workforce", "diversity, equity, and inclusion")


# --- Kind of an item ---------------------------------------------------------------------------------------------


def _proposal_kind(categories: list[str]) -> str:
    lowered = [c.strip().lower() for c in categories]
    if "environment or climate" in lowered:
        return "shareholder_proposal_environmental"
    return "shareholder_proposal_social" if any(c in _SOCIAL_CATEGORIES for c in lowered) else "shareholder_proposal_governance"


def _director_name(description: str) -> str | None:
    text = description.strip()
    if ":" in text:
        name = text.rsplit(":", 1)[1]
    elif years := list(re.finditer(r"\b\d{4}\b", text)):
        name = text[years[-1].end():]
    else:
        name = text
        for lead in (r"election of directors", r"re-elect", r"elect", r"director"):  # each at most once, in this order
            name = re.sub(rf"^{lead}\b", "", name.strip(), count=1, flags=re.I)
    name = re.sub(r"\s+as director\s*$", "", name.strip(), flags=re.I).strip()
    return name or None


_AUDITOR_NOT = ("statutory auditor", "corporate auditor", "sustainab")
_AUDITOR_STARTS = ("elect", "re-elect", "appoint", "reappoint", "re-appoint", "appointment of", "re-election of")


def _is_director_election(low: str, cats: list[str]) -> bool:
    text_rule = low.startswith(("elect", "re-elect", "director:")) and re.search(r"\bdirector", low) is not None
    return "director elections" in cats or text_rule


def _is_auditor_ratification(low: str) -> bool:
    if not ("auditor" in low or "accounting firm" in low) or any(w in low for w in _AUDITOR_NOT):
        return False
    return "ratif" in low or low.startswith(_AUDITOR_STARTS)


def classify(description: str | None, categories: list[str], proponent: str | None) -> tuple[str, str | None]:
    """(kind, director name) of a vote item; the first matching kind wins."""
    text = (description or "").strip()
    low = text.lower()
    cats = [c.strip().lower() for c in categories]
    if _is_director_election(low, cats):
        return "director_election", _director_name(text)
    if "section 14a say-on-pay votes" in cats or ("advisory vote" in low and "compensation" in low):
        return "say_on_pay", None
    if _is_auditor_ratification(low):
        return "auditor_ratification", None
    if ("issue" in low or "issuance" in low) and "shares" in low:
        return "share_issuance", None
    if (proponent or "").strip().lower() in ("shareholder", "security holder"):
        return _proposal_kind(categories), None
    return "other", None


# --- What the checks see ---------------------------------------------------------------------------------------


def _fmt(value: Any) -> str:
    return str(int(value)) if isinstance(value, float) and value == int(value) else str(value)


@dataclass(frozen=True)
class Outcome:
    issue_id: str
    outcome: str  # fired | passed | missing | skipped | not_checked | out_of_scope
    reason: str
    fact_ids: tuple[str, ...] = ()

    def as_dict(self) -> dict:
        return {"issue_id": self.issue_id, "outcome": self.outcome, "reason": self.reason, "fact_ids": list(self.fact_ids)}


class Context:
    """One item, its facts and the active parameters. `facts` come oldest first; the latest grounded fact of a key
    decides, ungrounded ones only show up in `fact_ids`."""

    def __init__(self, kind: str, director: str | None, facts: list[dict], parameters: dict[str, dict],
                 escalating: bool) -> None:  # fmt: skip
        self.kind, self.parameters, self.escalating = kind, parameters, escalating
        mine = (director or "").strip().casefold()
        self.facts = [
            f for f in facts
            if (f["director_name"] is None) or (kind == "director_election" and (f["director_name"] or "").strip().casefold() == mine)
        ]  # fmt: skip
        self.mine = bool(mine)

    def fact(self, key: str) -> dict | None:
        grounded = [f for f in self.facts if f["fact_key"] == key and f["grounded"]]
        tagged = [f for f in grounded if f.get("source") == "sec_tag"]  # a tag of the filing's own HTML beats what a model read
        return (tagged or grounded)[-1] if grounded else None

    def ids(self, *keys: str) -> tuple[str, ...]:
        return tuple(f["fact_id"] for f in self.facts if f["fact_key"] in keys)

    def number(self, key: str) -> float | None:
        fact = self.fact(key)
        return None if fact is None else fact["value_num"]

    def flag(self, key: str) -> bool:
        fact = self.fact(key)
        return bool(fact and fact["value_bool"])

    def roles(self) -> set[str] | None:
        fact = self.fact("roles")
        if fact is None:
            return None
        return {r.strip().lower() for r in (fact["value_text"] or "").split(",") if r.strip()}

    def limit(self, issue_id: str, name: str) -> Any:
        return self.parameters.get(issue_id, {}).get(name)


# A check returns None when it does not apply to the item, else an Outcome.
Check = Callable[[Context], "Outcome | None"]


def _measure(ctx: Context, issue_id: str, key: str, limit: Any, *, above: bool, extra: tuple[str, ...] = (),
             value: float | None = None, name: str | None = None) -> Outcome:  # fmt: skip
    """Compare the grounded value of `key` (or `value`, when the check computes it) with `limit`. `name`: what the reason calls the measure
    when it is not `key` (the dissent is computed from the support)."""
    ids = ctx.ids(key, *extra)
    if limit is None:
        return Outcome(issue_id, "skipped", "the parameter is null in the active guidelines", ids)
    number = ctx.number(key) if value is None else value
    if number is None:
        return Outcome(issue_id, "missing", f"{key}: no grounded fact", ids)
    fired = number > limit if above else number < limit
    word = ("above" if above else "below") if fired else ("within" if above else "at or above")
    return Outcome(issue_id, "fired" if fired else "passed", f"{name or key} {_fmt(number)} is {word} the limit {_fmt(limit)}", ids)


def _on_kind(kind: str, issue_id: str, key: str, limit_name: str, *, above: bool) -> Check:
    def check(ctx: Context) -> Outcome | None:
        if ctx.kind != kind:
            return None
        return _measure(ctx, issue_id, key, ctx.limit(issue_id, limit_name), above=above)

    return check


def _of_role(issue_id: str, role: str, run: Callable[[Context, str], Outcome | None]) -> Check:
    """A director check for one role: `missing` while the director's roles are unknown."""

    def check(ctx: Context) -> Outcome | None:
        if ctx.kind != "director_election":
            return None
        if (roles := ctx.roles()) is None:
            return Outcome(issue_id, "missing", "roles: no grounded fact", ctx.ids("roles"))
        return run(ctx, issue_id) if role in roles else None

    return check


def _independence(ctx: Context, issue_id: str) -> Outcome:
    name = "controlled_company_min_pct" if ctx.flag("controlled_company") else "min_independent_pct"
    return _measure(ctx, issue_id, "board_independence_pct", ctx.limit(issue_id, name), above=False, extra=("controlled_company",))


def _committee_independence(ctx: Context, issue_id: str) -> Outcome | None:
    if (independent := ctx.fact("independent")) is None:
        return Outcome(issue_id, "missing", "independent: no grounded fact", ctx.ids("independent"))
    if independent["value_bool"]:
        return None
    limit = ctx.limit(issue_id, "audit_min_independent_pct")
    return _measure(ctx, issue_id, "audit_committee_independence_pct", limit, above=False, extra=("independent",))


def _gender_diversity(ctx: Context, issue_id: str) -> Outcome:
    return _measure(ctx, issue_id, "women_on_board_pct", ctx.limit(issue_id, "min_underrepresented_gender_pct"), above=False)


def _responsiveness(ctx: Context, issue_id: str) -> Outcome:
    """Dissent of last year's say on pay: 100 minus the support it got."""
    prior = ctx.number("prior_say_on_pay_support_pct")
    dissent = None if prior is None else 100 - prior
    return _measure(ctx, issue_id, "prior_say_on_pay_support_pct", ctx.limit(issue_id, "dissent_threshold_pct"), above=True, value=dissent, name="prior_say_on_pay_dissent_pct")


def _fee_ratio(ctx: Context) -> Outcome | None:
    """Non-audit fees against audit fees (A5): from the two fee facts when both exist, each with its fiscal period;
    else the stored ratio fact."""
    issue_id = "audit.non_audit_fees"
    if ctx.kind != "auditor_ratification":
        return None
    audit, non_audit = ctx.fact("audit_fees"), ctx.fact("non_audit_fees")
    limit = ctx.limit(issue_id, "max_non_audit_to_audit_ratio")
    if audit is None or non_audit is None:
        return _measure(ctx, issue_id, "non_audit_to_audit_fee_ratio", limit, above=True)
    ids = ctx.ids("audit_fees", "non_audit_fees")
    if limit is None:
        return Outcome(issue_id, "skipped", "the parameter is null in the active guidelines", ids)
    if audit["value_num"] is None or audit["value_num"] <= 0:
        return Outcome(issue_id, "missing", "audit_fees must be above 0", ids)
    a_period, n_period = audit.get("fiscal_period"), non_audit.get("fiscal_period")
    if a_period != n_period:
        return Outcome(issue_id, "missing", f"Fee periods differ: audit_fees {a_period}, non_audit_fees {n_period}", ids)
    ratio = non_audit["value_num"] / audit["value_num"]
    return Outcome(issue_id, "fired" if ratio > limit else "passed", f"{round(ratio, 2)} from {a_period} fees", ids)


def _overboarding(ctx: Context) -> Outcome | None:
    if ctx.kind != "director_election":
        return None
    name = "max_mandates_executive" if ctx.flag("is_executive") else "max_mandates_non_executive"
    return _measure(ctx, "board.overboarding", "mandates", ctx.limit("board.overboarding", name), above=True, extra=("is_executive",))


def _escalation(ctx: Context, issue_id: str) -> Outcome:
    ids = ctx.ids("roles")
    if ctx.escalating:
        return Outcome(issue_id, "fired", "an open or stalled engagement is at a vote-against escalation stage", ids)
    return Outcome(issue_id, "passed", "no open engagement is at a vote-against escalation stage", ids)


def _default_management(ctx: Context) -> Outcome | None:
    return Outcome("general.default_management", "passed", "follows management") if ctx.kind == "other" else None


# The twelve checks, in trace order (spec "Checks").
CHECKS: tuple[tuple[str, Check], ...] = (
    ("board.independence", _of_role("board.independence", "nomination_committee_chair", _independence)),
    ("board.committee_independence", _of_role("board.committee_independence", "audit_committee_member", _committee_independence)),
    ("board.overboarding", _overboarding),
    ("board.attendance", _on_kind("director_election", "board.attendance", "attendance_pct", "min_attendance_pct", above=False)),
    ("board.gender_diversity", _of_role("board.gender_diversity", "nomination_committee_chair", _gender_diversity)),
    ("board.responsiveness", _of_role("board.responsiveness", "compensation_committee_chair", _responsiveness)),
    ("pay.quantum", _on_kind("say_on_pay", "pay.quantum", "ceo_pay_peer_percentile", "max_peer_percentile", above=True)),
    ("audit.non_audit_fees", _fee_ratio),
    ("audit.auditor_tenure", _on_kind("auditor_ratification", "audit.auditor_tenure", "auditor_tenure_years", "max_auditor_tenure_years", above=True)),
    ("capital.share_issuance", _on_kind("share_issuance", "capital.share_issuance", "issuance_without_preemption_pct", "max_without_preemption_pct", above=True)),
    ("stewardship.engagement_escalation", _of_role("stewardship.engagement_escalation", "board_chair", _escalation)),
    ("general.default_management", _default_management),
)  # fmt: skip
CHECK_IDS = tuple(i for i, _ in CHECKS)


# --- Evaluation ----------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Evaluation:
    direction: str  # for | against | abstain | withhold | refer
    trace: list[dict]


def _covers(ctx: Context, position: dict) -> bool:
    target = position["vote_target"]
    if ctx.kind == "director_election":
        return target in (ctx.roles() or ())
    return target in (ctx.kind, _ALSO_COVERS.get(ctx.kind))


def _run_checks(ctx: Context, by_id: dict[str, dict]) -> list[Outcome]:
    out = []
    for issue_id, check in CHECKS:
        if (result := check(ctx)) is None:
            continue
        if issue_id not in by_id:  # a guideline version without this position does not run its check
            result = Outcome(issue_id, "skipped", "the position is not in the active guidelines", result.fact_ids)
        out.append(result)
    return out


def _direction(outcomes: list[Outcome], covering: list[dict]) -> str:
    if any(o.outcome == "fired" for o in outcomes):
        return "against"
    if any(o.outcome == "missing" for o in outcomes) or any(p["action"] in ("case_by_case", "escalate") for p in covering):
        return "refer"
    return "for"


def evaluate(kind: str, director: str | None, facts: list[dict], positions: list[dict], escalating: bool) -> Evaluation:
    """The direction for one item. `facts` of the meeting come oldest first; `positions` are those of the active
    guideline version, in draft order. Only the pilot kinds get an automatic direction (A1); the checks of every
    other kind still run and stay in the trace, which then ends with `pilot.scope`."""
    by_id = {p["issue_id"]: p for p in positions}
    ctx = Context(kind, director, facts, {p["issue_id"]: p.get("parameters") or {} for p in positions}, escalating)
    outcomes = _run_checks(ctx, by_id)
    covering = [p for p in positions if _covers(ctx, p)]
    unchecked = [p for p in covering if p["issue_id"] not in CHECK_IDS]
    outcomes += [Outcome(p["issue_id"], "not_checked", "no automatic check for this position yet") for p in unchecked]
    direction = _direction(outcomes, covering)
    if kind not in PILOT_KINDS:
        direction = "refer"
        reason = "Only director elections and auditor ratification get an automatic direction"
        outcomes.append(Outcome("pilot.scope", "out_of_scope", reason))
    return Evaluation(direction, [o.as_dict() for o in outcomes])
