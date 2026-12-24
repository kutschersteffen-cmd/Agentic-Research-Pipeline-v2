"""The shadow season on stored data (spec stewardiq-stewardos, amendment 2026-12-13, slice 1b): freezing a meeting's
recommendations, its dates and readiness, the comparison with filed or provider votes, and the class of each
disagreement. The rules are pure functions in `vote_season`; this module reads and writes the rows.

None of these actions writes a `vote_recommendation_events` row: the freeze and disagreement rows are their record."""

from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

import arp.domains.stewardiq.vote_season as vote_season
import arp.domains.stewardiq.vote_twins as vote_twins
import arp.domains.stewardiq.vote_workflow as wf
from arp.db.postgres_models import (
    StwCompanyModel,
    VoteDecisionModel,
    VoteDocumentModel,
    VoteGovernanceFactModel,
    VoteItemModel,
    VoteMeetingFreezeModel,
    VoteMeetingModel,
    VoteNpxRowModel,
    VoteProviderRecommendationModel,
    VoteRecommendationModel,
    VoteShadowDisagreementModel,
)
from arp.domains.stewardiq.vds_load import SOURCE as HOUSE_SOURCE
from arp.domains.stewardiq.vote_store import (
    NotFound,
    _lock,
    _meeting,
    _row,
    latest_freeze,
    meeting_dates,
    meeting_detail,
    utc,
)
from arp.stewardship import voting_rules
from arp.stewardship.npx_load import QUARANTINE_REASONS

NPX = "npx"  # the filed votes of the index fund


# --- Freeze ------------------------------------------------------------------------------------------------------


def _freeze_body(freeze: VoteMeetingFreezeModel, versions: list[VoteMeetingFreezeModel]) -> dict:
    return {
        "meeting_id": freeze.meeting_id, "frozen_at": utc(freeze.frozen_at), "frozen_by": freeze.frozen_by,
        "policy_version": freeze.policy_version, "sha256": freeze.sha256, "snapshot": freeze.snapshot,
        "valid": vote_season.snapshot_sha256(freeze.snapshot) == freeze.sha256, "version": freeze.version,
        "change_reason": freeze.change_reason, "reopened_at": utc(freeze.reopened_at), "reopened_by": freeze.reopened_by,
        "versions": [
            {"version": v.version, "frozen_at": utc(v.frozen_at), "frozen_by": v.frozen_by, "sha256": v.sha256,
             "change_reason": v.change_reason, "reopened_at": utc(v.reopened_at)}
            for v in versions
        ],
    }  # fmt: skip


def get_freeze(s: Session, meeting_id: str) -> dict:
    _meeting(s, meeting_id)
    versions = list(s.scalars(select(VoteMeetingFreezeModel).where(VoteMeetingFreezeModel.meeting_id == meeting_id)
                              .order_by(VoteMeetingFreezeModel.version)))  # fmt: skip
    if not versions:
        raise NotFound("Meeting was never frozen")
    return _freeze_body(versions[-1], versions)


def freeze(s: Session, meeting_id: str, actor: str) -> dict:
    """Store the meeting's recommendations as the next freeze version."""
    _lock(s)
    _meeting(s, meeting_id)
    versions = [_row(v) for v in s.scalars(select(VoteMeetingFreezeModel).where(VoteMeetingFreezeModel.meeting_id == meeting_id)
                                           .order_by(VoteMeetingFreezeModel.version))]  # fmt: skip
    items = s.scalar(select(func.count()).where(VoteItemModel.meeting_id == meeting_id)) or 0
    recs = [_row(r) for r in s.scalars(select(VoteRecommendationModel).where(VoteRecommendationModel.meeting_id == meeting_id))]
    row = vote_season.new_freeze(versions, recs, items, actor, datetime.now(UTC))
    row["snapshot"] = _with_facts(s, row["snapshot"])  # the checksum covers them
    row["sha256"] = vote_season.snapshot_sha256(row["snapshot"])
    s.add(VoteMeetingFreezeModel(meeting_id=meeting_id, **row))
    return {"meeting_id": meeting_id, **{k: row[k] for k in ("frozen_at", "frozen_by", "policy_version", "sha256", "version")}, "items": len(recs)}


def _with_facts(s: Session, snapshot: list[dict]) -> list[dict]:
    """Each recommendation of the snapshot with `facts`: the facts its trace names, each with the checksum of the document it was read from,
    so the freeze shows what the recommendation rested on."""
    ids = {i for r in snapshot for entry in r["trace"] for i in entry.get("fact_ids") or []}
    rows = {f.fact_id: f for f in s.scalars(select(VoteGovernanceFactModel).where(VoteGovernanceFactModel.fact_id.in_(ids)))} if ids else {}
    documents = {i for f in rows.values() if (i := f.document_id)}
    sha = dict(s.execute(select(VoteDocumentModel.document_id, VoteDocumentModel.sha256).where(VoteDocumentModel.document_id.in_(documents))).all()) if documents else {}
    out = []
    for r in snapshot:
        named = dict.fromkeys(i for entry in r["trace"] for i in entry.get("fact_ids") or [] if i in rows)
        facts = [{"key": f.fact_key, "value": next((v for v in (f.value_num, f.value_bool, f.value_text) if v is not None), None), "quote": f.quote, "page": f.page,
                  "source": f.source, "document_sha256": sha.get(f.document_id)} for f in (rows[i] for i in named)]  # fmt: skip
        out.append({**r, "facts": facts})
    return out


def reopen(s: Session, meeting_id: str, reason: str, actor: str) -> dict:
    """Mark the latest freeze version reopened; the meeting then counts as not frozen until it is frozen again."""
    _lock(s)
    _meeting(s, meeting_id)
    latest = latest_freeze(s, meeting_id)
    changed = vote_season.reopen_latest(latest and _row(latest), reason, actor, datetime.now(UTC))
    latest.reopened_at, latest.reopened_by, latest.reopen_reason = changed["reopened_at"], changed["reopened_by"], changed["reopen_reason"]
    s.flush()
    return get_freeze(s, meeting_id)


# --- Dates and readiness -----------------------------------------------------------------------------------------


def set_dates(s: Session, meeting_id: str, record_date: date | None, cutoff_at: datetime | None, market_tz: str | None) -> dict:
    """Replace the three dates of a meeting; locked once its stored `ready_by` has passed."""
    _lock(s)
    meeting = _meeting(s, meeting_id)
    market_tz = market_tz or None
    vote_season.zone(market_tz)
    if cutoff_at is not None and cutoff_at.tzinfo is None:
        cutoff_at = cutoff_at.replace(tzinfo=UTC)
    stored = meeting_dates(meeting)["ready_by"]
    if stored is not None and stored <= datetime.now(UTC):
        raise wf.VoteRefused(409, "Dates are locked once ready_by has passed")
    vote_season.check_dates(meeting.meeting_date, record_date, cutoff_at, market_tz)
    meeting.record_date, meeting.cutoff_at, meeting.market_tz = record_date, cutoff_at, market_tz
    s.flush()
    return meeting_detail(s, meeting_id)


def readiness(s: Session, now: datetime | None = None) -> dict:
    """The readiness KPI over the meetings whose `ready_by` has passed (A6)."""
    now = now or datetime.now(UTC)
    due: dict[str, dict] = {}
    for m in s.scalars(select(VoteMeetingModel).where(VoteMeetingModel.cutoff_at.is_not(None))):
        ready_by = meeting_dates(m)["ready_by"]
        if ready_by <= now:
            due[m.meeting_id] = {"ready_by": ready_by, "items": []}
    rec = VoteRecommendationModel
    rows = s.execute(
        select(VoteItemModel.meeting_id, rec.created_at, rec.status, rec.approved_at, rec.policy_direction)
        .outerjoin(rec, rec.item_id == VoteItemModel.item_id).where(VoteItemModel.meeting_id.in_(due))
    )  # fmt: skip
    for meeting_id, created_at, status, approved_at, direction in rows:
        due[meeting_id]["items"].append({"created_at": created_at, "status": status, "approved_at": approved_at, "policy_direction": direction})
    return vote_season.readiness(list(due.values()), now)


# --- Comparison --------------------------------------------------------------------------------------------------


def _filed_votes(s: Session, meeting_ids: list[str], source: str) -> dict[str, list[str]]:
    """The votes each item of these meetings is compared with: the index fund's filed votes (for our own
    meetings those on the same company and day) outside quarantined N-PX rows, or the accepted rows of a provider."""
    if source == NPX:
        quarantined = select(VoteNpxRowModel.decision_id).where(VoteNpxRowModel.status == "quarantined", VoteNpxRowModel.decision_id.is_not(None))
        q = (select(VoteDecisionModel.item_id, VoteDecisionModel.vote).join(VoteItemModel, VoteItemModel.item_id == VoteDecisionModel.item_id)
             .join(VoteMeetingModel, VoteMeetingModel.meeting_id == VoteItemModel.meeting_id).where(VoteMeetingModel.source != HOUSE_SOURCE)
             .where(VoteItemModel.meeting_id.in_(meeting_ids), VoteDecisionModel.decision_id.not_in(quarantined)))  # fmt: skip
    else:
        p = VoteProviderRecommendationModel
        q = (select(p.item_id, p.recommendation).join(VoteItemModel, VoteItemModel.item_id == p.item_id)
             .where(VoteItemModel.meeting_id.in_(meeting_ids), p.provider == source, p.status == "accepted"))  # fmt: skip
    votes: dict[str, list[str]] = vote_twins.filing_votes(s, meeting_ids) if source == NPX else {}
    for item_id, vote in s.execute(q):
        votes.setdefault(item_id, []).append(vote)
    return votes


def check(s: Session, meeting_id: str | None, source: str) -> dict:
    """Compare the frozen recommendations (their snapshot, not the live rows) with the filed or provider votes."""
    if source != NPX and not s.scalar(select(func.count()).where(VoteProviderRecommendationModel.provider == source)):
        raise NotFound(f"No provider recommendations for '{source}'")
    q = select(VoteMeetingFreezeModel).where(VoteMeetingFreezeModel.reopened_at.is_(None))
    if meeting_id:
        q = q.where(VoteMeetingFreezeModel.meeting_id == meeting_id)
    freezes = list(s.scalars(q.order_by(VoteMeetingFreezeModel.meeting_id)))
    snapshots = {r["item_id"]: (f.version, r) for f in freezes for r in f.snapshot}
    meeting_ids = [f.meeting_id for f in freezes]
    names = dict(s.execute(
        select(VoteMeetingModel.meeting_id, func.coalesce(StwCompanyModel.name, VoteMeetingModel.issuer_name))
        .outerjoin(StwCompanyModel, StwCompanyModel.company_id == VoteMeetingModel.company_id)
        .where(VoteMeetingModel.meeting_id.in_(meeting_ids))
    ).all())  # fmt: skip
    numbers = dict(s.execute(select(VoteItemModel.item_id, VoteItemModel.item_number).where(VoteItemModel.meeting_id.in_(meeting_ids))).all())
    votes = _filed_votes(s, meeting_ids, source)
    classes = {(r.item_id, r.version): r for r in s.scalars(select(VoteShadowDisagreementModel).where(VoteShadowDisagreementModel.source == source))}
    items = []
    for item_id, (version, rec) in sorted(snapshots.items()):
        row = classes.get((item_id, version))
        items.append({
            "item_id": item_id, "meeting_id": rec["meeting_id"], "company_name": names.get(rec["meeting_id"]), "item_number": numbers.get(item_id),
            "filed": vote_season.compared_value(votes.get(item_id, [])), "policy": rec["policy_direction"],
            "issue_ids": voting_rules.deciding_issue_ids(rec["trace"], rec["policy_direction"]),
            "proposed_class": row.proposed_class if row else None, "class": row.decided_class if row else None,
            "proposed_by": row.proposed_by if row else None, "decided_by": row.decided_by if row else None,
            "class_status": vote_season.class_status(row and _row(row)), "version": version,
        })  # fmt: skip
    return {"source": source, "frozen_meetings": len(freezes), "reopened_meetings": sum(f.version > 1 for f in freezes),
            "policy_versions": sorted({f.policy_version for f in freezes}),
            **vote_season.compare(items)}  # fmt: skip


# --- Disagreement classes ----------------------------------------------------------------------------------------


def _item_meeting(s: Session, item_id: str) -> str:
    meeting_id = s.scalar(select(VoteItemModel.meeting_id).where(VoteItemModel.item_id == item_id))
    if meeting_id is None:
        raise NotFound(f"Unknown item {item_id}")
    return meeting_id


def _evidence(s: Session, meeting_id: str, fact_id: str | None, document_id: str | None, page: int | None) -> dict:
    """The fact of this meeting and/or the document page cited; a 422 when neither is real."""
    fact = fact_id if fact_id and s.scalar(select(VoteGovernanceFactModel.fact_id).where(
        VoteGovernanceFactModel.fact_id == fact_id, VoteGovernanceFactModel.meeting_id == meeting_id)) else None  # fmt: skip
    cited = document_id if document_id and page is not None and s.get(VoteDocumentModel, document_id) else None
    if fact is None and cited is None:
        raise wf.VoteRefused(422, "Evidence needs a fact or a document page")
    return {"fact_id": fact, "document_id": cited, "page": page if cited else None}


def propose_class(s: Session, item_id: str, source: str, cls: str, reason: str, evidence: dict, actor: str) -> dict:
    _lock(s)
    vote_season.check_class(cls)
    reason = vote_season.check_reason(reason)
    meeting_id = _item_meeting(s, item_id)
    cited = _evidence(s, meeting_id, **evidence)
    if item_id not in {d["item_id"] for d in check(s, meeting_id, source)["disagreements"]}:
        raise wf.VoteRefused(409, f"Item {item_id} is not a disagreement against {source}")
    version = latest_freeze(s, meeting_id).version
    if s.get(VoteShadowDisagreementModel, (item_id, source, version)) is not None:
        raise wf.VoteRefused(409, "Class already proposed")
    row = VoteShadowDisagreementModel(item_id=item_id, source=source, version=version, proposed_class=cls, proposed_by=actor,
                                      proposed_at=datetime.now(UTC), reason=reason, **cited)  # fmt: skip
    s.add(row)
    s.flush()
    return _row(row)


def decide_class(s: Session, item_id: str, source: str, cls: str, reason: str, actor: str, role: str, approves_own: bool = False) -> dict:
    """An approver who did not propose the class decides it; a decided class is final."""
    _lock(s)
    meeting_id = _item_meeting(s, item_id)
    latest = latest_freeze(s, meeting_id)
    model = s.get(VoteShadowDisagreementModel, (item_id, source, latest.version)) if vote_season.is_frozen(latest and _row(latest)) else None
    decided = vote_season.decide_class(model and _row(model), f"{item_id} against {source}", cls, reason, actor, role, datetime.now(UTC), approves_own)
    model.decided_class, model.decided_by, model.decided_at, model.decision_reason = (decided[k] for k in ("decided_class", "decided_by", "decided_at", "decision_reason"))
    s.flush()
    return decided


# --- N-PX coverage -----------------------------------------------------------------------------------------------


def npx_coverage(s: Session) -> dict:
    """Every N-PX CSV row the loader read, by status and quarantine reason, in total and per file."""
    n = VoteNpxRowModel
    rows = s.execute(select(n.file, n.status, n.reason, func.count()).group_by(n.file, n.status, n.reason))
    by_reason = dict.fromkeys(QUARANTINE_REASONS, 0)
    files: dict[str, dict] = {}
    for file, status, reason, count in rows:
        entry = files.setdefault(file, {"file": file, "rows": 0, "accepted": 0, "quarantined": 0})
        entry["rows"] += count
        entry[status] += count
        if reason:
            by_reason[reason] += count
    accepted = sum(f["accepted"] for f in files.values())
    total = sum(f["rows"] for f in files.values())
    return {"rows": total, "accepted": accepted, "quarantined": total - accepted, "by_reason": by_reason,
            "files": sorted(files.values(), key=lambda f: f["file"])}  # fmt: skip
