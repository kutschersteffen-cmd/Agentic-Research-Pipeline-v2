"""Stewardship FIR VOICE & escalation router: escalation studios, 3-Part Evidence Triad, and L3+ Four-Eyes validation."""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import DBAPIError, IntegrityError

from arp.api.auth import Principal
from arp.api.deps import get_engagement_store, get_stream_store, settings_dep
from arp.api.routers._stewardship_common import get_escalation_contexts, stream_or_404
from arp.api.stewardship_rbac import (
    enforce_four_eyes,
    normalize_actor_id,
    require_analyst,
    require_approver,
)
from arp.config import Settings
from arp.db.session import require_dsn, transaction
from arp.stewardship import escalation
from arp.stewardship.policies import PolicyStore
from arp.stewardship.process import StreamStore, client_store, house_escalations
from arp.stewardship.stores.voice_store import PostgresVoiceStore
from arp.storage.postgres_engagement_store import PostgresEngagementStore as EngagementStore
from arp.storage.postgres_models import StwEngagementModel, StwObjectiveModel
from arp.storage.stewardship_models import StwEvidenceAssessmentModel

router = APIRouter(prefix="/api/stewardship", tags=["stewardship"])


# --- Escalation studios ------------------------------------------------------


@router.get("/studio/escalation/recommendations")
def escalation_recommendations(
    settings: Settings = Depends(settings_dep),
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> dict:
    """What the active escalation rules recommend for every open engagement (sample and live)."""
    ctxs = get_escalation_contexts(settings, streams, engagements)
    return {"recommendations": house_escalations(streams.root, ctxs)}


class EscalationPreviewRequest(BaseModel):
    graph: dict


@router.post("/studio/escalation/preview")
def post_escalation_preview(
    body: EscalationPreviewRequest,
    settings: Settings = Depends(settings_dep),
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> dict:
    try:
        ctxs = get_escalation_contexts(settings, streams, engagements)
        return escalation.preview(body.graph, PolicyStore(streams.root).active("escalation_rules"), ctxs)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(422, f"The escalation rules do not run: {exc}") from exc


@router.get("/studio/escalation/client-example")
def client_escalation_example() -> dict:
    """An example client escalation graph (stricter on climate for CLTI laggards)."""
    return escalation.load_client_example()


@router.post("/streams/{stream_id}/studio/escalation/preview")
def post_client_escalation_preview(
    stream_id: str,
    body: EscalationPreviewRequest,
    settings: Settings = Depends(settings_dep),
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> dict:
    stream_or_404(streams, stream_id)
    ctxs = get_escalation_contexts(settings, streams, engagements)
    house = house_escalations(streams.root, ctxs)
    try:
        return escalation.client_preview(
            body.graph, client_store(streams.root, stream_id).active("escalation_rules"), ctxs, house
        )
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(422, f"The escalation rules do not run: {exc}") from exc


# --- StewardIQ M1: FIR VOICE 3-Part Evidence Triad & L3+ Validation Gate -----


class VoiceAssessmentRequest(BaseModel):
    case_id: str
    objective_id: str
    assessment_date: date
    investor_described_outputs: str
    company_acknowledgment: str | None = None
    verifiable_outcomes: str
    external_confounders: str = ""
    influence_level: int = Field(ge=1, le=5)
    influence_rationale: str
    supporting_artifact_ref: str
    grounded_document_id: str | None = None
    validation_status: str | None = None


@router.post("/voice/assessments")
def post_voice_assessment(
    body: VoiceAssessmentRequest,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_analyst),
) -> dict:
    """Record an append-only FIR VOICE 3-Part Evidence Triad assessment (Rules R1 & R7)."""
    actor = normalize_actor_id(principal.user_id)
    dsn = require_dsn(settings)

    with transaction(dsn) as session:
        eng = session.get(StwEngagementModel, body.case_id)
        if eng is None:
            raise HTTPException(404, f"Unknown engagement case {body.case_id}")
        obj = session.get(StwObjectiveModel, body.objective_id)
        if obj is None or obj.engagement_id != body.case_id:
            raise HTTPException(404, f"Unknown objective {body.objective_id} for case {body.case_id}")
        if body.influence_level > eng.max_allowed_influence:
            raise HTTPException(
                422,
                f"Influence level L{body.influence_level} exceeds coalition role cap L{eng.max_allowed_influence} "
                f"for role {eng.coalition_role!r}",
            )

    if body.influence_level >= 3 and not body.external_confounders.strip():
        raise HTTPException(422, "external_confounders is required for L3+ FIR VOICE assessments")
    if body.influence_level >= 3 and body.validation_status is not None and body.validation_status.strip().lower() == "not required":
        raise HTTPException(422, "validation_status 'Not Required' is forbidden for L3+ FIR VOICE assessments")

    store = PostgresVoiceStore(dsn)
    try:
        out = store.create_assessment(
            objective_id=body.objective_id,
            engagement_id=body.case_id,
            assessment_date=body.assessment_date,
            assessed_by=actor,
            investor_described_outputs=body.investor_described_outputs,
            company_acknowledgment=body.company_acknowledgment,
            verifiable_outcomes=body.verifiable_outcomes,
            external_confounders=body.external_confounders,
            supporting_artifact_ref=body.supporting_artifact_ref,
            grounded_document_id=body.grounded_document_id,
            influence_level=body.influence_level,
            influence_rationale=body.influence_rationale,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (IntegrityError, DBAPIError) as exc:
        raise HTTPException(422, str(getattr(exc, "orig", exc))) from exc

    from arp.api.routers.waiting import invalidate_waiting_cache

    invalidate_waiting_cache()
    return out


class VoiceValidationRequest(BaseModel):
    decision: Literal["Approved", "Revision Requested"]
    validator_comment: str | None = None


@router.post("/voice/{assessment_id}/validate")
def post_voice_validate(
    assessment_id: str,
    body: VoiceValidationRequest,
    settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_approver),
) -> dict:
    """Approver Four-Eyes validation for FIR VOICE L3+ claims (validator != assessed_by)."""
    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        existing = session.get(StwEvidenceAssessmentModel, assessment_id)
        if existing is None:
            raise HTTPException(404, f"Unknown assessment {assessment_id}")
        assessed_by = existing.assessed_by

    validator = enforce_four_eyes(assessed_by, principal, action="FIR VOICE validation")
    store = PostgresVoiceStore(dsn)
    try:
        out = store.validate_assessment(
            assessment_id=assessment_id,
            decision=body.decision,
            validator_name=validator,
            validator_comment=body.validator_comment,
        )
    except KeyError as exc:
        raise HTTPException(404, f"Unknown assessment {assessment_id}") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    from arp.api.routers.waiting import invalidate_waiting_cache

    invalidate_waiting_cache()
    return out
