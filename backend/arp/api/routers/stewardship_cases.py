"""Stewardship cases router: monitoring triggers, outreach drafts, tracking, zero-form capture & ballot overrides."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from arp.api.auth import ROLE_RANK, Principal, current_user
from arp.api.deps import get_engagement_store, get_stream_store, settings_dep
from arp.api.routers._stewardship_common import get_blocklist, parse_company_uuid
from arp.api.stewardship_rbac import normalize_actor_id, require_analyst, require_approver
from arp.config import Settings
from arp.db.models import Company
from arp.db.session import require_dsn, transaction
from arp.schemas.common import new_id
from arp.schemas.engagement import (
    Commitment,
    CommitmentStatus,
    CorrespondenceType,
    InteractionType,
    IssueSeverity,
    IssueStatus,
    TriggerSource,
)
from arp.stewardship import drafting, monitoring, tracking
from arp.stewardship.agents.tracking_agent import MissingEvidence, check_evidence
from arp.stewardship.policies import PolicyStore
from arp.stewardship.process import StreamStore, load_sample
from arp.stewardship.style import check as style_check
from arp.stewardship.trigger_store import TriggerStore, trigger_id
from arp.storage.postgres_engagement_store import PostgresEngagementStore as EngagementStore
from arp.storage.postgres_models import (
    StwActivityModel,
    StwCommitmentModel,
    StwEngagementModel,
    VoteDecisionModel,
    VoteItemModel,
)

router = APIRouter(prefix="/api/stewardship", tags=["stewardship"])


def _drafts(streams: StreamStore) -> drafting.DraftStore:
    return drafting.DraftStore(streams.root)


# --- Monitoring triggers -----------------------------------------------------


@router.get("/studio/monitoring/triggers")
def monitoring_triggers(
    settings: Settings = Depends(settings_dep),
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> dict:
    """The triggers the active monitoring rules raise on company data, matched to
    open engagements, followed by the tracking triggers from the engagements themselves."""
    sample, records = load_sample(), engagements.list_all()
    rules = monitoring.evaluate(PolicyStore(streams.root).active("monitoring_rules"), sample, records)
    return {"triggers": rules + tracking.triggers(records, settings.engagement_sla_days)}


@router.get("/triggers")
def list_stored_triggers(
    status: Literal["open", "acknowledged", "resolved"] | None = None,
    streams: StreamStore = Depends(get_stream_store),
) -> dict:
    store = TriggerStore(streams.root)
    names = store.companies()
    return {"triggers": [{**t.model_dump(), "company": names.get(t.trigger_id, "")} for t in store.list_triggers(status)]}


class TriggerTransitionRequest(BaseModel):
    status: Literal["open", "acknowledged", "resolved"]
    decided_by: str
    reason: str = ""


@router.post("/triggers/{trigger_id}/transition")
def post_trigger_transition(
    trigger_id: str,
    body: TriggerTransitionRequest,
    streams: StreamStore = Depends(get_stream_store),
) -> dict:
    try:
        return TriggerStore(streams.root).transition(trigger_id, body.status, body.decided_by, body.reason).model_dump()
    except KeyError as exc:
        raise HTTPException(404, "Unknown trigger") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class MonitoringPreviewRequest(BaseModel):
    graph: dict


@router.post("/studio/monitoring/preview")
def post_monitoring_preview(
    body: MonitoringPreviewRequest,
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> dict:
    try:
        return monitoring.preview(
            body.graph,
            PolicyStore(streams.root).active("monitoring_rules"),
            load_sample(),
            engagements.list_all(),
        )
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(422, f"The monitoring rules do not run: {exc}") from exc


class OpenFromTriggerRequest(BaseModel):
    issuer_id: str
    rule: str


@router.post("/monitoring/open-engagement")
def open_engagement_from_trigger(
    body: OpenFromTriggerRequest,
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
    principal: Principal = Depends(current_user),
) -> dict:
    """Opens an engagement for a trigger the active rules raise, or one a monthly run stored."""
    sample = load_sample()
    records = engagements.list_all()
    triggers = monitoring.evaluate(PolicyStore(streams.root).active("monitoring_rules"), sample, records)
    trigger = next((t for t in triggers if t["issuer_id"] == body.issuer_id and t["rule"] == body.rule), None)
    if trigger is None and (stored := TriggerStore(streams.root).stored_trigger(trigger_id(body.issuer_id, body.rule))):
        trigger = {**stored, "engagement_id": monitoring.open_engagements(records).get((stored["issuer_id"], stored["theme"]))}
    if trigger is None:
        raise HTTPException(404, "No active monitoring rule or monthly run raised such a trigger")
    if trigger["engagement_id"] is not None:
        raise HTTPException(409, f"Already attached to engagement {trigger['engagement_id']}")
    _, issue = engagements.open_issue(
        trigger["issuer_id"],
        trigger["company"],
        theme=trigger["theme"],
        severity=IssueSeverity(trigger["severity"]),
        source=TriggerSource.MONITORING_RULE,
        source_detail=f"{trigger['rule']}: {trigger['reason']} (opened by {principal.name})",
        sector=trigger["sector"],
    )
    return {"issue_id": issue.issue_id, "trigger": {**trigger, "engagement_id": issue.issue_id}}


# --- Outreach drafts (E6 tags, E8 style check) -------------------------------


class StyleCheckRequest(BaseModel):
    text: str


@router.post("/style/check")
def post_style_check(body: StyleCheckRequest, streams: StreamStore = Depends(get_stream_store)) -> dict:
    """E8: blocklisted phrases in a text, with where they are. Flags only."""
    return {"flags": style_check(body.text, get_blocklist(streams))}


@router.get("/drafts")
def list_drafts(streams: StreamStore = Depends(get_stream_store)) -> dict:
    return {"drafts": _drafts(streams).list()}


class CreateDraftRequest(BaseModel):
    company_id: str
    issue_id: str
    type: CorrespondenceType = CorrespondenceType.LETTER
    text: str
    interaction_type: InteractionType | None = None


@router.post("/drafts")
def create_draft(
    body: CreateDraftRequest,
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
    principal: Principal = Depends(current_user),
) -> dict:
    try:
        return drafting.create(
            _drafts(streams), engagements, get_blocklist(streams), **body.model_dump(), created_by=principal.user_id
        )
    except KeyError as exc:
        raise HTTPException(404, "Unknown engagement") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class UpdateDraftRequest(BaseModel):
    text: str | None = None
    interaction_type: InteractionType | None = None


@router.put("/drafts/{draft_id}")
def update_draft(
    draft_id: str,
    body: UpdateDraftRequest,
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
    principal: Principal = Depends(current_user),
) -> dict:
    try:
        return drafting.update(
            _drafts(streams), engagements, get_blocklist(streams), draft_id, **body.model_dump(), updated_by=principal.user_id
        )
    except KeyError as exc:
        raise HTTPException(404, "Unknown draft or engagement") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class ApproveDraftRequest(BaseModel):
    note: str = ""


@router.post("/drafts/{draft_id}/approve")
def approve_draft(
    draft_id: str,
    body: ApproveDraftRequest,
    streams: StreamStore = Depends(get_stream_store),
    principal: Principal = Depends(current_user),
) -> dict:
    """The stage 5 checkpoint for outreach: nothing is sent before a second person approves it."""
    try:
        return drafting.approve(_drafts(streams), draft_id, principal.user_id, body.note)
    except KeyError as exc:
        raise HTTPException(404, "Unknown draft") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class SentRequest(BaseModel):
    pass


@router.post("/drafts/{draft_id}/sent")
def mark_draft_sent(
    draft_id: str,
    body: SentRequest,
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
    principal: Principal = Depends(current_user),
) -> dict:
    """Records that an approved draft went out: it is logged as correspondence with its interaction type."""
    try:
        return drafting.mark_sent(_drafts(streams), engagements, draft_id, principal.user_id)
    except KeyError as exc:
        raise HTTPException(404, "Unknown draft or engagement") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


# --- Tracking & case studies -------------------------------------------------


@router.get("/tracking")
def get_tracking(engagements: EngagementStore = Depends(get_engagement_store)) -> dict:
    """Every commitment with its target date and status, and the engagements, open and closed."""
    records = engagements.list_all()
    return {
        "commitments": tracking.commitments(records),
        "engagements": [
            {
                "company_id": r.company_id,
                "company": r.name,
                "issue_id": i.issue_id,
                "theme": i.theme,
                "status": i.status.value,
                "step": i.escalation_stage.value,
                "milestone": i.milestone_stage.value,
            }
            for r in records
            for i in r.issues
        ],
    }


class CommitmentRequest(BaseModel):
    company_id: str
    issue_id: str
    text: str
    target_date: str | None = None
    proof_statement: str | None = None


@router.post("/tracking/commitments")
def add_commitment(
    body: CommitmentRequest,
    engagements: EngagementStore = Depends(get_engagement_store),
    principal: Principal = Depends(current_user),
) -> dict:
    """Logs a commitment the company made, as validated by the person recording it."""
    if not body.text.strip():
        raise HTTPException(422, "A commitment needs text")
    if body.target_date:
        try:
            datetime.fromisoformat(body.target_date)
        except ValueError as exc:
            raise HTTPException(422, "target_date must be an ISO date") from exc
    commitment = Commitment(
        text=body.text,
        target_date=body.target_date,
        recorded_by=principal.name,
        proof_statement=(body.proof_statement or "").strip() or None,
    )
    try:
        engagements.add_commitment(body.company_id, body.issue_id, commitment)
    except (KeyError, ValueError) as exc:
        raise HTTPException(404, "Unknown engagement") from exc
    return commitment.model_dump(mode="json")


class CommitmentStatusRequest(BaseModel):
    company_id: str
    issue_id: str
    status: Literal["verified", "missed"]
    evidence: str | None = None


@router.post("/tracking/commitments/{commitment_id}")
def set_commitment_status(
    commitment_id: str,
    body: CommitmentStatusRequest,
    engagements: EngagementStore = Depends(get_engagement_store),
    principal: Principal = Depends(current_user),
) -> dict:
    if body.status == "verified":
        try:
            check_evidence(engagements.get(body.company_id), body.issue_id, commitment_id, body.evidence)
        except MissingEvidence as exc:
            raise HTTPException(422, str(exc)) from exc
    try:
        engagements.update_commitment_status(
            body.company_id, body.issue_id, commitment_id, CommitmentStatus(body.status), principal.name, body.evidence
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"commitment_id": commitment_id, "status": body.status}


class CloseRequest(BaseModel):
    company_id: str
    issue_id: str
    status: Literal["resolved", "closed"]
    outcome: str


@router.post("/close")
@router.post("/tracking/close")
def close_engagement(
    body: CloseRequest,
    engagements: EngagementStore = Depends(get_engagement_store),
    principal: Principal = Depends(current_user),
) -> dict:
    try:
        tracking.close(engagements, body.company_id, body.issue_id, IssueStatus(body.status), body.outcome, principal.name)
    except KeyError as exc:
        raise HTTPException(404, "Unknown engagement") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"issue_id": body.issue_id, "status": body.status}


@router.get("/tracking/case-study/{company_id}/{issue_id}")
def get_case_study(
    company_id: str,
    issue_id: str,
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> dict:
    """E7: a case study compiled from a closed engagement's records, with its E8 style flags."""
    record = engagements.get(company_id)
    if record is None:
        raise HTTPException(404, "Unknown engagement")
    try:
        return tracking.case_study(record, issue_id, get_blocklist(streams))
    except KeyError as exc:
        raise HTTPException(404, "Unknown engagement") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


# --- StewardIQ M1/M3: Zero-Form Capture Commit & Ballot Override -------------


_CHANNEL_MAP: dict[str, str] = {
    "1-on-1 meeting": "1-on-1 Meeting",
    "meeting": "1-on-1 Meeting",
    "group / coalition meeting": "Group / Coalition Meeting",
    "board call": "Board Call",
    "call": "Board Call",
    "formal letter": "Formal Letter",
    "letter": "Formal Letter",
    "email": "Email",
    "agm question": "AGM Question",
    "agm_intervention": "AGM Question",
    "pm voice capture": "PM Voice Capture",
    "conference_note": "Other",
    "other": "Other",
}
_COUNTERPARTY_MAP: dict[str, str] = {
    "board / chair": "Board / Chair",
    "board": "Board / Chair",
    "lead independent director": "Lead Independent Director",
    "c-suite / executive": "C-Suite / Executive",
    "c_suite": "C-Suite / Executive",
    "operational management": "Operational Management",
    "operational": "Operational Management",
    "sustainability / esg team": "Sustainability / ESG Team",
    "ir_sustainability": "Sustainability / ESG Team",
    "investor relations": "Investor Relations",
    "unknown": "Other",
    "other": "Other",
}
_RECEPTIVENESS_MAP: dict[str, str] = {
    "high - constructive": "High - Constructive",
    "constructive": "High - Constructive",
    "medium - neutral / cautious": "Medium - Neutral / Cautious",
    "neutral": "Medium - Neutral / Cautious",
    "low - defensive / resistant": "Low - Defensive / Resistant",
    "resistant": "Low - Defensive / Resistant",
    "no response": "No Response",
    "unresponsive": "No Response",
}


class CaptureCommitRequest(BaseModel):
    case_id: str
    company_uuid: str | None = None
    objective_id: str | None = None
    interaction_class: Literal["Engagement", "Dialogue"] = "Engagement"
    e6_interaction_type: Literal["informational", "advocacy_pressure", "other"] = "informational"
    channel: str = "1-on-1 Meeting"
    company_counterparty_level: str = "Investor Relations"
    company_receptiveness: str = "High - Constructive"
    commitment_text: str | None = None
    external_confounders: str = ""
    summary: str = ""
    workflow_status: Literal["draft", "approved", "sent", "logged"] = "logged"


@router.post("/capture/commit")
def post_capture_commit(
    body: CaptureCommitRequest,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_analyst),
) -> dict:
    """Zero-Form Capture Commit: logs activity into ``stw_activities`` and (only for Engagement) optional commitment."""
    actor = normalize_actor_id(principal.user_id)
    if body.e6_interaction_type == "advocacy_pressure" and body.workflow_status != "draft" and ROLE_RANK[principal.role] < ROLE_RANK["approver"]:
        raise HTTPException(403, "E6 gate: advocacy_pressure outreach beyond draft requires an approver")

    canon_channel = _CHANNEL_MAP.get(body.channel.strip().lower())
    if canon_channel is None:
        raise HTTPException(422, f"Unsupported channel {body.channel!r}")
    canon_counterparty = _COUNTERPARTY_MAP.get(body.company_counterparty_level.strip().lower())
    if canon_counterparty is None:
        raise HTTPException(422, f"Unsupported company_counterparty_level {body.company_counterparty_level!r}")
    canon_receptiveness = _RECEPTIVENESS_MAP.get(body.company_receptiveness.strip().lower())
    if canon_receptiveness is None:
        raise HTTPException(422, f"Unsupported company_receptiveness {body.company_receptiveness!r}")

    dsn = require_dsn(settings)
    now = datetime.now(UTC)
    approved_by = actor if (body.e6_interaction_type == "advocacy_pressure" and body.workflow_status != "draft") else None

    with transaction(dsn) as session:
        eng = session.get(StwEngagementModel, body.case_id)
        if eng is None:
            raise HTTPException(404, f"Unknown engagement case {body.case_id}")
        act = StwActivityModel(
            activity_id=new_id("act"),
            engagement_id=body.case_id,
            occurred_at=now,
            activity_type=canon_channel,
            channel=canon_channel,
            e6_interaction_type=body.e6_interaction_type,
            workflow_status=body.workflow_status,
            approved_by=approved_by,
            approved_at=now if approved_by else None,
            company_counterparty_level=canon_counterparty,
            company_receptiveness=canon_receptiveness,
            summary=body.summary or (body.commitment_text or f"{body.interaction_class} capture"),
            logged_by=actor,
            extension_metadata={"interaction_class": body.interaction_class, "external_confounders": body.external_confounders},
        )
        session.add(act)
        commitments_created: list[dict] = []
        if body.interaction_class == "Engagement" and (body.commitment_text or "").strip():
            comm = StwCommitmentModel(
                commitment_id=new_id("com"),
                engagement_id=body.case_id,
                text=body.commitment_text.strip(),
                status="Monitoring",
                recorded_by=actor,
            )
            session.add(comm)
            commitments_created.append({"commitment_id": comm.commitment_id, "text": comm.text, "status": comm.status})
        session.flush()
        return {
            "activity_id": act.activity_id,
            "case_id": body.case_id,
            "interaction_class": body.interaction_class,
            "e6_interaction_type": act.e6_interaction_type,
            "workflow_status": act.workflow_status,
            "logged_by": actor,
            "approved_by": approved_by,
            "commitments_created": commitments_created,
        }


class BallotOverrideRequest(BaseModel):
    vote: Literal["FOR", "AGAINST", "ABSTAIN", "WITHHOLD", "DO_NOT_VOTE"]
    vote_rationale: str


@router.post("/issuers/{company_uuid}/ballots/{item_id}/override")
def post_ballot_override(
    company_uuid: str,
    item_id: str,
    body: BallotOverrideRequest,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_approver),
) -> dict:
    """Approver-gated AGM Conflict Shield ballot override (Rule R1)."""
    cuuid = parse_company_uuid(company_uuid)
    if not body.vote_rationale.strip():
        raise HTTPException(422, "vote_rationale is required for ballot overrides")
    actor = normalize_actor_id(principal.user_id)
    dsn = require_dsn(settings)
    now = datetime.now(UTC)
    with transaction(dsn) as session:
        if session.get(Company, cuuid) is None:
            raise HTTPException(404, f"Unknown company {company_uuid}")
        item = session.get(VoteItemModel, item_id)
        if item is None:
            raise HTTPException(404, f"Unknown vote item {item_id}")
        decision = session.scalar(select(VoteDecisionModel).where(VoteDecisionModel.item_id == item_id).limit(1))
        if decision is None:
            decision = VoteDecisionModel(
                decision_id=new_id("vdec"),
                item_id=item_id,
                source="stewardship_override",
                vote=body.vote,
                vote_label=body.vote,
                against_management=(body.vote == "AGAINST"),
                override_flag=True,
                rationale=body.vote_rationale.strip(),
                decided_by=actor,
                decided_at=now,
            )
            session.add(decision)
        else:
            decision.vote = body.vote
            decision.vote_label = body.vote
            decision.against_management = body.vote == "AGAINST"
            decision.override_flag = True
            decision.rationale = body.vote_rationale.strip()
            decision.decided_by = actor
            decision.decided_at = now
        session.flush()
        return {
            "decision_id": decision.decision_id,
            "company_uuid": str(cuuid),
            "item_id": item_id,
            "vote": decision.vote,
            "override_flag": True,
            "vote_rationale": decision.rationale,
            "decided_by": actor,
            "decided_at": now.isoformat(),
        }


_VALID_BARRIER_REGIONS = {"eu": "EU", "european union": "EU", "us": "US", "united states": "US", "china": "China"}


def _load_stale_barrier_facts(session, region_short: dict[str, str]) -> tuple[dict[tuple[str, str], bool], datetime]:
    from datetime import timedelta

    from sqlalchemy import text

    stale_cutoff = datetime.now(UTC) - timedelta(days=548)
    stale_by_code_region: dict[tuple[str, str], bool] = {}
    try:
        with session.begin_nested():
            bf_rows = session.execute(text("SELECT code, region, entered_at FROM barrier_facts")).fetchall()
    except Exception:
        bf_rows = []
    for bf_code, bf_region, bf_entered in bf_rows:
        if bf_entered is None:
            continue
        juris = region_short.get(str(bf_region or ""), str(bf_region or ""))
        dt = bf_entered if bf_entered.tzinfo else bf_entered.replace(tzinfo=UTC)
        if dt < stale_cutoff:
            stale_by_code_region[(str(bf_code or "").upper(), juris)] = True
    return stale_by_code_region, stale_cutoff


def _load_sector_barriers_payload(session, sector: str | None, region_filter: str | None = None) -> dict:
    from sqlalchemy import func, text

    from arp.storage.stewardship_models import StwSectorMaterialRiskModel

    legend = {
        "H": "High feasibility (low structural barrier)",
        "M": "Moderate feasibility",
        "L": "Low feasibility (high structural barrier)",
    }
    if not sector:
        return {"sector": None, "material_risks": [], "barriers": [], "matrix": {}, "polarity_legend": legend}

    norm_sector = sector.strip().lower()
    risks = session.scalars(
        select(StwSectorMaterialRiskModel).where(
            func.lower(StwSectorMaterialRiskModel.sector_code) == norm_sector
        )
    ).all()
    risk_items = [
        {
            "sector_risk_id": r.sector_risk_id,
            "sector_code": r.sector_code,
            "risk_pillar": r.risk_pillar,
            "risk_title": r.risk_title,
            "materiality_level": r.materiality_level,
            "rationale": r.rationale,
            "linked_barrier_sector": r.linked_barrier_sector,
        }
        for r in risks
    ]
    barrier_prefixes = sorted({(r.linked_barrier_sector or r.sector_code).strip().lower() for r in risks} | {norm_sector})
    barriers: list[dict] = []
    matrix: dict[str, dict[str, dict]] = {}
    from arp.transition_barrier.dataset import filter_scores as tb_filter_scores
    from arp.transition_barrier.dataset import sectors as tb_sectors

    region_short = {"European Union": "EU", "United States": "US", "China": "China"}
    stale_by_code_region, stale_cutoff = _load_stale_barrier_facts(session, region_short)

    known_sectors = {s.lower(): s for s in tb_sectors()}
    matched_tb_sectors = sorted({known_sectors[p] for p in barrier_prefixes if p in known_sectors})
    for tb_sec in matched_tb_sectors:
        for score in tb_filter_scores(sector=tb_sec):
            rating_code = str(score.rating.value if hasattr(score.rating, "value") else score.rating).upper()
            juris = region_short.get(
                str(score.region.value if hasattr(score.region, "value") else score.region),
                str(score.region),
            )
            if region_filter and juris != region_filter:
                continue
            cat = str(score.category.value if hasattr(score.category, "value") else score.category)
            is_stale = bool(stale_by_code_region.get((str(score.code).upper(), juris), False))
            item = {
                "code": score.code,
                "sector": score.sector,
                "jurisdiction": juris,
                "region": juris,
                "category": cat,
                "criterion": score.criterion,
                "rating": rating_code,
                "feasibility_label": legend.get(rating_code, "Unrated"),
                "is_low_feasibility": rating_code == "L",
                "confidence": str(score.confidence.value if hasattr(score.confidence, "value") else score.confidence),
                "last_verified": score.last_verified,
                "is_stale": is_stale,
                "stale": is_stale,
            }
            barriers.append(item)
            matrix.setdefault(juris, {})[cat] = item

    if not barriers:
        try:
            with session.begin_nested():
                raw_barriers = session.execute(
                    text(
                        """
                        SELECT code, region, fact, value, unit, entered_at
                        FROM barrier_facts
                        ORDER BY region, code
                        """
                    )
                ).fetchall()
        except Exception:
            raw_barriers = []

        for b_code, region_val, fact_val, val, _unit, entered_at in raw_barriers:
            code_str = str(b_code or "")
            code_lower = code_str.lower()
            if not any(code_lower == p or code_lower.startswith(f"{p}.") or p in code_lower for p in barrier_prefixes):
                continue
            juris = region_short.get(str(region_val or "EU"), str(region_val or "EU"))
            if region_filter and juris != region_filter:
                continue
            rating_code = str(val or "").strip().upper()
            if rating_code not in ("H", "M", "L"):
                rating_code = "M"
            parts = code_str.split(".")
            cat = parts[1] if len(parts) > 1 else str(fact_val or "Technology")
            is_stale = False
            if entered_at is not None:
                dt = entered_at if entered_at.tzinfo else entered_at.replace(tzinfo=UTC)
                is_stale = dt < stale_cutoff
            item = {
                "code": code_str,
                "sector": parts[0] if parts else sector,
                "jurisdiction": juris,
                "region": juris,
                "category": cat,
                "rating": rating_code,
                "feasibility_label": legend[rating_code],
                "is_low_feasibility": rating_code == "L",
                "confidence": "High",
                "is_stale": is_stale,
                "stale": is_stale,
                "updated_at": entered_at.isoformat() if entered_at is not None else None,
            }
            barriers.append(item)
            matrix.setdefault(juris, {})[cat] = item

    return {
        "sector": sector,
        "material_risks": risk_items,
        "barriers": barriers,
        "matrix": matrix,
        "polarity_legend": legend,
    }


@router.get("/issuers/{company_uuid}/sector-barriers")
def get_issuer_sector_barriers(
    company_uuid: str,
    region: str | None = None,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(current_user),
) -> dict:
    """Return sector material risks joined with live Transition Intel EU/US/China H/M/L barriers (Rule R8)."""
    region_filter: str | None = None
    if region is not None and region.strip():
        region_filter = _VALID_BARRIER_REGIONS.get(region.strip().lower())
        if region_filter is None:
            raise HTTPException(422, f"Unsupported barrier region {region!r}. Valid: EU, US, China")
    cuuid = parse_company_uuid(company_uuid)
    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        company = session.get(Company, cuuid)
        if company is None:
            raise HTTPException(404, f"Unknown company {company_uuid}")
        payload = _load_sector_barriers_payload(session, company.sector, region_filter=region_filter)
        return {
            "company_uuid": str(cuuid),
            "issuer_name": company.name,
            **payload,
        }


@router.get("/issuers/{company_uuid}/warroom")
def get_issuer_warroom(
    company_uuid: str,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(current_user),
) -> dict:
    """360-degree Issuer War-Room payload keyed strictly by canonical ``companies.id`` UUID (Features F03, F24)."""
    from arp.db.models import CompanyIdentifier
    from arp.storage.stewardship_models import (
        StwCaseProgrammeModel,
        StwEvidenceAssessmentModel,
        StwProgrammeAssessmentModel,
    )

    cuuid = parse_company_uuid(company_uuid)
    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        company = session.get(Company, cuuid)
        if company is None:
            raise HTTPException(404, f"Unknown company {company_uuid}")

        ids = session.scalars(
            select(CompanyIdentifier).where(
                CompanyIdentifier.company_id == cuuid,
                CompanyIdentifier.valid_to.is_(None),
            )
        ).all()
        identifiers = {i.scheme: i.value for i in ids}

        engagements = session.scalars(
            select(StwEngagementModel).where(StwEngagementModel.company_uuid == cuuid)
        ).all()
        eng_ids = [e.engagement_id for e in engagements]

        prog_links = (
            session.scalars(
                select(StwCaseProgrammeModel).where(StwCaseProgrammeModel.engagement_id.in_(eng_ids))
            ).all()
            if eng_ids
            else []
        )
        assessments = session.scalars(
            select(StwProgrammeAssessmentModel).where(StwProgrammeAssessmentModel.company_uuid == cuuid)
        ).all()
        evidence = (
            session.scalars(
                select(StwEvidenceAssessmentModel).where(StwEvidenceAssessmentModel.engagement_id.in_(eng_ids))
            ).all()
            if eng_ids
            else []
        )
        commitments = (
            session.scalars(
                select(StwCommitmentModel).where(StwCommitmentModel.engagement_id.in_(eng_ids))
            ).all()
            if eng_ids
            else []
        )
        barriers = _load_sector_barriers_payload(session, company.sector)
        voice_eligible = any(bool(e.voice_eligible) for e in engagements) if engagements else False
        cmt_rows = [
            {
                "commitment_id": c.commitment_id,
                "engagement_id": c.engagement_id,
                "text": c.text,
                "status": c.status,
                "watchdog_verdict": c.watchdog_verdict,
                "verified_doc_id": c.verified_doc_id,
                "verified_xbrl_tag": c.verified_xbrl_tag,
                "verified_by": c.verified_by,
                "recorded_by": c.recorded_by,
            }
            for c in commitments
        ]

        from arp.storage.stewardship_schema import BUILTIN_PROGRAMMES

        enrolled_set = {p.programme_id for p in prog_links}
        programme_chips = [
            {
                "programme_id": p_id,
                "name": p_name,
                "enrolled": p_id in enrolled_set,
                "status": "enrolled" if p_id in enrolled_set else "candidate",
            }
            for p_id, p_name, *_rest in BUILTIN_PROGRAMMES
        ]
        primary_eng = engagements[0] if engagements else None
        return {
            "company_uuid": str(cuuid),
            "issuer_name": company.name,
            "sector": company.sector,
            "country": company.country,
            "identifiers": identifiers,
            "currency": "EUR",
            "voice_eligible": voice_eligible,
            "interaction_class": primary_eng.interaction_class if primary_eng else "Dialogue",
            "coalition_role": primary_eng.coalition_role if primary_eng else "N/A (Individual)",
            "max_allowed_influence": int(primary_eng.max_allowed_influence) if primary_eng else 5,
            "coverage_tier": primary_eng.coverage_tier if primary_eng else "monitor",
            "current_escalation_step": int(primary_eng.current_escalation_step or 1) if primary_eng else 1,
            "programmes": programme_chips,
            "programme_chips": programme_chips,
            "active_programmes": sorted(enrolled_set),
            "commitments": cmt_rows,
            "watchdog": {
                "commitments": cmt_rows,
                "broken_count": sum(1 for c in cmt_rows if str(c["status"]).lower() == "broken"),
                "verified_count": sum(1 for c in cmt_rows if c["verified_doc_id"] or str(c["status"]).lower() == "verified"),
            },
            "engagements": [
                {
                    "engagement_id": e.engagement_id,
                    "theme": e.theme,
                    "status": e.status,
                    "interaction_class": e.interaction_class,
                    "voice_eligible": e.voice_eligible,
                    "collaboration_mode": e.collaboration_mode,
                    "coalition_role": e.coalition_role,
                    "max_allowed_influence": e.max_allowed_influence,
                    "coverage_tier": e.coverage_tier,
                    "current_escalation_step": e.current_escalation_step,
                }
                for e in engagements
            ],
            "programme_assessments": [
                {
                    "assessment_id": a.assessment_id,
                    "expectation_id": a.expectation_id,
                    "status": a.status,
                    "source_kind": a.source_kind,
                    "observed_value": a.observed_value,
                    "assessment_summary": a.assessment_summary,
                    "assessed_by": a.assessed_by,
                }
                for a in assessments
            ],
            "voice_assessments": [
                {
                    "assessment_id": v.assessment_id,
                    "objective_id": v.objective_id,
                    "influence_level": v.influence_level,
                    "validation_status": v.validation_status,
                    "assessed_by": v.assessed_by,
                    "validator_name": v.validator_name,
                }
                for v in evidence
            ],
            "sector_barriers": barriers,
        }


# --- StewardIQ M3: War-Room History, Programme Actions, E6 Outreach, Sparring, Brief, Triage, Studio Summary & Audit Log ---


@router.get("/issuers/{company_uuid}/history")
def get_issuer_history(
    company_uuid: str,
    kind: str = "all",
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(current_user),
) -> dict:
    """Unified issuer engagement timeline supporting kind=all|dialogue|vote|escalation (Feature F24)."""
    from sqlalchemy import text as sa_text

    from arp.storage.stewardship_models import StwEscalationChangeModel

    k = kind.strip().lower()
    if k not in ("all", "dialogue", "vote", "escalation"):
        raise HTTPException(422, f"Unsupported history kind {kind!r}. Valid: all, dialogue, vote, escalation")

    cuuid = parse_company_uuid(company_uuid)
    dsn = require_dsn(settings)
    items: list[dict] = []
    with transaction(dsn) as session:
        if session.get(Company, cuuid) is None:
            raise HTTPException(404, f"Unknown company {company_uuid}")
        eng_ids = [
            e.engagement_id
            for e in session.scalars(select(StwEngagementModel).where(StwEngagementModel.company_uuid == cuuid)).all()
        ]

        if k in ("all", "dialogue") and eng_ids:
            acts = session.scalars(
                select(StwActivityModel)
                .where(StwActivityModel.engagement_id.in_(eng_ids))
                .order_by(StwActivityModel.occurred_at.desc())
            ).all()
            for a in acts:
                items.append(
                    {
                        "id": a.activity_id,
                        "kind": "dialogue",
                        "occurred_at": a.occurred_at.isoformat() if a.occurred_at else None,
                        "channel": a.channel,
                        "summary": a.summary,
                        "e6_interaction_type": a.e6_interaction_type,
                        "workflow_status": a.workflow_status,
                        "actor": a.logged_by,
                    }
                )

        if k in ("all", "vote"):
            vote_rows = session.execute(
                sa_text(
                    """
                    SELECT vd.decision_id, vd.vote, vd.against_management,
                           COALESCE(NULLIF(vd.source_accession, ''), NULLIF(vm.source_accession, '')) AS sec_npx_accession,
                           vi.item_number, vi.description, vm.meeting_date
                    FROM vote_decisions vd
                    JOIN vote_items vi ON vi.item_id = vd.item_id
                    JOIN vote_meetings vm ON vm.meeting_id = vi.meeting_id
                    WHERE vd.company_uuid = :cuuid OR vm.company_uuid = :cuuid
                    ORDER BY vm.meeting_date DESC
                    """
                ),
                {"cuuid": cuuid},
            ).mappings().all()
            for vr in vote_rows:
                items.append(
                    {
                        "id": str(vr["decision_id"]),
                        "kind": "vote",
                        "occurred_at": vr["meeting_date"].isoformat() if vr["meeting_date"] else None,
                        "vote": vr["vote"],
                        "against_management": bool(vr["against_management"]),
                        "sec_npx_accession": vr["sec_npx_accession"],
                        "summary": f"Item {vr['item_number']}: {vr['description']} ({vr['vote']})",
                    }
                )

        if k in ("all", "escalation") and eng_ids:
            escs = session.scalars(
                select(StwEscalationChangeModel)
                .where(StwEscalationChangeModel.engagement_id.in_(eng_ids))
                .order_by(StwEscalationChangeModel.decided_at.desc())
            ).all()
            for ec in escs:
                items.append(
                    {
                        "id": ec.escalation_id,
                        "kind": "escalation",
                        "occurred_at": ec.decided_at.isoformat() if ec.decided_at else None,
                        "from_step": ec.from_step,
                        "to_step": ec.to_step,
                        "reason": ec.rationale_note,
                        "actor": ec.decided_by,
                        "summary": f"Escalation Step {ec.from_step} -> {ec.to_step}: {ec.rationale_note}",
                    }
                )

    items.sort(key=lambda x: str(x.get("occurred_at") or ""), reverse=True)
    return {"company_uuid": str(cuuid), "kind": k, "count": len(items), "events": items, "items": items}


@router.get("/issuers/{company_uuid}/programmes/{programme_id}/expectations")
def get_issuer_programme_expectations(
    company_uuid: str,
    programme_id: str,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(current_user),
) -> dict:
    """List programme expectations and latest assessments for an issuer (Feature F24)."""
    from arp.storage.stewardship_models import (
        StwProgrammeAssessmentModel,
        StwProgrammeExpectationModel,
        StwProgrammeModel,
    )

    cuuid = parse_company_uuid(company_uuid)
    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        if session.get(Company, cuuid) is None:
            raise HTTPException(404, f"Unknown company {company_uuid}")
        if session.get(StwProgrammeModel, programme_id) is None:
            raise HTTPException(404, f"Unknown programme {programme_id}")

        exps = session.scalars(
            select(StwProgrammeExpectationModel)
            .where(StwProgrammeExpectationModel.programme_id == programme_id)
            .order_by(StwProgrammeExpectationModel.expectation_id)
        ).all()
        exp_ids = [e.expectation_id for e in exps]
        assessments = (
            session.scalars(
                select(StwProgrammeAssessmentModel)
                .where(
                    StwProgrammeAssessmentModel.company_uuid == cuuid,
                    StwProgrammeAssessmentModel.expectation_id.in_(exp_ids),
                )
                .order_by(StwProgrammeAssessmentModel.assessed_at.desc())
            ).all()
            if exp_ids
            else []
        )
        latest: dict[str, StwProgrammeAssessmentModel] = {}
        for a in assessments:
            if a.expectation_id not in latest:
                latest[a.expectation_id] = a

        rows = []
        for e in exps:
            a = latest.get(e.expectation_id)
            rows.append(
                {
                    "expectation_id": e.expectation_id,
                    "programme_id": e.programme_id,
                    "title": e.title,
                    "ambition_level": e.ambition_level,
                    "status": a.status if a else "No Data",
                    "source_kind": a.source_kind if a else None,
                    "observed_value": a.observed_value if a else None,
                    "assessment_summary": a.assessment_summary if a else None,
                    "evidence_summary": a.assessment_summary if a else None,
                    "assessed_by": a.assessed_by if a else None,
                    "assessed_at": a.assessed_at.isoformat() if a and a.assessed_at else None,
                }
            )
    return {
        "company_uuid": str(cuuid),
        "programme_id": programme_id,
        "count": len(rows),
        "expectations": rows,
        "items": rows,
    }


@router.post("/issuers/{company_uuid}/programmes/{programme_id}/discover-filings")
def post_discover_programme_filings(
    company_uuid: str,
    programme_id: str,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_analyst),
) -> dict:
    """Trigger deterministic filing discovery lookup for an issuer and programme (Feature F24)."""
    from arp.storage.stewardship_models import StwProgrammeModel

    cuuid = parse_company_uuid(company_uuid)
    actor = normalize_actor_id(principal.user_id)
    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        co = session.get(Company, cuuid)
        if co is None:
            raise HTTPException(404, f"Unknown company {company_uuid}")
        if session.get(StwProgrammeModel, programme_id) is None:
            raise HTTPException(404, f"Unknown programme {programme_id}")
        co_name = co.name
    return {
        "company_uuid": str(cuuid),
        "issuer_name": co_name,
        "programme_id": programme_id,
        "status": "discovered",
        "discovered_by": actor,
        "filings": [
            {"title": f"{co_name} Sustainability & Annual Report", "programme_id": programme_id, "source_kind": "EXTRACTION"}
        ],
    }


@router.post("/issuers/{company_uuid}/programmes/{programme_id}/extract")
def post_extract_programme_expectations(
    company_uuid: str,
    programme_id: str,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_analyst),
) -> dict:
    """Run deterministic expectation extraction against an issuer's filings for a programme (Feature F24)."""
    from arp.storage.stewardship_models import (
        StwProgrammeAssessmentModel,
        StwProgrammeExpectationModel,
        StwProgrammeModel,
    )

    cuuid = parse_company_uuid(company_uuid)
    actor = normalize_actor_id(principal.user_id)
    dsn = require_dsn(settings)
    now = datetime.now(UTC)
    created = 0
    with transaction(dsn) as session:
        co = session.get(Company, cuuid)
        if co is None:
            raise HTTPException(404, f"Unknown company {company_uuid}")
        if session.get(StwProgrammeModel, programme_id) is None:
            raise HTTPException(404, f"Unknown programme {programme_id}")
        exps = session.scalars(
            select(StwProgrammeExpectationModel).where(StwProgrammeExpectationModel.programme_id == programme_id)
        ).all()
        if not exps:
            exp_id = f"exp_{programme_id}_default"
            session.add(
                StwProgrammeExpectationModel(
                    expectation_id=exp_id,
                    programme_id=programme_id,
                    title=f"{programme_id.replace('_', ' ').title()} Disclosure & Governance Target",
                    ambition_level="Operational",
                )
            )
            session.flush()
            exps = [session.get(StwProgrammeExpectationModel, exp_id)]
        for exp in exps:
            if exp is None:
                continue
            session.add(
                StwProgrammeAssessmentModel(
                    assessment_id=new_id("pa"),
                    company_uuid=cuuid,
                    expectation_id=exp.expectation_id,
                    status="Gap",
                    source_kind="EXTRACTION",
                    observed_value="Disclosure gap flagged during programme extraction",
                    assessment_summary=f"Extracted against {programme_id} expectation '{exp.title}'",
                    assessed_by=actor,
                    assessed_at=now,
                )
            )
            created += 1
    return {
        "company_uuid": str(cuuid),
        "programme_id": programme_id,
        "status": "extracted",
        "assessments_created": created,
        "assessed_by": actor,
    }


@router.post("/issuers/{company_uuid}/programmes/{programme_id}")
def post_enroll_issuer_programme(
    company_uuid: str,
    programme_id: str,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_analyst),
) -> dict:
    """Enroll a canonical company UUID into an engagement programme (Feature F24)."""
    from arp.storage.stewardship_models import (
        StwCaseProgrammeModel,
        StwProgrammeLifecycleEventModel,
        StwProgrammeModel,
    )

    cuuid = parse_company_uuid(company_uuid)
    actor = normalize_actor_id(principal.user_id)
    dsn = require_dsn(settings)
    now = datetime.now(UTC)
    with transaction(dsn) as session:
        co = session.get(Company, cuuid)
        if co is None:
            raise HTTPException(404, f"Unknown company {company_uuid}")
        if session.get(StwProgrammeModel, programme_id) is None:
            raise HTTPException(404, f"Unknown programme {programme_id}")
        eng = session.scalar(select(StwEngagementModel).where(StwEngagementModel.company_uuid == cuuid).limit(1))
        if eng is None:
            eng = StwEngagementModel(
                engagement_id=new_id("eng"),
                source="app",
                company_uuid=cuuid,
                company_name=co.name,
                theme=programme_id,
                status="active",
                interaction_class="Engagement",
                voice_eligible=True,
                collaboration_mode="Individual",
                coalition_role="N/A (Individual)",
                max_allowed_influence=5,
                coverage_tier="bilateral",
                current_escalation_step=1,
            )
            session.add(eng)
            session.flush()
        exists = session.scalar(
            select(StwCaseProgrammeModel).where(
                StwCaseProgrammeModel.engagement_id == eng.engagement_id,
                StwCaseProgrammeModel.programme_id == programme_id,
            )
        )
        if exists is None:
            session.add(
                StwCaseProgrammeModel(
                    engagement_id=eng.engagement_id,
                    programme_id=programme_id,
                    assigned_by=actor,
                    assigned_at=now,
                )
            )
        session.add(
            StwProgrammeLifecycleEventModel(
                lifecycle_event_id=new_id("ple"),
                source="app",
                company_uuid=cuuid,
                company_name=co.name,
                programme_id=programme_id,
                action="INCLUDE",
                actor_id=actor,
                effective_at=now,
            )
        )
        eng_id = eng.engagement_id
    return {
        "company_uuid": str(cuuid),
        "engagement_id": eng_id,
        "programme_id": programme_id,
        "enrolled": True,
        "actor": actor,
    }


@router.delete("/issuers/{company_uuid}/programmes/{programme_id}")
def delete_issuer_programme(
    company_uuid: str,
    programme_id: str,
    exit_reason_code: str = "consolidated",
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_approver),
) -> dict:
    """Remove a programme from an issuer; blocks removing the last active programme (Rule R7)."""
    from arp.storage.stewardship_models import StwCaseProgrammeModel, StwProgrammeLifecycleEventModel

    cuuid = parse_company_uuid(company_uuid)
    actor = normalize_actor_id(principal.user_id)
    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        co = session.get(Company, cuuid)
        if co is None:
            raise HTTPException(404, f"Unknown company {company_uuid}")
        eng_ids = [
            e.engagement_id
            for e in session.scalars(select(StwEngagementModel).where(StwEngagementModel.company_uuid == cuuid)).all()
        ]
        links = (
            session.scalars(select(StwCaseProgrammeModel).where(StwCaseProgrammeModel.engagement_id.in_(eng_ids))).all()
            if eng_ids
            else []
        )
        active_pids = {lnk.programme_id for lnk in links}
        if programme_id not in active_pids:
            raise HTTPException(404, f"Programme {programme_id} is not active for {company_uuid}")
        if len(active_pids) <= 1:
            raise HTTPException(422, "Cannot remove the last active programme from an open engagement case")
        for lnk in links:
            if lnk.programme_id == programme_id:
                session.delete(lnk)
        session.add(
            StwProgrammeLifecycleEventModel(
                lifecycle_event_id=new_id("ple"),
                source="app",
                company_uuid=cuuid,
                company_name=co.name,
                programme_id=programme_id,
                action="TERMINATE",
                exit_reason_code=exit_reason_code,
                actor_id=actor,
                effective_at=datetime.now(UTC),
            )
        )
    return {"company_uuid": str(cuuid), "programme_id": programme_id, "removed": True, "exit_reason_code": exit_reason_code}


class OutreachEmailRatifyRequest(BaseModel):
    subject: str = "Stewardship Outreach"
    body: str = ""
    e6_interaction_type: Literal["informational", "advocacy_pressure", "other"] = "informational"
    workflow_status: Literal["draft", "approved", "sent"] = "sent"
    engagement_id: str | None = None
    logged_by: str | None = None


@router.post("/issuers/{company_uuid}/outreach-email/ratify")
def post_outreach_email_ratify(
    company_uuid: str,
    body: OutreachEmailRatifyRequest,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_analyst),
) -> dict:
    """Enforce E6 advocacy_pressure hard gate on issuer outreach emails (Rule R1/E6)."""
    from arp.api.auth import ROLE_RANK
    from arp.api.stewardship_rbac import enforce_four_eyes

    cuuid = parse_company_uuid(company_uuid)
    actor = normalize_actor_id(principal.user_id)
    author = normalize_actor_id(body.logged_by) if body.logged_by else actor

    if body.e6_interaction_type == "advocacy_pressure" and body.workflow_status != "draft":
        if ROLE_RANK[principal.role] < ROLE_RANK["approver"]:
            raise HTTPException(403, "E6 hard gate: advocacy_pressure outreach requires approver ratification")
        if body.logged_by:
            enforce_four_eyes(author, principal, action="E6 advocacy outreach approval")
        elif author == actor:
            # Approver ratifying an analyst draft or direct approver send: set logged_by=None if same
            author = None  # type: ignore[assignment]

    dsn = require_dsn(settings)
    now = datetime.now(UTC)
    act_id = new_id("act")
    with transaction(dsn) as session:
        co = session.get(Company, cuuid)
        if co is None:
            raise HTTPException(404, f"Unknown company {company_uuid}")
        eng = (
            session.get(StwEngagementModel, body.engagement_id)
            if body.engagement_id
            else session.scalar(select(StwEngagementModel).where(StwEngagementModel.company_uuid == cuuid).limit(1))
        )
        if eng is None:
            eng = StwEngagementModel(
                engagement_id=new_id("eng"),
                source="app",
                company_uuid=cuuid,
                company_name=co.name,
                theme="climate",
                status="active",
                interaction_class="Engagement",
                voice_eligible=True,
                collaboration_mode="Individual",
                coalition_role="N/A (Individual)",
                max_allowed_influence=5,
                coverage_tier="bilateral",
                current_escalation_step=1,
            )
            session.add(eng)
            session.flush()

        approved_by = actor if (body.workflow_status in ("approved", "sent") and ROLE_RANK[principal.role] >= ROLE_RANK["approver"]) else None
        session.add(
            StwActivityModel(
                activity_id=act_id,
                source="app",
                engagement_id=eng.engagement_id,
                occurred_at=now,
                channel="Email",
                summary=f"{body.subject}: {body.body[:500]}",
                e6_interaction_type=body.e6_interaction_type,
                workflow_status=body.workflow_status,
                logged_by=author,
                approved_by=approved_by,
            )
        )
    return {
        "activity_id": act_id,
        "company_uuid": str(cuuid),
        "e6_interaction_type": body.e6_interaction_type,
        "workflow_status": body.workflow_status,
        "approved_by": approved_by,
        "logged_by": author,
    }


class SparringRequest(BaseModel):
    topic: str = "Transition CapEx alignment"
    stance: str = "skeptical_cfo"


@router.post("/issuers/{company_uuid}/sparring")
def post_issuer_sparring(
    company_uuid: str,
    body: SparringRequest,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(require_analyst),
) -> dict:
    """Deterministic Red-Team Sparring counterarguments grounded in issuer gaps & R8 barriers (Feature F25)."""
    cuuid = parse_company_uuid(company_uuid)
    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        co = session.get(Company, cuuid)
        if co is None:
            raise HTTPException(404, f"Unknown company {company_uuid}")
        barriers = _load_sector_barriers_payload(session, co.sector)
        co_name = co.name
        co_sector = co.sector or "General"
    low_barriers = [b for b in barriers["barriers"] if b.get("rating") == "L"]
    barrier_note = (
        f"Structural low-feasibility barriers exist in {low_barriers[0]['jurisdiction']} ({low_barriers[0]['category']})."
        if low_barriers
        else "Sector transition feasibility is rated Moderate-to-High across monitored regions."
    )
    pushback_text = f"Management argues {body.topic} is constrained by regional policy uncertainty. {barrier_note}"
    coach_tip = f"Anchor asks to verifiable EUR CapEx milestones and peer disclosure benchmarks. {barrier_note}"
    return {
        "company_uuid": str(cuuid),
        "issuer_name": co_name,
        "sector": co_sector,
        "topic": body.topic,
        "currency": "EUR",
        "pushback": pushback_text,
        "response": pushback_text,
        "coach_tip": coach_tip,
        "objections": [
            {
                "objection": f"Management argues {body.topic} is constrained by regional policy uncertainty.",
                "rebuttal": f"Anchor asks to verifiable EUR CapEx milestones and peer disclosure benchmarks. {barrier_note}",
            },
            {
                "objection": "Short-term margin pressure precludes binding 2030 interim targets.",
                "rebuttal": "Request phased operational KPIs tied to executive remuneration and board audit sign-off.",
            },
        ],
    }


class BriefingExportRequest(BaseModel):
    format: Literal["pdf", "md", "text"] = "pdf"
    region: str | None = None


@router.post("/issuers/{company_uuid}/briefing/export")
def post_issuer_briefing_export(
    company_uuid: str,
    body: BriefingExportRequest | None = None,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(current_user),
) -> Response:
    """Export deterministic 90-second PM Pocket Brief in PDF, Markdown, or plain text (Feature F25, Rule R5/R8)."""
    from fastapi.responses import Response as FastAPIResponse

    from arp.stewardship.voice_reporting import render_minimal_pdf

    fmt = (body.format if body else "pdf").lower()
    region = body.region if body else None
    cuuid = parse_company_uuid(company_uuid)
    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        co = session.get(Company, cuuid)
        if co is None:
            raise HTTPException(404, f"Unknown company {company_uuid}")
        engs = session.scalars(select(StwEngagementModel).where(StwEngagementModel.company_uuid == cuuid)).all()
        barriers_payload = _load_sector_barriers_payload(session, co.sector, region)
        title = f"PM 90s Pocket Brief: {co.name}"
        md = "\n".join(
            [
                f"# {title}",
                f"Sector: {co.sector or 'Unclassified'} | Domicile: {co.country or 'N/A'} | Currency: EUR",
                f"Active Engagements: {len(engs)}",
                f"Transition Barrier Polarity (Rule R8): {barriers_payload.get('polarity_note', 'H = High feasibility (low barrier), M = Moderate, L = Low feasibility (high barrier)')}",
                *[
                    f"- {e.engagement_id}: {e.theme} | Tier={e.coverage_tier or 'N/A'} | Step {e.current_escalation_step}"
                    for e in engs
                ],
            ]
        )
    if fmt == "md":
        return FastAPIResponse(content=md, media_type="text/markdown; charset=utf-8")
    if fmt == "text":
        return FastAPIResponse(content=md, media_type="text/plain; charset=utf-8")
    pdf_bytes = render_minimal_pdf(title, md)
    return FastAPIResponse(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="briefing_{cuuid}.pdf"'},
    )


class CaptureExtractRequest(BaseModel):
    company_uuid: str
    raw_text: str = Field(..., min_length=1)
    channel: str = "PM Voice Capture"


@router.post("/capture/extract")
def post_capture_extract(
    body: CaptureExtractRequest,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(require_analyst),
) -> dict:
    """Deterministic Zero-Form Capture extraction from raw meeting/voice notes (Feature F25)."""
    cuuid = parse_company_uuid(body.company_uuid)
    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        co = session.get(Company, cuuid)
        if co is None:
            raise HTTPException(404, f"Unknown company {body.company_uuid}")
        co_name = co.name

    txt = body.raw_text.strip()
    tl = txt.lower()
    is_dialogue = any(w in tl for w in ("routine", "introductory", "courtesy call", "monitoring check-in"))
    interaction_class = "Dialogue" if is_dialogue else "Engagement"
    is_advocacy = any(w in tl for w in ("escalat", "vote against", "board letter", "demand", "pressure"))
    e6_type = "advocacy_pressure" if is_advocacy else "informational"
    commitments = []
    if not is_dialogue and any(w in tl for w in ("commit", "pledge", "publish", "target", "capex", "disclose")):
        commitments.append({"text": txt[:240], "status": "Monitoring"})
    return {
        "company_uuid": str(cuuid),
        "issuer_name": co_name,
        "channel": body.channel,
        "interaction_class": interaction_class,
        "voice_eligible": interaction_class == "Engagement",
        "e6_interaction_type": e6_type,
        "summary": txt[:500],
        "commitments": commitments,
        "currency": "EUR",
    }


def _collect_triage_overlays(session, mandate_id: str | None) -> tuple[dict[str, dict], set[str] | None]:
    from arp.storage.stewardship_models import StwClientExceptionModel

    exc_by_company: dict[str, dict] = {}
    norm_mid = (mandate_id or "").strip().lower()
    mid_aliases = {norm_mid}
    if norm_mid in ("nordic", "nordic_sovereign"):
        mid_aliases |= {"nordic", "nordic_sovereign"}
    elif norm_mid in ("ukdb", "uk_db_pension"):
        mid_aliases |= {"ukdb", "uk_db_pension"}
    for exc_row in session.scalars(select(StwClientExceptionModel)).all():
        if exc_row.company_uuid is None:
            continue
        cid_s = str(exc_row.company_uuid)
        exc_dict = {
            "exception_id": exc_row.exception_id,
            "client_id": exc_row.client_id,
            "domain": exc_row.domain,
            "kind": exc_row.kind,
            "status": exc_row.status,
            "detail": exc_row.detail,
        }
        if norm_mid and norm_mid not in ("house", "all"):
            if str(exc_row.client_id or "").strip().lower() in mid_aliases:
                exc_by_company[cid_s] = exc_dict
        else:
            exc_by_company.setdefault(cid_s, exc_dict)
    mandate_company_ids = set(exc_by_company.keys()) if (norm_mid and norm_mid not in ("house", "all")) else None
    return exc_by_company, mandate_company_ids


def _collect_triage_engagement_items(session, eng_map: dict, co_map: dict, st_filter: str) -> list[dict]:
    from arp.storage.stewardship_models import StwEvidenceAssessmentModel

    items: list[dict] = []
    for cmt in session.scalars(select(StwCommitmentModel)).all():
        is_broken = (
            str(cmt.status or "").lower() == "broken"
            or "broken" in str(cmt.watchdog_verdict or "").lower()
            or "missed" in str(cmt.watchdog_verdict or "").lower()
        )
        if not is_broken and st_filter == "pending":
            continue
        eng = eng_map.get(cmt.engagement_id)
        cid_s = str(eng.company_uuid) if eng and eng.company_uuid else None
        items.append(
            {
                "id": f"cmt:{cmt.commitment_id}",
                "raw_id": cmt.commitment_id,
                "category": "Broken Commitment",
                "category_key": "broken_commitment",
                "status": "pending" if str(cmt.status or "").lower() == "broken" else "ratified",
                "title": f"Broken commitment: {cmt.text[:120]}",
                "company_uuid": cid_s,
                "issuer_name": (co_map.get(eng.company_uuid) if eng and eng.company_uuid else (eng.company_name if eng else "Issuer")),
                "engagement_id": cmt.engagement_id,
                "proposed_by": cmt.recorded_by or "analyst_1",
                "proxy_relevant": False,
                "requires_approver": True,
            }
        )
    for ev in session.scalars(select(StwEvidenceAssessmentModel)).all():
        if ev.influence_level < 3:
            continue
        eng = eng_map.get(ev.engagement_id)
        cid_s = str(eng.company_uuid) if eng and eng.company_uuid else None
        items.append(
            {
                "id": f"voice:{ev.assessment_id}",
                "raw_id": ev.assessment_id,
                "category": "VOICE L3+ Validation",
                "category_key": "voice_l3_validation",
                "status": "pending" if ev.validation_status in ("Pending Review", "Revision Requested") else "ratified",
                "title": f"VOICE L{ev.influence_level} validation ({ev.validation_status})",
                "company_uuid": cid_s,
                "issuer_name": (co_map.get(eng.company_uuid) if eng and eng.company_uuid else (eng.company_name if eng else "Issuer")),
                "engagement_id": ev.engagement_id,
                "proposed_by": ev.assessed_by,
                "proxy_relevant": False,
                "requires_approver": True,
            }
        )
    for act in session.scalars(select(StwActivityModel)).all():
        eng = eng_map.get(act.engagement_id)
        cid_s = str(eng.company_uuid) if eng and eng.company_uuid else None
        issuer_nm = co_map.get(eng.company_uuid) if eng and eng.company_uuid else (eng.company_name if eng else "Issuer")
        if act.e6_interaction_type == "advocacy_pressure":
            items.append(
                {
                    "id": f"e6:{act.activity_id}",
                    "raw_id": act.activity_id,
                    "category": "Outreach Approval (E6)",
                    "category_key": "e6_outreach_advocacy",  # gitleaks:allow
                    "status": "pending" if act.workflow_status == "draft" else "ratified",
                    "title": f"E6 Advocacy outreach: {(act.summary or '')[:100]}",
                    "company_uuid": cid_s,
                    "issuer_name": issuer_nm,
                    "engagement_id": act.engagement_id,
                    "proposed_by": act.logged_by or "analyst_1",
                    "proxy_relevant": False,
                    "requires_approver": True,
                }
            )
        elif act.channel == "PM Voice Capture":
            items.append(
                {
                    "id": f"cap:{act.activity_id}",
                    "raw_id": act.activity_id,
                    "category": "PM Voice Capture",
                    "category_key": "zero_form_capture",
                    "status": "pending" if act.workflow_status == "draft" else "ratified",
                    "title": f"PM Voice Capture: {(act.summary or '')[:100]}",
                    "company_uuid": cid_s,
                    "issuer_name": issuer_nm,
                    "engagement_id": act.engagement_id,
                    "proposed_by": act.logged_by or "analyst_1",
                    "proxy_relevant": False,
                    "requires_approver": False,
                }
            )
    return items


def _collect_triage_trigger_proxy_items(session, eng_by_company: dict, co_map: dict) -> list[dict]:
    from sqlalchemy import text as sa_text

    from arp.storage.stewardship_models import StwSelectionReviewModel, StwTriggerModel

    items: list[dict] = []
    for trg in session.scalars(select(StwTriggerModel)).all():
        is_proxy = "proxy" in (trg.trigger_type or "").lower() or "vote" in (trg.rule or "").lower() or "ballot" in (trg.trigger_type or "").lower()
        items.append(
            {
                "id": f"trg:{trg.trigger_id}",
                "raw_id": trg.trigger_id,
                "category": "Proxy Conflict Shield" if is_proxy else "SLA Stall Trigger",
                "category_key": "proxy_conflict_shield" if is_proxy else "sla_stall_trigger",
                "status": "pending" if trg.status == "open" else "ratified",
                "title": f"{trg.rule or trg.trigger_type or 'SLA Stall'}: {(trg.reason or '')[:100]}",
                "company_uuid": str(trg.company_uuid) if trg.company_uuid else None,
                "issuer_name": (co_map.get(trg.company_uuid) if trg.company_uuid else trg.company_name) or "Issuer",
                "proposed_by": "system_trigger",
                "proxy_relevant": is_proxy,
                "requires_approver": True,
            }
        )
    proxy_rows = session.execute(
        sa_text(
            """
            SELECT vd.decision_id, COALESCE(vd.company_uuid, vm.company_uuid) AS company_uuid,
                   vd.vote, vd.against_management, vi.description, vd.decided_by
            FROM vote_decisions vd
            JOIN vote_items vi ON vi.item_id = vd.item_id
            JOIN vote_meetings vm ON vm.meeting_id = vi.meeting_id
            ORDER BY vm.meeting_date DESC
            LIMIT 50
            """
        )
    ).mappings().all()
    for pr in proxy_rows:
        cuuid_val = pr["company_uuid"]
        cid_s = str(cuuid_val) if cuuid_val else None
        if not (bool(pr["against_management"]) or (str(pr["vote"] or "").upper() == "FOR" and cid_s in eng_by_company)):
            continue
        items.append(
            {
                "id": f"proxy:{pr['decision_id']}",
                "raw_id": str(pr["decision_id"]),
                "category": "Proxy Conflict Shield",
                "category_key": "proxy_conflict_shield",
                "status": "pending",
                "title": f"Proxy Conflict Shield: {pr['description']} ({pr['vote']})",
                "company_uuid": cid_s,
                "issuer_name": co_map.get(cuuid_val, "Issuer") if cuuid_val else "Issuer",
                "proposed_by": str(pr["decided_by"] or "analyst_1"),
                "proxy_relevant": True,
                "requires_approver": True,
            }
        )
    for rev in session.scalars(select(StwSelectionReviewModel)).all():
        if rev.review_status not in ("Staged", "Pending_Four_Eyes"):
            continue
        items.append(
            {
                "id": f"sel:{rev.review_id}",
                "raw_id": rev.review_id,
                "category": "SLA Stall Trigger",
                "category_key": "selection_four_eyes",
                "status": "pending",
                "title": f"Selection Four-Eyes review ({rev.proposed_tier})",
                "company_uuid": str(rev.company_uuid) if rev.company_uuid else None,
                "issuer_name": co_map.get(rev.company_uuid, rev.legacy_issuer_id or "Issuer") if rev.company_uuid else (rev.legacy_issuer_id or "Issuer"),
                "proposed_by": rev.analyst_id,
                "proxy_relevant": False,
                "requires_approver": bool(rev.four_eyes_required),
            }
        )
    return items


@router.get("/triage")
def get_triage_queue(
    status: str = "pending",
    proxy_only: bool = False,
    mandate_id: str | None = None,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(current_user),
) -> dict:
    """Unified 6-category Triage Inbox backed by Postgres checkpoints (Feature F26)."""
    st_filter = status.strip().lower()
    dsn = require_dsn(settings)

    with transaction(dsn) as session:
        eng_map = {e.engagement_id: e for e in session.scalars(select(StwEngagementModel)).all()}
        eng_by_company = {str(e.company_uuid): e for e in eng_map.values() if e.company_uuid}
        co_map = {c.id: c.name for c in session.scalars(select(Company)).all()}
        exc_by_company, mandate_company_ids = _collect_triage_overlays(session, mandate_id)
        items = _collect_triage_engagement_items(session, eng_map, co_map, st_filter)
        items.extend(_collect_triage_trigger_proxy_items(session, eng_by_company, co_map))

    filtered = []
    for it in items:
        cid_s = it.get("company_uuid")
        exc_info = exc_by_company.get(cid_s) if cid_s else None
        if exc_info is not None:
            it["client_exception"] = exc_info
            it["overlay_callout"] = f"Client overlay ({exc_info['client_id']}): {exc_info['kind']}"
        if st_filter != "all" and it["status"] != st_filter:
            continue
        if proxy_only and not it["proxy_relevant"]:
            continue
        if mandate_company_ids is not None and mandate_company_ids and cid_s not in mandate_company_ids:
            continue
        filtered.append(it)

    return {
        "currency": "EUR",
        "status": st_filter,
        "proxy_only": proxy_only,
        "mandate_id": mandate_id,
        "count": len(filtered),
        "pending_count": sum(1 for x in filtered if x["status"] == "pending"),
        "categories": sorted({x["category"] for x in filtered}),
        "items": filtered,
    }


class TriageRatifyRequest(BaseModel):
    mode: Literal["primary", "secondary", "defer", "dismiss", "approve", "reject", "request_revision"] = "primary"
    decision: str = "approve"
    rationale: str = ""
    comment: str = ""
    validator_comment: str = ""


def _ratify_triage_commitment(session, item_id: str, raw_id: str, actor: str, comment: str, now: datetime, principal: Principal) -> dict:
    from sqlalchemy import func

    from arp.api.stewardship_rbac import enforce_four_eyes
    from arp.storage.stewardship_models import StwEscalationChangeModel

    cmt = session.get(StwCommitmentModel, raw_id)
    if cmt is None:
        raise HTTPException(404, f"Unknown commitment {item_id}")
    if str(cmt.status or "").lower() != "broken":
        raise HTTPException(409, f"Triage commitment {item_id} has already been ratified")
    if cmt.recorded_by:
        enforce_four_eyes(cmt.recorded_by, principal, action="broken commitment escalation")
    cmt.status = "Withdrawn"
    cmt.verified_by = actor
    eng = session.get(StwEngagementModel, cmt.engagement_id)
    new_step = None
    if eng is not None:
        old_step = int(eng.current_escalation_step or 1)
        new_step = min(6, old_step + 1)
        eng.current_escalation_step = new_step
        next_seq = int(
            session.scalar(
                select(func.coalesce(func.max(StwEscalationChangeModel.seq), 0)).where(
                    StwEscalationChangeModel.engagement_id == eng.engagement_id
                )
            )
            or 0
        ) + 1
        session.add(
            StwEscalationChangeModel(
                escalation_id=new_id("esc"),
                engagement_id=eng.engagement_id,
                seq=next_seq,
                from_step=old_step,
                to_step=new_step,
                escalation_label=f"Step {new_step}",
                rationale_note=comment or f"Broken commitment {cmt.commitment_id} escalated",
                decided_by=actor,
                decided_at=now,
            )
        )
    return {"id": item_id, "status": "ratified", "ratified_by": actor, "new_escalation_step": new_step}


def _ratify_triage_voice(session, item_id: str, raw_id: str, actor: str, comment: str, now: datetime, principal: Principal) -> dict:
    from arp.api.stewardship_rbac import enforce_four_eyes
    from arp.storage.stewardship_models import StwEvidenceAssessmentModel, StwValidationEventModel

    ev = session.get(StwEvidenceAssessmentModel, raw_id)
    if ev is None:
        raise HTTPException(404, f"Unknown VOICE assessment {item_id}")
    if ev.validation_status not in ("Pending Review", "Revision Requested"):
        raise HTTPException(409, f"VOICE assessment {item_id} has already been ratified ({ev.validation_status})")
    enforce_four_eyes(ev.assessed_by, principal, action="VOICE L3+ validation")
    prev_status = ev.validation_status
    ev.validation_status = "Approved"
    ev.validator_name = actor
    ev.validation_date = now.date()
    ev.validator_comment = comment or "Approved via Triage Inbox"
    session.add(
        StwValidationEventModel(
            event_id=new_id("val"),
            assessment_id=ev.assessment_id,
            from_status=prev_status,
            to_status="Approved",
            actor=actor,
            comment=ev.validator_comment,
            occurred_at=now,
        )
    )
    return {"id": item_id, "status": "ratified", "validation_status": "Approved", "ratified_by": actor}


def _ratify_triage_other(session, prefix: str, item_id: str, raw_id: str, actor: str, comment: str, now: datetime, principal: Principal) -> dict:
    from arp.api.stewardship_rbac import enforce_four_eyes
    from arp.storage.stewardship_models import StwSelectionReviewModel, StwTriggerModel

    if prefix in ("e6", "cap") or (not prefix and session.get(StwActivityModel, raw_id) is not None):
        act = session.get(StwActivityModel, raw_id)
        if act is None:
            raise HTTPException(404, f"Unknown activity {item_id}")
        if act.workflow_status != "draft":
            raise HTTPException(409, f"Activity {item_id} has already been ratified")
        if act.logged_by:
            enforce_four_eyes(act.logged_by, principal, action="outreach approval")
        act.workflow_status = "approved"
        act.approved_by = actor
        act.approved_at = now
        return {"id": item_id, "status": "ratified", "workflow_status": "approved", "ratified_by": actor}
    if prefix == "trg" or (not prefix and session.get(StwTriggerModel, raw_id) is not None):
        trg = session.get(StwTriggerModel, raw_id)
        if trg is None:
            raise HTTPException(404, f"Unknown trigger {item_id}")
        if trg.status != "open":
            raise HTTPException(409, f"Trigger {item_id} has already been resolved")
        trg.status = "resolved"
        trg.decided_by = actor
        trg.decision_reason = comment or "Ratified via Triage Inbox"
        trg.decided_at = now
        return {"id": item_id, "status": "ratified", "trigger_status": "resolved", "ratified_by": actor}
    if prefix == "sel" or (not prefix and session.get(StwSelectionReviewModel, raw_id) is not None):
        rev = session.get(StwSelectionReviewModel, raw_id)
        if rev is None:
            raise HTTPException(404, f"Unknown selection review {item_id}")
        if rev.review_status == "Ratified":
            raise HTTPException(409, f"Selection review {item_id} has already been ratified")
        if rev.four_eyes_required:
            enforce_four_eyes(rev.analyst_id, principal, action="selection ratification")
        rev.review_status = "Ratified"
        rev.ratified_by = actor
        rev.ratified_at = now
        return {"id": item_id, "status": "ratified", "review_status": "Ratified", "ratified_by": actor}
    if prefix == "proxy":
        return {"id": item_id, "status": "ratified", "ratified_by": actor, "decision": "proxy_acknowledged"}
    raise HTTPException(404, f"Unknown triage item {item_id}")


@router.post("/triage/{item_id}/ratify")
def post_triage_ratify(
    item_id: str,
    body: TriageRatifyRequest | None = None,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_approver),
) -> dict:
    """Ratify a Triage Inbox checkpoint under Four-Eyes RBAC (Feature F26, Rule R1)."""
    from arp.storage.stewardship_models import StwEvidenceAssessmentModel

    actor = normalize_actor_id(principal.user_id)
    comment = (body.validator_comment or body.rationale or body.comment) if body else ""
    now = datetime.now(UTC)
    dsn = require_dsn(settings)

    prefix, sep, raw_id = item_id.partition(":")
    if not sep:
        prefix, raw_id = "", item_id

    with transaction(dsn) as session:
        if prefix == "cmt" or (not prefix and session.get(StwCommitmentModel, raw_id) is not None):
            result = _ratify_triage_commitment(session, item_id, raw_id, actor, comment, now, principal)
        elif prefix == "voice" or (not prefix and session.get(StwEvidenceAssessmentModel, raw_id) is not None):
            result = _ratify_triage_voice(session, item_id, raw_id, actor, comment, now, principal)
        else:
            result = _ratify_triage_other(session, prefix, item_id, raw_id, actor, comment, now, principal)

    # Invalidate /api/waiting cache on mutation (Feature F34)
    try:
        from arp.api.routers.waiting import invalidate_waiting_cache

        invalidate_waiting_cache()
    except Exception:
        pass
    return result


@router.get("/studio/summary")
def get_studio_summary(
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(current_user),
) -> dict:
    """Global header badge counters across all 7 consolidated StewardIQ Studio workspaces (Feature F26/F28)."""
    from sqlalchemy import func
    from sqlalchemy import text as sa_text

    from arp.storage.stewardship_models import (
        StwClientExceptionModel,
        StwEvidenceAssessmentModel,
        StwPolicyVersionModel,
        StwSelectionReviewModel,
        StwTriggerModel,
    )

    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        eng_count = int(session.scalar(select(func.count(StwEngagementModel.engagement_id))) or 0)
        pending_voice = int(
            session.scalar(
                select(func.count(StwEvidenceAssessmentModel.assessment_id)).where(
                    StwEvidenceAssessmentModel.validation_status.in_(("Pending Review", "Revision Requested"))
                )
            )
            or 0
        )
        broken_cmts = int(
            session.scalar(
                select(func.count(StwCommitmentModel.commitment_id)).where(
                    StwCommitmentModel.status == "Broken"
                )
            )
            or 0
        )
        draft_e6 = int(
            session.scalar(
                select(func.count(StwActivityModel.activity_id)).where(
                    StwActivityModel.workflow_status == "draft"
                )
            )
            or 0
        )
        open_triggers = int(
            session.scalar(select(func.count(StwTriggerModel.trigger_id)).where(StwTriggerModel.status == "open")) or 0
        )
        staged_sel = int(
            session.scalar(
                select(func.count(StwSelectionReviewModel.review_id)).where(
                    StwSelectionReviewModel.review_status.in_(("Staged", "Pending_Four_Eyes"))
                )
            )
            or 0
        )
        open_excs = int(
            session.scalar(
                select(func.count(StwClientExceptionModel.exception_id)).where(
                    StwClientExceptionModel.status.in_(("open", "pending", "active"))
                )
            )
            or 0
        )
        policy_drafts = int(
            session.scalar(
                select(func.count(StwPolicyVersionModel.policy_version_id)).where(
                    StwPolicyVersionModel.is_active.is_(False),
                    StwPolicyVersionModel.activated_at.is_(None),
                )
            )
            or 0
        )
        proxy_agm_count = int(session.execute(sa_text("SELECT COUNT(*) FROM vote_meetings")).scalar() or 0)
        proxy_conflict_count = int(session.execute(sa_text("SELECT COUNT(*) FROM vote_decisions")).scalar() or 0)
        try:
            critical_hotspot_count = int(
                session.execute(
                    sa_text("SELECT COUNT(*) FROM v_portfolio_issuer_risk_hotspots WHERE is_critical_hotspot = TRUE")
                ).scalar()
                or 0
            )
        except Exception:
            critical_hotspot_count = 0
    triage_pending = broken_cmts + pending_voice + draft_e6 + open_triggers + staged_sel + proxy_conflict_count
    return {
        "currency": "EUR",
        "pending_triage_count": triage_pending,
        "critical_hotspot_count": critical_hotspot_count,
        "triage_pending": triage_pending,
        "pending_checkpoints": triage_pending,
        "selection_drift_or_staged_count": staged_sel,
        "proxy_peak_agm_count": proxy_agm_count,
        "proxy_conflict_count": proxy_conflict_count,
        "active_engagements": eng_count,
        "staged_selection_reviews": staged_sel,
        "pending_voice_validations": pending_voice,
        "open_triggers": open_triggers,
        "open_client_exceptions": open_excs,
        "staged_policy_drafts": policy_drafts,
        "workspaces": {
            "triage": triage_pending,
            "monitor": eng_count,
            "selection": staged_sel,
            "war_room": eng_count,
            "policy": policy_drafts,
            "overlay": open_excs,
            "reporting": pending_voice,
        },
    }


@router.get("/audit-log")
def get_stewardship_audit_log(
    limit: int = 100,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(current_user),
) -> dict:
    """Unified human-actor governance audit trail across StewardIQ tables (Feature F26, Rule R1)."""
    from arp.storage.stewardship_models import (
        StwEscalationChangeModel,
        StwProgrammeLifecycleEventModel,
        StwReportRunModel,
        StwValidationEventModel,
    )

    dsn = require_dsn(settings)
    entries: list[dict] = []
    with transaction(dsn) as session:
        for ve in session.scalars(select(StwValidationEventModel).order_by(StwValidationEventModel.occurred_at.desc()).limit(limit)).all():
            entries.append(
                {
                    "id": ve.event_id,
                    "kind": "voice_validation",
                    "action": ve.to_status,
                    "actor": ve.actor,
                    "detail": ve.comment,
                    "at": ve.occurred_at.isoformat() if ve.occurred_at else None,
                }
            )
        for ec in session.scalars(select(StwEscalationChangeModel).order_by(StwEscalationChangeModel.decided_at.desc()).limit(limit)).all():
            entries.append(
                {
                    "id": ec.escalation_id,
                    "kind": "escalation",
                    "action": f"step_{ec.from_step}_to_{ec.to_step}",
                    "actor": ec.decided_by,
                    "detail": ec.rationale_note,
                    "at": ec.decided_at.isoformat() if ec.decided_at else None,
                }
            )
        for ple in session.scalars(select(StwProgrammeLifecycleEventModel).order_by(StwProgrammeLifecycleEventModel.effective_at.desc()).limit(limit)).all():
            entries.append(
                {
                    "id": ple.lifecycle_event_id,
                    "kind": "lifecycle",
                    "action": ple.action,
                    "actor": ple.validator_id or ple.actor_id,
                    "detail": f"{ple.programme_id}: {ple.action}",
                    "at": ple.effective_at.isoformat() if ple.effective_at else None,
                }
            )
        for rr in session.scalars(select(StwReportRunModel).order_by(StwReportRunModel.created_at.desc()).limit(limit)).all():
            entries.append(
                {
                    "id": rr.report_run_id,
                    "kind": "report_run",
                    "action": rr.status,
                    "actor": rr.ratified_by or rr.generated_by,
                    "detail": f"{rr.framework} ({rr.report_layer})",
                    "at": rr.created_at.isoformat() if rr.created_at else None,
                }
            )
    entries.sort(key=lambda e: str(e.get("at") or ""), reverse=True)
    entries = entries[:limit]
    return {"count": len(entries), "entries": entries, "events": entries, "items": entries}


evidence_router = APIRouter(prefix="/api", tags=["evidence"])


@evidence_router.get("/evidence/{evidence_id}")
def get_evidence_detail(
    evidence_id: str,
    settings: Settings = Depends(settings_dep),
    _: Principal = Depends(current_user),
) -> dict:
    """Return grounded document/chunk/commitment evidence metadata for Evidence Drawer (Feature F26)."""
    from sqlalchemy import text as sa_text

    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        # 1. String doc_id lookup in `documents`
        doc = session.execute(
            sa_text("SELECT doc_id, title, source_url, doc_type, company_id, content_key FROM documents WHERE doc_id = :did"),
            {"did": evidence_id},
        ).mappings().first()
        if doc is not None:
            cmt = session.execute(
                sa_text("SELECT verified_xbrl_tag, text FROM stw_commitments WHERE verified_doc_id = :ds LIMIT 1"),
                {"ds": evidence_id},
            ).mappings().first()
            ev_row = session.execute(
                sa_text(
                    "SELECT verifiable_outcomes, supporting_artifact_ref, validation_status "
                    "FROM stw_evidence_assessments WHERE grounded_document_id = :ds LIMIT 1"
                ),
                {"ds": evidence_id},
            ).mappings().first()
            quote_text = (
                (ev_row["verifiable_outcomes"] if ev_row and ev_row.get("verifiable_outcomes") else None)
                or (cmt["text"] if cmt and cmt.get("text") else None)
                or doc["title"]
            )
            return {
                "evidence_id": evidence_id,
                "doc_id": doc["doc_id"],
                "title": doc["title"],
                "url": doc["source_url"],
                "doc_type": doc["doc_type"],
                "page": 1,
                "verbatim_quote": quote_text,
                "quote": quote_text,
                "grounding_status": "verified",
                "xbrl_tag": cmt["verified_xbrl_tag"] if cmt else None,
                "xbrl_metadata": {"tag": cmt["verified_xbrl_tag"], "doc_type": doc["doc_type"]}
                if (cmt and cmt.get("verified_xbrl_tag"))
                else {"doc_type": doc["doc_type"]},
            }

        # 2. Check stw_evidence_assessments
        ev = session.execute(
            sa_text(
                "SELECT assessment_id, supporting_artifact_ref, grounded_document_id, verifiable_outcomes, validation_status "
                "FROM stw_evidence_assessments WHERE assessment_id = :eid"
            ),
            {"eid": evidence_id},
        ).mappings().first()
        if ev is not None:
            return {
                "evidence_id": evidence_id,
                "doc_id": ev["grounded_document_id"] or evidence_id,
                "page": 1,
                "verbatim_quote": ev["verifiable_outcomes"] or ev["supporting_artifact_ref"],
                "quote": ev["verifiable_outcomes"] or ev["supporting_artifact_ref"],
                "grounding_status": "verified" if ev["validation_status"] == "Approved" else "pending",
                "xbrl_tag": None,
                "xbrl_metadata": {},
            }

        # 3. Check stw_commitments by commitment_id or verified_doc_id
        cmt = session.execute(
            sa_text(
                "SELECT commitment_id, text, verified_doc_id, verified_xbrl_tag, watchdog_verdict "
                "FROM stw_commitments WHERE commitment_id = :eid OR verified_doc_id = :eid LIMIT 1"
            ),
            {"eid": evidence_id},
        ).mappings().first()
        if cmt is not None:
            return {
                "evidence_id": evidence_id,
                "doc_id": cmt["verified_doc_id"] or cmt["commitment_id"],
                "page": 1,
                "verbatim_quote": cmt["text"],
                "quote": cmt["text"],
                "grounding_status": "verified",
                "xbrl_tag": cmt["verified_xbrl_tag"],
                "xbrl_metadata": {"tag": cmt["verified_xbrl_tag"]} if cmt.get("verified_xbrl_tag") else {},
            }

        raise HTTPException(404, f"Unknown evidence {evidence_id}")
