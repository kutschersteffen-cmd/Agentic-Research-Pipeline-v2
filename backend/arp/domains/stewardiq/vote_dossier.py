"""The analyst dossier of one ballot item (spec voting-rules-engine, slice 5): what the recommendation rests on, what is
open, what the company's earlier meeting and its peers show. Assembled from stored data, no model."""

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

import arp.domains.stewardiq.vote_context as vote_context
import arp.domains.stewardiq.vote_store as vote_store
from arp.db.postgres_models import (
    StwCompanyModel,
    StwEngagementModel,
    VoteDecisionModel,
    VoteDocumentModel,
    VoteItemModel,
    VoteMeetingModel,
    VoteNpxRowModel,
    VoteProviderRecommendationModel,
    VoteRecommendationModel,
)
from arp.stewardship import voting, voting_rules
from arp.stewardship.npx_load import SOURCE as FILING_SOURCE
from arp.stewardship.voting_rules_check import leaves

AGAINST = ("against", "withhold")
NOT_FROM_PROXY = (
    "analyst",
    "other document",
    "computed",
    "context",
)  # the basis of a used fact that is not from this year's proxy statement


def _used(entry: dict, rules: dict[str, dict], forms: dict[str, str | None]) -> bool:
    """Whether the entry rests on a fact other than a ballot, sector or proxy statement fact: from another document, computed
    from one, or read from engagement or ESG data. A value computed from this year's proxy statement alone is not."""
    basis, ids = entry.get("basis"), entry.get("fact_ids") or []
    if any(forms.get(i) not in (None, "DEF 14A") for i in ids):  # a fact from a 10-K, whatever the entry's basis says
        return True
    if basis == "computed":
        return not ids
    if basis in ("other document", "analyst"):  # a value a person typed in is no proxy statement fact either
        return True
    if basis != "context":
        return False
    rule = rules.get(entry.get("rule_id") or "") or {}
    keys = {leaf["fact"] for part in ("when", "fires_if", "unless") for leaf in leaves(rule.get(part))}
    return any(set(voting.CATALOGUE.get(k, {}).get("sources", ())) & {"esg", "engagement"} for k in keys)


def _confidence(entries: list[dict], opened: list[dict], rules: dict[str, dict], forms: dict[str, str | None]) -> str:
    if opened or any(e["outcome"] == "undisclosed" or e.get("basis") == "not disclosed" for e in entries):
        return "low"
    return "medium" if any(_used(e, rules, forms) for e in entries) else "high"


def _result(entry: dict) -> str | None:
    """What a fired entry says to do. The bundled draft (version 0) has no rules and no result: a fired check is against."""
    return entry.get("result") or ("against" if entry["outcome"] == "fired" and "level" not in entry else None)


def _missing_keys(entry: dict) -> list[str]:
    """The fact keys a `missing` entry lacks, from its reason (`key: no grounded fact; key: not known`)."""
    return [part.split(":")[0] for part in entry["reason"].split("; ")] if entry["outcome"] == "missing" else []


def _value(fact: dict) -> str | float | bool | None:
    return next((fact[c] for c in ("value_num", "value_bool", "value_text") if fact[c] is not None), None)


def _fact_rows(s: Session, facts: list[dict], ids: set[str]) -> list[dict]:
    titles = dict(
        s.execute(
            select(VoteDocumentModel.document_id, VoteDocumentModel.title).where(
                VoteDocumentModel.document_id.in_({f["document_id"] for f in facts if f["document_id"]})
            )
        ).all()
    )
    return [
        {"fact_id": f["fact_id"], "fact_key": f["fact_key"], "director_name": f["director_name"], "value": _value(f), "document_id": f["document_id"],
         "document": titles.get(f["document_id"]), "page": f["page"], "quote": f["quote"], "grounded": f["grounded"]}
        for f in facts if f["fact_id"] in ids
    ]  # fmt: skip


def _filed(s: Session, item_id: str) -> list[dict]:
    """The votes filed on an item, without the N-PX rows that were quarantined on import (as the comparison with filed votes leaves them out)."""
    quarantined = select(VoteNpxRowModel.decision_id).where(VoteNpxRowModel.status == "quarantined", VoteNpxRowModel.decision_id.is_not(None))
    q = select(VoteDecisionModel).where(VoteDecisionModel.item_id == item_id, VoteDecisionModel.decision_id.not_in(quarantined)).order_by(VoteDecisionModel.decision_id)
    return [
        {
            "vote": d.vote,
            "vote_label": d.vote_label,
            "source": d.source,
            "shares_voted": d.shares_voted,
            "against_management": d.against_management,
            "decided_by": d.decided_by,
        }
        for d in s.scalars(q)
    ]


def _providers(s: Session, item_id: str) -> list[dict]:
    """What each provider's recommendation file says about the item (accepted rows only); none without a file."""
    p = VoteProviderRecommendationModel
    q = select(p.provider, p.recommendation, p.file).where(p.item_id == item_id, p.status == "accepted").order_by(p.provider, p.file, p.line)
    return [{"provider": provider, "recommendation": recommendation, "file": file} for provider, recommendation, file in s.execute(q)]


def _versions(item: VoteItemModel, versions: list[int], content_of: Callable[[int], dict], facts: list[dict], context: voting_rules.MeetingContext) -> list[dict]:
    """The item under each of these guideline versions, evaluated now and stored nowhere: what the backtest and the evaluation run."""
    out = []
    for version in versions:
        content = content_of(version)
        result = voting_rules.evaluate_item(content, vote_store.item_text(item), facts, context)
        decided = next((t for t in result.evaluation.trace if t["outcome"] == "decided"), None)  # the bundled draft has none
        out.append({"version": version, "direction": result.evaluation.direction, "reason": decided["reason"] if decided else "",
                    "proposal": voting_rules.proposal(content, vote_store.item_text(item), facts, context), "trace": result.evaluation.trace})  # fmt: skip
    return out


def _previous_items(s: Session, meeting: VoteMeetingModel) -> list[tuple[VoteMeetingModel, VoteItemModel]]:
    """The items of the company's previous meeting date, in a fixed order (a demo pack holds the same meeting twice)."""
    mine = vote_context.own(VoteMeetingModel, meeting.company_id, meeting.company_uuid)
    if meeting.source != FILING_SOURCE:  # our own earlier meeting, not the index fund's
        mine = and_(mine, VoteMeetingModel.source != FILING_SOURCE)
    day = s.scalar(select(func.max(VoteMeetingModel.meeting_date)).where(mine, VoteMeetingModel.meeting_date < meeting.meeting_date))
    if day is None:
        return []
    q = (
        select(VoteMeetingModel, VoteItemModel)
        .join(VoteItemModel, VoteItemModel.meeting_id == VoteMeetingModel.meeting_id)
        .where(mine, VoteMeetingModel.meeting_date == day)
        .order_by(VoteMeetingModel.meeting_id, VoteItemModel.item_id)
    )
    return [(m, i) for m, i in s.execute(q)]


def _prior_year(
    s: Session, meeting: VoteMeetingModel, kind: str, director: str | None, facts: list[dict]
) -> dict | None:
    """The same kind of item (of the same director) at the company's previous meeting, with the votes filed on it; where the
    meeting is there twice, the one with votes."""
    if (meeting.company_id is None and meeting.company_uuid is None) or meeting.meeting_date is None:
        return None
    found = []
    for previous, other in _previous_items(s, meeting):
        other_kind, other_director = voting_rules.classify(other.description, list(other.categories or []), other.proponent)
        if other_kind == kind and (
            kind != "director_election" or (other_director or "").casefold() == (director or "").casefold()
        ):
            found.append((previous, other, _filed(s, other.item_id)))
    if not found:
        return None
    previous, other, votes = next((f for f in found if f[2]), found[0])
    support = [f["value_num"] for f in facts if f["fact_key"] == "prior_say_on_pay_support_pct" and f["grounded"]]  # oldest first
    return {"meeting_id": previous.meeting_id, "meeting_date": previous.meeting_date, "item_id": other.item_id, "description": other.description,
            "votes": votes, "support_pct": support[-1] if support and kind == "say_on_pay" else None}  # fmt: skip


def _engagement(s: Session, meeting: VoteMeetingModel, context: voting_rules.MeetingContext) -> dict:
    mine = vote_context.own(StwEngagementModel, meeting.company_id, meeting.company_uuid)
    rows = s.scalars(
        select(StwEngagementModel).where(mine, func.lower(StwEngagementModel.status).in_(vote_context.OPEN_ENGAGEMENT))
        .order_by(StwEngagementModel.started_at)
    ) if meeting.company_id or meeting.company_uuid else []  # fmt: skip
    issues = [
        {"engagement_id": e.engagement_id, "theme": e.theme, "status": e.status, "escalation_stage": e.escalation_stage}
        for e in rows
    ]
    return {"issues": issues, "missed_commitments": context.missed_commitments or 0}


def build(s: Session, item_id: str, content_of: Callable[[int], dict], versions: list[int] = ()) -> dict:
    """The dossier of an item; `content_of(version)` gives the guidelines of a version. What the recommendation rests on is
    read under the version that made it; `versions` are also evaluated read-only (a KeyError from `content_of` for an unknown
    one). vote_store.NotFound for an unknown item."""
    item = s.get(VoteItemModel, item_id)
    if item is None:
        raise vote_store.NotFound(f"Unknown item {item_id}")
    meeting = vote_store._meeting(s, item.meeting_id)
    company = s.get(StwCompanyModel, meeting.company_id) if meeting.company_id else None
    facts, context = vote_store._facts(s, meeting.meeting_id), vote_store.meeting_context(s, meeting)
    rec = s.scalar(select(VoteRecommendationModel).where(VoteRecommendationModel.item_id == item_id))
    kind, director = voting_rules.classify(item.description, list(item.categories or []), item.proponent)
    content = content_of(rec.policy_version) if rec else {}
    rules = {r["rule_id"]: r for r in content.get("rules", [])}
    trace = [t for t in (rec.trace if rec else []) if t["outcome"] != "decided"]
    live = [t for t in trace if t["outcome"] in ("fired", "undisclosed", "passed")]
    searched = vote_context.searched(s, meeting.meeting_id)
    opened = [
        {**t, "documents": list(dict.fromkeys(d for k in _missing_keys(t) for d in searched.get(k, [])))}
        for t in trace
        if t["outcome"] in ("missing", "not_checked") or (t["outcome"] == "fired" and _result(t) not in (*AGAINST, "for"))
    ]
    used = {i for t in live for i in t["fact_ids"]}
    forms = {f["fact_id"]: f.get("document_form") for f in facts}
    benchmarks = vote_store._benchmarks(
        s, meeting, company.sector if company else None, [f for f in facts if f["fact_id"] in used]
    )
    decision = next((t for t in (rec.trace if rec else []) if t["outcome"] == "decided"), None)
    return {
        "item_id": item_id, "meeting_id": meeting.meeting_id,
        "question": {"text": item.description, "kind": kind, "director_name": director, "company": company.name if company else meeting.issuer_name,
                     "meeting_date": meeting.meeting_date},  # fmt: skip
        "decision": {"direction": rec.policy_direction, "final_direction": rec.final_direction, "status": rec.status, "reason": decision["reason"] if decision else ""} if rec else None,
        "proposal": voting_rules.proposal(content, vote_store.item_text(item), facts, context) if rec else None,
        "confidence": _confidence(live, opened, rules, forms) if rec else None,
        "against": [t for t in live if t["outcome"] in ("fired", "undisclosed") and _result(t) in AGAINST],
        "for": [t for t in live if t["outcome"] == "passed" or (t["outcome"] == "fired" and _result(t) == "for")],
        "open": opened,
        "facts": _fact_rows(s, facts, used),
        "prior_year": _prior_year(s, meeting, kind, director, facts),
        "peers": [{"fact_key": next(f["fact_key"] for f in facts if f["fact_id"] == fid), **b} for fid, b in benchmarks.items()],
        "engagement": _engagement(s, meeting, context),
        "deadline": vote_store.meeting_dates(meeting)["ready_by"],
        "versions": _versions(item, list(dict.fromkeys(versions)), content_of, facts, context),
        "providers": _providers(s, item_id),
        "votes": _filed(s, item_id),
    }  # fmt: skip
