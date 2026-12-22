"""The analyst dossier of one ballot item (spec voting-rules-engine, slice 5): what the recommendation rests on, what is
open, what the company's earlier meeting and its peers show. Assembled from stored data, no model."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.postgres_models import (
    StwCompanyModel,
    StwEngagementModel,
    VoteDecisionModel,
    VoteDocumentModel,
    VoteItemModel,
    VoteMeetingModel,
    VoteRecommendationModel,
)
from arp.domains.stewardiq import vote_context, vote_store
from arp.stewardship import voting, voting_rules
from arp.stewardship.voting_rules_check import leaves

AGAINST = ("against", "withhold")
NOT_FROM_PROXY = (
    "other document",
    "computed",
    "context",
)  # the basis of a used fact that is not from this year's proxy statement


def _used(entry: dict, rules: dict[str, dict]) -> bool:
    """Whether the entry rests on a fact other than a ballot, sector or proxy statement fact: from another document, computed,
    or read from engagement or ESG data."""
    if entry.get("basis") not in NOT_FROM_PROXY:
        return False
    if entry["basis"] != "context":
        return True
    rule = rules.get(entry.get("rule_id") or "") or {}
    keys = {leaf["fact"] for part in ("when", "fires_if") for leaf in leaves(rule.get(part))}
    return any(set(voting.CATALOGUE.get(k, {}).get("sources", ())) & {"esg", "engagement"} for k in keys)


def _confidence(entries: list[dict], opened: list[dict], rules: dict[str, dict]) -> str:
    if opened or any(e["outcome"] == "undisclosed" for e in entries):
        return "low"
    return "medium" if any(_used(e, rules) for e in entries) else "high"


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
    q = select(VoteDecisionModel).where(VoteDecisionModel.item_id == item_id).order_by(VoteDecisionModel.decision_id)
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


def _prior_year(
    s: Session, meeting: VoteMeetingModel, item: VoteItemModel, kind: str, director: str | None, facts: list[dict]
) -> dict | None:
    """The same kind of item (of the same director) at the company's previous meeting, with the votes filed on it."""
    if meeting.company_id is None or meeting.meeting_date is None:
        return None
    previous = s.scalar(
        select(VoteMeetingModel).where(VoteMeetingModel.company_id == meeting.company_id, VoteMeetingModel.meeting_date < meeting.meeting_date)
        .order_by(VoteMeetingModel.meeting_date.desc()).limit(1)
    )  # fmt: skip
    if previous is None:
        return None
    for other in s.scalars(
        select(VoteItemModel).where(VoteItemModel.meeting_id == previous.meeting_id).order_by(VoteItemModel.item_id)
    ):
        other_kind, other_director = voting_rules.classify(other.description, list(other.categories or []), other.proponent)
        if other_kind == kind and (
            kind != "director_election" or (other_director or "").casefold() == (director or "").casefold()
        ):
            support = (
                next((f["value_num"] for f in facts if f["fact_key"] == "prior_say_on_pay_support_pct" and f["grounded"]), None)
                if kind == "say_on_pay"
                else None
            )
            return {"meeting_id": previous.meeting_id, "meeting_date": previous.meeting_date, "item_id": other.item_id, "description": other.description,
                    "votes": _filed(s, other.item_id), "support_pct": support}  # fmt: skip
    return None


def _engagement(s: Session, meeting: VoteMeetingModel, context: voting_rules.MeetingContext) -> dict:
    rows = s.scalars(
        select(StwEngagementModel).where(StwEngagementModel.company_id == meeting.company_id, StwEngagementModel.status.in_(vote_context.OPEN_ENGAGEMENT))
        .order_by(StwEngagementModel.started_at)
    ) if meeting.company_id else []  # fmt: skip
    issues = [
        {"engagement_id": e.engagement_id, "theme": e.theme, "status": e.status, "escalation_stage": e.escalation_stage}
        for e in rows
    ]
    return {"issues": issues, "missed_commitments": context.missed_commitments or 0}


def build(s: Session, item_id: str, content: dict) -> dict:
    """The dossier of an item under the active guidelines `content`; vote_store.NotFound for an unknown item."""
    item = s.get(VoteItemModel, item_id)
    if item is None:
        raise vote_store.NotFound(f"Unknown item {item_id}")
    meeting = vote_store._meeting(s, item.meeting_id)
    company = s.get(StwCompanyModel, meeting.company_id) if meeting.company_id else None
    facts, context = vote_store._facts(s, meeting.meeting_id), vote_store.meeting_context(s, meeting)
    rec = s.scalar(select(VoteRecommendationModel).where(VoteRecommendationModel.item_id == item_id))
    kind, director = voting_rules.classify(item.description, list(item.categories or []), item.proponent)
    rules = {r["rule_id"]: r for r in content.get("rules", [])}
    trace = [t for t in (rec.trace if rec else []) if t["outcome"] != "decided"]
    live = [t for t in trace if t["outcome"] in ("fired", "undisclosed", "passed")]
    searched = vote_context.searched(s, meeting.meeting_id)
    opened = [{**t, "documents": searched} for t in trace if t["outcome"] in ("missing", "not_checked")]
    used = {i for t in live for i in t["fact_ids"]}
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
        "confidence": _confidence(live, opened, rules) if rec else None,
        "against": [t for t in live if t["outcome"] in ("fired", "undisclosed") and t.get("result") in AGAINST],
        "for": [t for t in live if t["outcome"] == "passed" or (t["outcome"] == "fired" and t.get("result") == "for")],
        "open": opened,
        "facts": _fact_rows(s, facts, used),
        "prior_year": _prior_year(s, meeting, item, kind, director, facts),
        "peers": [{"fact_key": next(f["fact_key"] for f in facts if f["fact_id"] == fid), **b} for fid, b in benchmarks.items()],
        "engagement": _engagement(s, meeting, context),
        "deadline": vote_store.meeting_dates(meeting)["ready_by"],
    }  # fmt: skip
