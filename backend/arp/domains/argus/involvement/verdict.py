"""The verdict on one activity: worked out in code from the stored evidence and the rules, whenever it is read."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from arp.domains.argus.involvement.level import judge
from arp.domains.argus.involvement.model import Block, Evidence, Fit, Item, Level
from arp.domains.argus.involvement.rules import Activity, VerdictRules

VerdictName = Literal["no_statement", "involved", "limited", "not_involved_stated", "not_involved_derived"]
_RANK: dict[Level | None, int] = {"low": 0, "medium": 1, "high": 2, None: 2}  # None: a denied block, which leaves no doubt


class Verdict(BaseModel):
    verdict: VerdictName
    confidence: Level | None = None
    reasons: list[str] = []  # for `limited`: each rule that was not met
    evidence_outdated: bool = False


def unexplained_pct(evidence: Evidence) -> float | None:
    """The share of group revenue no text explains, also the part no published segment shows; None when an amount is missing or
    in another currency."""
    group, rest = evidence.group_revenue, evidence.consolidation
    if group is None or group.value <= 0:
        return None
    segments = [b for b in evidence.blocks if b.kind == "segment"]
    others = [b for b in evidence.blocks if b.kind == "other"]
    if any(b.amount is None for b in [*segments, *others]):
        return None
    if any(a.unit != group.unit for a in [rest, *(b.amount for b in [*segments, *others])] if a):
        return None
    consolidation = rest.value if rest else 0
    without_text = {b.segment for b in segments if not b.text}
    unexplained = [consolidation, group.value - sum(b.amount.value for b in segments if b.amount) - consolidation,
                   *(b.amount.value for b in segments if b.amount and not b.text),
                   *(b.amount.value for b in others if b.amount and b.segment not in without_text)]
    return min(round(sum(map(abs, unexplained)) / group.value * 100, 9), 100.0)  # rounded: a sum of floats can miss 0


def judged_fits(evidence: Evidence, activity: Activity, rules: VerdictRules) -> list[tuple[Block, Fit, Level | None]]:
    """Each block with its fit after the signals, and the level of an `unlikely`. A denial a person rejected is none: the
    activity stays possible until somebody corrects the fit."""
    blocks = {b.id: b for b in evidence.blocks}
    out = []
    for fit in evidence.fits:
        if fit.activity == activity.id:
            answer, level = judge(fit, blocks[fit.block], activity, rules)
            rejections = [i.rejected_by for i in evidence.items if i.kind == "fit" and (i.block, i.activity) == (fit.block, fit.activity)]
            if answer == "denied" and rejections and all(rejections):
                answer = "possible"
            out.append((blocks[fit.block], fit.model_copy(update={"answer": answer}), level))
    return out


def _share(item: Item) -> float | None:
    return item.share_low_pct if item.share_high_pct is None else item.share_high_pct


def _signs(items: list[Item], rules: VerdictRules) -> list[str]:
    """The signs of involvement that are not enough for `involved`, but forbid `not_involved_*`."""
    below = [f"Revenue share {_share(i):.1f} %, limit {rules.involved_above_pct:g} %." for i in items if i.effect == "for"]
    still_open = sum(i.effect == "open" for i in items)
    return [*below, *([f"Open evidence items: {still_open}."] if still_open else [])]


def denial(evidence: Evidence, activity: Activity, rules: VerdictRules) -> tuple[bool, list[str]]:
    """Whether a denial by the company is enough, else why not; no reason: there is none. Rejected ones do not count."""
    denials = [i for i in evidence.items if i.activity == activity.id and not i.rejected_by and i.effect == "against"]
    if not denials:
        return False, []
    if not rules.accept_denial:
        return False, ["A denial by the company is not accepted."]
    years = [i.doc_year for i in denials if i.doc_year is not None]
    oldest = evidence.year - rules.denial_max_age_years
    if any(y >= oldest for y in years):
        return True, []
    missing = ["The year of the document with the denial is missing."] if len(years) < len(denials) else []
    return False, [*missing, *([f"The newest denial is from {max(years)}, oldest accepted year {oldest}."] if years else [])]


def _derivation(evidence: Evidence, activity: Activity, rules: VerdictRules) -> tuple[Level, list[str]]:
    """The lowest level of the blocks, and each rule that forbids the derivation."""
    reasons = []
    share = unexplained_pct(evidence)
    if share is None or share > rules.max_unexplained_pct:
        reasons.append(f"Unexplained revenue {'not known' if share is None else f'{share:.1f} %'}, limit {rules.max_unexplained_pct:g} %.")
    checked = [(b, f, level) for b, f, level in judged_fits(evidence, activity, rules)
               if (b.kind == "segment" and b.text) or (b.kind == "profile" and rules.use_profile)]
    if not checked:
        reasons.append("No text to judge.")
    for block, fit, level in checked:
        name = f"Segment {block.segment}" if block.kind == "segment" else "Company profile"
        if fit.answer not in ("unlikely", "denied"):
            reasons.append(f"{name}: {fit.answer}.")
        elif _RANK[level] < _RANK[rules.min_confidence]:
            reasons.append(f"{name}: confidence {level}, minimum {rules.min_confidence}.")
    if rules.require_search and not any(s.activity == activity.id and s.search_complete for s in evidence.searches):
        reasons.append("The search is not complete.")
    return min((level or "high" for _, _, level in checked), key=_RANK.__getitem__, default="high"), reasons


def _to_settle(evidence: Evidence, activity: Activity, outdated: bool) -> list[str]:
    """What a person has to do before `not_involved_*` can stand."""
    dropped = [f"A corrected answer \"{d.answer}\" for {d.segment or 'the company profile'} was dropped. Set the fit again."
               for d in evidence.dropped_corrections if d.activity == activity.id and d.answer in ("stated", "possible")]
    return [*dropped, *(["The definition or the search words changed. Collect the evidence again."] if outdated else [])]


def verdict_of(evidence: Evidence | None, activity: Activity, rules: VerdictRules) -> Verdict:
    """The first line of the spec's verdict table that applies. Rejected items do not count."""
    items = [i for i in evidence.items if i.activity == activity.id and not i.rejected_by] if evidence else []
    collected_with = evidence.activity_hashes.get(activity.id) if evidence else None
    if evidence is None or (collected_with is None and not items):
        return Verdict(verdict="no_statement")
    outdated = collected_with is not None and collected_with != activity.content_hash
    shares = [_share(i) for i in items if i.effect == "for"]
    if any(s is None or s > rules.involved_above_pct for s in shares):
        return Verdict(verdict="involved", evidence_outdated=outdated)
    if signs := _signs(items, rules):
        return Verdict(verdict="limited", reasons=signs, evidence_outdated=outdated)
    stated, not_stated = denial(evidence, activity, rules)
    level, not_derived = _derivation(evidence, activity, rules)
    to_settle = _to_settle(evidence, activity, outdated)
    if not stated and not_derived:
        return Verdict(verdict="limited", reasons=[*not_stated, *not_derived, *to_settle], evidence_outdated=outdated)
    if to_settle:
        return Verdict(verdict="limited", reasons=to_settle, evidence_outdated=outdated)
    return Verdict(verdict="not_involved_stated") if stated else Verdict(verdict="not_involved_derived", confidence=level)
