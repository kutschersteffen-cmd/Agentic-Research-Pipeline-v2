"""Reads and writes of the voting recommendation (spec stewardiq-stewardos, slice 1): meetings with their items,
governance facts and recommendations, the evaluation of a meeting, the sign-off actions and the audit chain.

The decisions sit in `arp.stewardship.voting` (engine) and `arp.domains.stewardiq.vote_workflow` (statuses, chain);
this module only moves their input and output in and out of Postgres. Every write takes one advisory lock first, so
the audit chain and the status rules see one change at a time."""

from __future__ import annotations

import hashlib
import json
import re
import statistics
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import Date, and_, cast, func, or_, select, text
from sqlalchemy.orm import Session

import arp.domains.stewardiq.vote_context as vote_context
import arp.domains.stewardiq.vote_season as vote_season
import arp.domains.stewardiq.vote_workflow as wf
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.models import Company
from arp.db.postgres_models import (
    StwCompanyModel,
    StwEngagementModel,
    VoteDecisionModel,
    VoteDocumentModel,
    VoteGovernanceFactModel,
    VoteItemModel,
    VoteMeetingFreezeModel,
    VoteMeetingModel,
    VoteRecommendationEventModel,
    VoteRecommendationModel,
)
from arp.grounding import is_grounded
from arp.schemas.common import new_id
from arp.stewardship import voting, voting_rules

_LOCK = "vote_recommendations"
MIN_PEERS = 5
CONTESTING = ("shareholder", "security holder")  # proponents of a contested election
_NUMERIC_COMPANY_KEYS = tuple(k for k in voting.COMPANY_FACT_KEYS if k not in voting.BOOL_FACT_KEYS)


class NotFound(Exception):
    """An unknown meeting, document or recommendation; the message names it."""


class BadFact(Exception):
    """A fact the API refuses (422); the message says why."""


def _row(model) -> dict:
    return {c.name: getattr(model, c.name) for c in model.__table__.columns}


def _lock(s: Session) -> None:
    s.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": _LOCK})


def _meeting(s: Session, meeting_id: str) -> VoteMeetingModel:
    meeting = s.get(VoteMeetingModel, meeting_id)
    if meeting is None:
        raise NotFound(f"Unknown meeting {meeting_id}")
    return meeting


def utc(value: datetime | None) -> datetime | None:
    """A timestamp in UTC, so it serialises as `...Z` whatever time zone the database session uses."""
    return None if value is None else value.astimezone(UTC)


def latest_freeze(s: Session, meeting_id: str) -> VoteMeetingFreezeModel | None:
    return s.scalar(
        select(VoteMeetingFreezeModel).where(VoteMeetingFreezeModel.meeting_id == meeting_id)
        .order_by(VoteMeetingFreezeModel.version.desc()).limit(1)
    )  # fmt: skip


def frozen_at(s: Session, meeting_id: str) -> datetime | None:
    """When the meeting was frozen; None when it never was or its latest freeze has been reopened."""
    latest = latest_freeze(s, meeting_id)
    return utc(latest.frozen_at) if latest and latest.reopened_at is None else None


def meeting_dates(meeting: VoteMeetingModel) -> dict:
    """The dates of a meeting as the API shows them; `ready_by` is computed (A6)."""
    cutoff = utc(meeting.cutoff_at)
    return {
        "record_date": meeting.record_date, "cutoff_at": cutoff, "market_tz": meeting.market_tz,
        "ready_by": vote_season.ready_by(cutoff, meeting.market_tz) if cutoff else None,
    }  # fmt: skip


# --- Meetings ----------------------------------------------------------------------------------------------------

_OPEN_STATUSES = ", ".join(repr(s) for s in wf.OPEN_STATUSES)
_OPEN = f"(r.rec_id IS NULL OR r.status IN ({_OPEN_STATUSES}))"
_MEETINGS = f"""
SELECT * FROM (
  SELECT m.meeting_id, m.source, m.company_uuid, COALESCE(c.name, m.issuer_name) AS company_name, m.meeting_date,
    (SELECT f.frozen_at FROM vote_meeting_freezes f
       WHERE f.meeting_id = m.meeting_id AND f.reopened_at IS NULL ORDER BY f.version DESC LIMIT 1) AS frozen_at,
    m.record_date, m.cutoff_at, m.market_tz,
    (SELECT count(*) FROM vote_items i WHERE i.meeting_id = m.meeting_id) AS items,
    (SELECT count(*) FROM vote_items i LEFT JOIN vote_recommendations r ON r.item_id = i.item_id
       WHERE i.meeting_id = m.meeting_id AND {_OPEN}) AS open_items,
    (SELECT count(*) FROM vote_recommendations r
       WHERE r.meeting_id = m.meeting_id AND r.status IN ({_OPEN_STATUSES})) AS open_recommendations,
    (SELECT count(*) FROM vote_recommendations r
       WHERE r.meeting_id = m.meeting_id AND r.final_direction = 'against') AS against_items,
    (SELECT count(*) FROM vote_recommendations r
       WHERE r.meeting_id = m.meeting_id AND r.final_direction = 'for') AS for_items,
    (SELECT count(*) FROM vote_recommendations r
       WHERE r.meeting_id = m.meeting_id AND r.final_direction = 'abstain') AS abstain_items,
    (SELECT count(*) FROM vote_governance_facts f WHERE f.meeting_id = m.meeting_id)
      + (SELECT count(*) FROM vote_recommendations r WHERE r.meeting_id = m.meeting_id) AS touched
  FROM vote_meetings m LEFT JOIN stw_companies c ON c.company_id = m.company_id
) t
WHERE (:all OR (touched > 0 AND open_items > 0))
  AND (source <> 'npx_urth_demo' OR touched > 0 OR NOT EXISTS (SELECT 1 FROM vote_meetings WHERE source = 'vds')){{company_filter}}{{since_filter}}
ORDER BY meeting_date DESC NULLS LAST, meeting_id
LIMIT :limit
"""


def list_meetings(
    s: Session, status: str, limit: int, company_uuid: uuid.UUID | None = None, since: date | None = None
) -> list[dict]:
    """Newest first, without the meetings of the index fund's filing once our own votes are stored. `since`: only meetings dated on or after it (undated ones drop out)."""
    out = []
    only = " AND company_uuid = :company_uuid" if company_uuid else ""
    from_date = " AND meeting_date >= :since" if since else ""
    params = {"all": status == "all", "limit": limit, **({"company_uuid": company_uuid} if company_uuid else {}),
              **({"since": since} if since else {})}  # fmt: skip
    sql = _MEETINGS.replace("{company_filter}", only).replace("{since_filter}", from_date)
    for r in s.execute(text(sql), params).mappings():
        row = {k: v for k, v in r.items() if k not in ("touched", "source")}
        cutoff = utc(row["cutoff_at"])
        out.append({**row, "frozen_at": utc(row["frozen_at"]), "cutoff_at": cutoff,
                    "ready_by": vote_season.ready_by(cutoff, row["market_tz"]) if cutoff else None})  # fmt: skip
    return out


def _benchmarks(s: Session, meeting: VoteMeetingModel, sector: str | None, facts: list[dict]) -> dict[str, dict]:
    """Per numeric company fact: where its value stands among the latest grounded values of the same key at the
    other companies of the sector. None below MIN_PEERS peers."""
    keys = {f["fact_key"] for f in facts if f["director_name"] is None and f["fact_key"] in _NUMERIC_COMPANY_KEYS}
    if sector is None or not keys:
        return {}
    rows = s.execute(
        select(VoteGovernanceFactModel.fact_key, VoteMeetingModel.company_id, VoteGovernanceFactModel.value_num)
        .join(VoteMeetingModel, VoteMeetingModel.meeting_id == VoteGovernanceFactModel.meeting_id)
        .join(StwCompanyModel, StwCompanyModel.company_id == VoteMeetingModel.company_id)
        .where(
            VoteGovernanceFactModel.fact_key.in_(keys), VoteGovernanceFactModel.grounded.is_(True),
            VoteGovernanceFactModel.director_name.is_(None), VoteGovernanceFactModel.value_num.is_not(None),
            StwCompanyModel.sector == sector, VoteMeetingModel.company_id != meeting.company_id,
        )
        .order_by(VoteGovernanceFactModel.created_at, VoteGovernanceFactModel.fact_id)
    )  # fmt: skip
    latest: dict[str, dict[str, float]] = {}  # key -> company -> value; later rows win, so the latest per company
    for key, company, value in rows:
        latest.setdefault(key, {})[company] = value
    out = {}
    for fact in facts:
        peers = list(latest.get(fact["fact_key"], {}).values()) if fact["fact_key"] in keys else []
        value = fact["value_num"]
        if value is not None and len(peers) >= MIN_PEERS:
            below = sum(1 for p in peers if p < value)
            out[fact["fact_id"]] = {"value": value, "median": statistics.median(peers), "peers": len(peers),
                                    "percentile": round(below / len(peers) * 100)}  # fmt: skip
    return out


def _item_sort(item: dict) -> list[tuple]:
    """Item numbers in natural order: `1.2`, `1.10`, `2`, `10`; an item without a number last."""
    parts = re.findall(r"[0-9]+|[^0-9]+", item["item_number"] or "")
    return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in parts] or [(2, 0, "")]


def meeting_detail(s: Session, meeting_id: str) -> dict:
    meeting = _meeting(s, meeting_id)
    company = s.get(StwCompanyModel, meeting.company_id) if meeting.company_id else None
    recs = {r.item_id: _row(r) for r in s.scalars(select(VoteRecommendationModel).where(VoteRecommendationModel.meeting_id == meeting_id))}
    filed: dict[str, list[dict]] = {}
    for d in s.scalars(select(VoteDecisionModel).join(VoteItemModel, VoteItemModel.item_id == VoteDecisionModel.item_id)
                       .where(VoteItemModel.meeting_id == meeting_id).order_by(VoteDecisionModel.decision_id)):  # fmt: skip
        filed.setdefault(d.item_id, []).append({
            "vote": d.vote, "vote_label": d.vote_label, "source": d.source, "shares_voted": d.shares_voted,
            "against_management": d.against_management, "decided_by": d.decided_by,
        })  # fmt: skip
    items = []
    for i in s.scalars(select(VoteItemModel).where(VoteItemModel.meeting_id == meeting_id)):
        kind, director = voting.classify(i.description, i.categories or [], i.proponent)
        rec = recs.get(i.item_id)
        items.append({
            "item_id": i.item_id, "item_number": i.item_number, "description": i.description, "kind": rec["item_kind"] if rec else kind,
            "director_name": director, "management_recommendation": i.management_recommendation,
            "recommendation": rec, "filed_votes": filed.get(i.item_id, []),
        })  # fmt: skip
    facts = _facts(s, meeting_id)
    benchmarks = _benchmarks(s, meeting, company.sector if company else None, facts)
    return {
        "meeting_id": meeting_id, "company_id": meeting.company_id, "company_uuid": meeting.company_uuid,
        "company_name": company.name if company else meeting.issuer_name, "isin": meeting.isin,
        "meeting_date": meeting.meeting_date, "held": meeting_held(meeting.meeting_date), "meeting_type": meeting.meeting_type,
        "frozen_at": frozen_at(s, meeting_id), **meeting_dates(meeting),
        "items": sorted(items, key=_item_sort),
        "facts": [{**f, "benchmark": benchmarks.get(f["fact_id"])} for f in facts],
    }  # fmt: skip


def _facts(s: Session, meeting_id: str) -> list[dict]:
    """The facts of a meeting, oldest first, each with the `document_form` of the document it was read from (None: none)."""
    q = select(VoteGovernanceFactModel).where(VoteGovernanceFactModel.meeting_id == meeting_id)
    facts = [_row(f) for f in s.scalars(q.order_by(VoteGovernanceFactModel.created_at, VoteGovernanceFactModel.fact_id))]
    ids = {f["document_id"] for f in facts if f["document_id"]}
    forms = dict(s.execute(select(VoteDocumentModel.document_id, VoteDocumentModel.form).where(VoteDocumentModel.document_id.in_(ids))).all()) if ids else {}
    return [{**f, "document_form": forms.get(f["document_id"])} for f in facts]


# --- Documents and facts -----------------------------------------------------------------------------------------


def get_document(s: Session, document_id: str) -> dict:
    doc = s.get(VoteDocumentModel, document_id)
    if doc is None:
        raise NotFound(f"Unknown document {document_id}")
    row = _row(doc)
    return {k: row[k] for k in ("document_id", "title", "form", "filed_at", "source_url", "text")}


def validate_fact(fact: dict, own: dict[str, dict] | None = None) -> None:
    """Raises BadFact unless the key is known and the value field fits it. `own`: the own criteria a fact may carry too."""
    key, own = fact["fact_key"], own or {}
    if key not in voting.FACT_KEYS and key not in own:
        raise BadFact(f"Unknown fact key '{key}'; allowed: {', '.join(voting.FACT_KEYS)}")
    vote_season.check_fiscal_period(key, fact.get("fiscal_period"), required=key in voting.PERIOD_FACT_KEYS)
    kind = own[key]["type"] if key in own else "bool" if key in voting.BOOL_FACT_KEYS else "text" if key in voting.TEXT_FACT_KEYS else "number"
    field = {"bool": "value_bool", "text": "value_text"}.get(kind, "value_num")
    if fact.get(field) is None:
        raise BadFact(f"Fact '{key}' needs {field}")
    if (own[key]["level"] == "director" if key in own else key in voting.DIRECTOR_FACT_KEYS) and not (fact.get("director_name") or "").strip():
        raise BadFact(f"Fact '{key}' needs director_name")


def fact_id(meeting_id: str, fact: dict) -> str:
    """The id of a fact made from a file or a reading: from its content, so loading it again adds nothing."""
    key = json.dumps([meeting_id, fact.get("director_name"), fact["fact_key"], fact.get("quote")])
    return f"vfact_{hashlib.sha256(key.encode()).hexdigest()[:12]}"


def new_fact(s: Session, meeting_id: str, fact: dict, source: str, created_by: str, own: dict[str, dict] | None = None) -> dict:
    """Validate and store one fact. `grounded` is true only when the quote is found in the cited document. `own`: own criteria."""
    _meeting(s, meeting_id)
    validate_fact(fact, own)
    doc = s.get(VoteDocumentModel, fact["document_id"]) if fact.get("document_id") else None
    if fact.get("document_id") and doc is None:
        raise BadFact(f"Unknown document {fact['document_id']}")
    key = fact["fact_key"]
    is_director = own[key]["level"] == "director" if own and key in own else key in voting.DIRECTOR_FACT_KEYS
    row = {
        "fact_id": fact.get("fact_id") or new_id("vfact"), "meeting_id": meeting_id,
        "director_name": fact["director_name"].strip() if is_director else None, "fact_key": key,
        "value_num": fact.get("value_num"), "value_bool": fact.get("value_bool"), "value_text": fact.get("value_text"),
        "fiscal_period": fact.get("fiscal_period"),
        "document_id": fact.get("document_id"), "page": fact.get("page"), "quote": fact.get("quote"),
        "grounded": bool(doc and fact.get("quote") and is_grounded(fact["quote"], doc.text)), "source": source,
        "created_by": created_by, "created_at": datetime.now(UTC),
    }  # fmt: skip
    s.add(VoteGovernanceFactModel(**row))
    return row


# --- Evaluation --------------------------------------------------------------------------------------------------


def _escalating(s: Session, company_id: str | None, company_uuid: object | None) -> bool:
    if company_id is None and company_uuid is None:
        return False
    q = select(func.count()).where(
        vote_context.own(StwEngagementModel, company_id, company_uuid),
        func.lower(StwEngagementModel.status).in_(("open", "stalled")),
        func.lower(StwEngagementModel.escalation_stage).in_(voting.ESCALATION_STAGES),
    )
    return bool(s.scalar(q))


def _write_event(s: Session, rec_id: str, action: str, actor: str, role: str, at: datetime, before: dict | None,
                 after: dict) -> None:  # fmt: skip
    """Append one event to the chain; the caller holds the advisory lock."""
    event_id = s.scalar(text("SELECT nextval(pg_get_serial_sequence('vote_recommendation_events', 'event_id'))"))
    prev = s.scalar(
        select(VoteRecommendationEventModel).where(VoteRecommendationEventModel.event_id < event_id)
        .order_by(VoteRecommendationEventModel.event_id.desc()).limit(1)
    )  # fmt: skip
    event = wf.make_event(_row(prev) if prev else None, event_id, rec_id, action, actor, role, at, before, after)
    s.add(VoteRecommendationEventModel(**event))


def _contested(s: Session, meeting_id: str) -> bool:
    """Whether one director election of the meeting has a shareholder as proponent."""
    q = select(VoteItemModel).where(VoteItemModel.meeting_id == meeting_id, func.lower(VoteItemModel.proponent).in_(CONTESTING))
    return any(voting.classify(i.description, i.categories or [], i.proponent)[0] == "director_election" for i in s.scalars(q))


def meeting_context(s: Session, meeting: VoteMeetingModel) -> voting_rules.MeetingContext:
    """What the rules need to know about a meeting besides its facts: market, sector, date, escalation, contested election."""
    country = meeting.country or (meeting.isin or "")[:2]
    company = s.get(Company, meeting.company_uuid) if meeting.company_uuid else None  # the registry: legacy_companies has none of the demo companies
    stw = s.get(StwCompanyModel, meeting.company_id) if meeting.company_id else None
    sector = (company.sector if company else None) or (stw.sector if stw else None)
    day = utc(meeting.meeting_date).date() if meeting.meeting_date else None
    missed, months = vote_context.engagement(s, meeting.company_id, meeting.company_uuid, day)
    return voting_rules.MeetingContext(
        market=country.upper() or None, sector=sector, meeting_date=day, escalating=_escalating(s, meeting.company_id, meeting.company_uuid),
        contested=_contested(s, meeting.meeting_id), peer_pay=vote_context.peer_pay(s, meeting, sector),
        nominees=vote_context.nominees(s, meeting.meeting_id), missed_commitments=missed, months_without_progress=months,
        esg=vote_context.esg(meeting.company_uuid, day), not_found=vote_context.not_found(s, meeting.meeting_id),
        years_against=vote_context.repeat_years_against(s, meeting), committees=tuple(vote_context.committees(s, meeting.meeting_id)),
        pay_tsr_gap_pts=vote_context.pay_tsr_gap_pts(s, meeting.meeting_id),
    )  # fmt: skip


def item_text(item: VoteItemModel) -> voting_rules.Item:
    return voting_rules.Item(item.description, item.categories or [], item.proponent)


def evaluate_meeting(s: Session, meeting_id: str, content: dict, policy_version: int, actor: str, role: str) -> dict:
    """Evaluate every item of the meeting against the active guidelines (`content` of the version) and store what changed."""
    _lock(s)
    meeting = _meeting(s, meeting_id)
    latest = latest_freeze(s, meeting_id)
    vote_season.require_unfrozen(latest and _row(latest))
    facts = _facts(s, meeting_id)
    context = meeting_context(s, meeting)
    existing = {r.item_id: _row(r) for r in s.scalars(select(VoteRecommendationModel).where(VoteRecommendationModel.meeting_id == meeting_id))}
    now = datetime.now(UTC)
    counts = {"evaluated": 0, "unchanged": 0, "skipped_approved": 0, "skipped_override": 0}
    store_unplaced(s, meeting_id, voting_rules.unplaced(content, facts, context) if "rules" in content else [])
    for item in s.scalars(select(VoteItemModel).where(VoteItemModel.meeting_id == meeting_id).order_by(VoteItemModel.item_id)):
        result = voting_rules.evaluate_item(content, item_text(item), facts, context)
        before = existing.get(item.item_id)
        meta = {"rec_id": new_id("vrec"), "item_id": item.item_id, "meeting_id": meeting_id, "item_kind": result.kind,
                "director_name": result.director}  # fmt: skip
        outcome, row = wf.after_evaluation(before, result.evaluation, meta, policy_version, actor, now)
        counts[outcome] += 1
        if row is not None:
            _save(s, row)
            _write_event(s, row["rec_id"], "evaluate", actor, role, now, before, row)
    return {**counts, "policy_version": policy_version}


def store_unplaced(s: Session, meeting_id: str, findings: list[dict]) -> None:
    """Keep the findings of the last evaluation that no item carries; an earlier list is replaced."""
    JsonDocumentRepo(s.connection(), vote_context.UNPLACED).update(meeting_id, lambda _doc: {"findings": findings, "at": datetime.now(UTC).isoformat()}, session=s)


def _save(s: Session, row: dict) -> None:
    s.merge(VoteRecommendationModel(**row))  # inserts a new recommendation, updates an existing one


# --- Sign-off ----------------------------------------------------------------------------------------------------


def act(s: Session, rec_id: str, action: str, actor: str, role: str, approves_own: bool = False, **args) -> dict:
    """One of `override`, `reject_override`, `withdraw`, `reopen`, `approve` on a recommendation; the refusal rules are in vote_workflow."""
    _lock(s)
    model = s.get(VoteRecommendationModel, rec_id)
    if model is None:
        raise NotFound(f"Unknown recommendation {rec_id}")
    if "seen" in args and utc(model.updated_at) != utc(args["seen"]):  # the state the person decided on
        raise wf.VoteRefused(409, "")
    before, now = _row(model), datetime.now(UTC)
    if action == "override":
        after = wf.request_override(before, args["direction"], args["reason"], actor, now)
    elif action == "reject_override":
        after = wf.reject_override(before, actor, role, now, approves_own)
    elif action == "withdraw":
        after = wf.withdraw_override(before, actor, now)
    elif action == "reopen":
        if frozen_at(s, model.meeting_id):
            raise wf.VoteRefused(409, "")
        after = wf.reopen_override(before, _last_event(s, rec_id), actor, now)
    else:
        after = wf.approve(before, actor, role, now, approves_own)
    _save(s, after)
    _write_event(s, rec_id, action, actor, role, now, before, after)
    return after


def recommendation_id(s: Session, item_id: str) -> str | None:
    return s.scalar(select(VoteRecommendationModel.rec_id).where(VoteRecommendationModel.item_id == item_id))


def _last_event(s: Session, rec_id: str) -> dict | None:
    event = s.scalar(select(VoteRecommendationEventModel).where(VoteRecommendationEventModel.rec_id == rec_id)
                     .order_by(VoteRecommendationEventModel.event_id.desc()).limit(1))  # fmt: skip
    return _row(event) if event else None


def verify_audit(s: Session) -> dict:
    events = [_row(e) for e in s.scalars(select(VoteRecommendationEventModel))]
    broken = wf.broken_events(events)
    return {"valid": not broken, "events": len(events), "broken_event_ids": broken}


_UNRATED = text("vote_recommendations.item_id NOT IN (SELECT doc_key FROM app_documents WHERE namespace = 'vote_reviews' AND payload ->> 'current' IS NOT NULL)")


def meeting_held(meeting_date: datetime | None, today: date | None = None) -> bool:
    """A meeting is over from the day after its date, by the UTC date. One without a date is not over."""
    return meeting_date is not None and meeting_date.astimezone(UTC).date() < (today or datetime.now(UTC).date())


def _over():
    """SQL for `meeting_held` on `vote_meetings`."""
    day = VoteMeetingModel.meeting_date
    return and_(day.is_not(None), cast(func.timezone("UTC", day), Date) < datetime.now(UTC).date())


def ballots_waiting(s: Session) -> tuple[int, int]:
    """Recommendations that wait on a person: a requested override, or one nobody has rated in Proxy Desk yet at a meeting that is not over.
    The second number is the unrated ones the policy gives no direction: a person decides there instead of confirming."""
    status = VoteRecommendationModel.status
    to_decide = func.count().filter(status != "override_requested", VoteRecommendationModel.policy_direction == "refer")
    q = (select(func.count(), to_decide).join(VoteMeetingModel, VoteMeetingModel.meeting_id == VoteRecommendationModel.meeting_id)
         .where(status.in_(wf.OPEN_STATUSES), or_(status == "override_requested", and_(_UNRATED, ~_over()))))  # fmt: skip
    waiting, undecided = s.execute(q).one()
    return waiting, undecided


def unrated_votes(s: Session) -> list[dict]:
    """The waiting votes of `ballots_waiting` without the changed ones, with their meeting, in the order of the ballot."""
    rec, item, meeting = VoteRecommendationModel, VoteItemModel, VoteMeetingModel
    company = func.coalesce(StwCompanyModel.name, meeting.issuer_name).label("company")
    q = (select(rec.meeting_id, rec.policy_direction, rec.created_at, item.item_number, item.description, meeting.meeting_date, meeting.cutoff_at, company)
         .join(item, item.item_id == rec.item_id).join(meeting, meeting.meeting_id == rec.meeting_id)
         .outerjoin(StwCompanyModel, StwCompanyModel.company_id == meeting.company_id)
         .where(rec.status.in_(wf.OPEN_STATUSES), rec.status != "override_requested", _UNRATED, ~_over()))  # fmt: skip
    return sorted((dict(row) for row in s.execute(q).mappings()), key=_item_sort)
