"""What a correction would change (spec proxy-desk, slice 1): every item of the researched meetings evaluated under the
active policy, once as it is and once as if the correction were applied. Nothing is stored.

Only corrections with one clear effect count: a yes/no fact that is missing or wrong, and a rule that does not fit."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field, replace

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from arp.db.postgres_models import StwCompanyModel, VoteGovernanceFactModel, VoteItemModel, VoteMeetingModel
from arp.domains.stewardiq.vote_builder import entries
from arp.domains.stewardiq.vote_reviews import MAX_MEETINGS
from arp.domains.stewardiq.vote_store import _facts, item_text, meeting_context
from arp.stewardship import voting, voting_rules
from arp.stewardship.voting_rules_check import is_number, param_value

MAX_CHANGES = 100
_NEVER = {"all": [{"fact": "contested_election", "op": "==", "value": True}, {"fact": "contested_election", "op": "==", "value": False}]}


@dataclass(frozen=True)
class Case:
    """One researched item with everything the engine reads about it."""

    item_id: str
    meeting_id: str
    description: str | None
    company_name: str | None
    item: voting_rules.Item
    facts: list[dict]
    context: voting_rules.MeetingContext
    criteria: dict[str, dict] = field(default_factory=lambda: voting.CATALOGUE)  # the catalogue and the own criteria

    def direction(self, content: dict, facts: list[dict] | None = None) -> str:
        return voting_rules.evaluate_item(content, self.item, self.facts if facts is None else facts, self.context).evaluation.direction


def researched_cases(s: Session) -> list[Case]:
    """The items of the newest researched meetings."""
    researched = select(VoteGovernanceFactModel.meeting_id).distinct()
    company = func.coalesce(StwCompanyModel.name, VoteMeetingModel.issuer_name)
    meetings = s.execute(select(VoteMeetingModel, company).outerjoin(StwCompanyModel, StwCompanyModel.company_id == VoteMeetingModel.company_id).where(VoteMeetingModel.meeting_id.in_(researched))
                         .order_by(VoteMeetingModel.meeting_date.desc().nulls_last(), VoteMeetingModel.meeting_id).limit(MAX_MEETINGS)).all()  # fmt: skip
    cases, known = [], entries(s)
    for meeting, name in meetings:
        facts, context = _facts(s, meeting.meeting_id), meeting_context(s, meeting)
        for item in s.scalars(select(VoteItemModel).where(VoteItemModel.meeting_id == meeting.meeting_id).order_by(VoteItemModel.item_id)):
            cases.append(Case(item.item_id, meeting.meeting_id, item.description, name, item_text(item), facts, context, known))
    return cases


# --- Applying a correction ---------------------------------------------------------------------------------------


def _with_missing_fact(case: Case, key: str, value: bool) -> list[dict]:
    """The item's facts plus this one, unless the item (its director, for a director fact) already has it."""
    kind, director = voting_rules.classify(case.item.description, list(case.item.categories), case.item.proponent)
    of = director if case.criteria[key]["level"] == "director" else None
    if case.criteria[key]["level"] == "director" and director is None:
        return case.facts
    if any(f["grounded"] and f["fact_key"] == key and (f["director_name"] or "").casefold() == (of or "").casefold() for f in case.facts):
        return case.facts
    added = {"fact_id": "correction", "fact_key": key, "director_name": of, "value_bool": value, "value_num": None, "value_text": None,
             "grounded": True, "fiscal_period": None, "document_form": None}  # fmt: skip
    return [*case.facts, added]


def _with_flipped_fact(case: Case, fact_id: str) -> list[dict]:
    return [{**f, "value_bool": not f["value_bool"], "grounded": True} if f["fact_id"] == fact_id else f for f in case.facts]


def _without_rule(content: dict, rule_id: str) -> dict:
    """The content with this rule applying to nothing; its position still counts as checked."""
    changed = copy.deepcopy(content)
    for rule in changed["rules"]:
        if rule["rule_id"] == rule_id:
            rule["when"] = _NEVER
    return changed


def _missing_value(content: dict, case: Case, key: str, wanted: str) -> bool | None:
    """The one value of a yes/no fact that gives the corrected direction; None when neither or both do."""
    fits = [v for v in (True, False) if case.direction(content, _with_missing_fact(case, key, v)) == wanted]
    return fits[0] if len(fits) == 1 else None


def _is_yes_no(case: Case, key: str) -> bool:
    return case.criteria.get(key, {}).get("type") == "bool"


def _applied(correction: dict, content: dict, cases: list[Case]) -> list[str] | None:
    """The direction of every case with the correction applied; None when its effect is not known."""
    cause = correction["cause"]
    own = next((c for c in cases if c.item_id == correction["item_id"]), None)
    if own is None:
        return None
    if cause == "rule_misfit" and any(r["rule_id"] == correction["rule_id"] for r in content.get("rules", [])):
        changed = _without_rule(content, correction["rule_id"])
        return [c.direction(changed) for c in cases]
    if cause == "fact_missing" and _is_yes_no(own, correction["fact_key"]):
        key = correction["fact_key"]
        value = _missing_value(content, own, key, correction["direction"])
        return None if value is None else [c.direction(content, _with_missing_fact(c, key, value)) for c in cases]
    if cause == "fact_wrong":
        fact = next((f for f in own.facts if f["fact_id"] == correction["fact_id"]), None)
        if fact is not None and _is_yes_no(own, fact["fact_key"]):
            return [c.direction(content, _with_flipped_fact(c, fact["fact_id"])) for c in cases]
    return None


def with_corrected_facts(corrections: list[dict], content: dict, cases: list[Case]) -> tuple[list[Case], int]:
    """The cases with every fact correction of a known effect applied, as `effects` applies one alone; and how many were left
    out because two give one missing fact opposite values."""
    by_item = {c.item_id: c for c in cases}
    flipped: set[str] = set()
    given: dict[str, list[bool]] = {}
    for correction in corrections:
        own, key = by_item.get(correction["item_id"]), correction["fact_key"]
        if own is None or not _is_yes_no(own, key):
            continue
        if correction["cause"] == "fact_wrong":
            flipped.add(correction["fact_id"])
        elif correction["cause"] == "fact_missing" and (value := _missing_value(content, own, key, correction["direction"])) is not None:
            given.setdefault(key, []).append(value)
    agreed = {key: values[0] for key, values in given.items() if len(set(values)) == 1}
    return [_corrected(c, flipped, agreed) for c in cases], sum(len(v) for k, v in given.items() if k not in agreed)


def _corrected(case: Case, flipped: set[str], given: dict[str, bool]) -> Case:
    for fact_id in flipped:
        case = replace(case, facts=_with_flipped_fact(case, fact_id))
    for key, value in given.items():
        case = replace(case, facts=_with_missing_fact(case, key, value))
    return case


def fitting_limits(correction: dict, content: dict, cases: list[Case]) -> dict:
    """The limit with which the rule of a correction no longer fires on its item, as `{issue_id: {parameter: value}}`. Only
    for a rule that is one `<` or `>` comparison of a number with a limit of its position; empty for any other rule, and when
    the limit of `content` fits already, so that one correction never undoes another."""
    rule = next((r for r in content.get("rules", []) if r["rule_id"] == correction["rule_id"]), None)
    own = next((c for c in cases if c.item_id == correction["item_id"]), None)
    test = (rule or {}).get("fires_if") or {}
    if own is None or test.get("op") not in ("<", ">") or not isinstance(test.get("value"), dict):
        return {}
    value = voting_rules.fact_value(content, own.item, own.facts, own.context, test["fact"])
    name = test["value"]["param"]
    _, limit = param_value(next(p["parameters"] for p in content["positions"] if p["issue_id"] == rule["issue_id"]), name)
    if not is_number(value) or not is_number(limit) or not (value < limit if test["op"] == "<" else value > limit):
        return {}
    return {rule["issue_id"]: {name: int(value) if value == int(value) else value}}


def effects(corrections: list[dict], content: dict, cases: list[Case]) -> list[dict]:
    """Per correction `would_change` (None: not known) and `changes`, at most `MAX_CHANGES`."""
    before = [c.direction(content) for c in cases] if corrections else []
    out = []
    for correction in corrections:
        after = _applied(correction, content, cases)
        changed = [] if after is None else [
            {"item_id": c.item_id, "meeting_id": c.meeting_id, "description": c.description, "company_name": c.company_name, "from": old, "to": new}
            for c, old, new in zip(cases, before, after, strict=True) if old != new
        ]  # fmt: skip
        out.append({"would_change": None if after is None else len(changed), "changes": changed[:MAX_CHANGES]})
    return out
