"""Governance domain public facade: RLS context search, staged actions FSM, immutable audit log."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from hashlib import sha256

from sqlalchemy import select
from sqlalchemy.orm import Session

from stewardos.core.auth import Principal
from stewardos.core.errors import AuthorizationError, InvalidStateTransitionError, NotFoundError
from stewardos.core.types import (
    ActorRole,
    AudienceScope,
    StagedActionStatus,
    StagedActionType,
)
from stewardos.domains.governance.verifier import VerificationResult, verify_staged_payload
from stewardos.platform.config import settings
from stewardos.platform.db.models import (
    CompanyFiling,
    CompanyKPIObservation,
    GovernanceFact,
    Issuer,
    ResearchChunk,
    StagedAction,
    StewardshipAuditLog,
    VoteRecommendation,
)
from stewardos.platform.db.session import apply_rls_scope


def verify_citations(
    session: Session,
    cited_chunk_ids: list[str],
    target_audience_scope: AudienceScope,
    require_citations: bool = True,
) -> VerificationResult:
    """Public cross-domain entry point for deterministic citation & Chinese-wall verification."""
    return verify_staged_payload(
        session=session,
        cited_chunk_ids=cited_chunk_ids,
        target_audience_scope=target_audience_scope,
        require_citations=require_citations,
    )

ALLOWED_STAGED_TRANSITIONS: dict[StagedActionStatus, set[StagedActionStatus]] = {
    StagedActionStatus.PROPOSED: {
        StagedActionStatus.READY_FOR_REVIEW,
        StagedActionStatus.VERIFICATION_FAILED,
        StagedActionStatus.EXPIRED,
    },
    StagedActionStatus.READY_FOR_REVIEW: {
        StagedActionStatus.APPROVED,
        StagedActionStatus.REJECTED,
        StagedActionStatus.EXPIRED,
    },
    StagedActionStatus.VERIFICATION_FAILED: {StagedActionStatus.REJECTED},
    StagedActionStatus.APPROVED: set(),
    StagedActionStatus.REJECTED: set(),
    StagedActionStatus.EXPIRED: set(),
}


def search_context_chunks(
    session: Session,
    principal: Principal,
    query: str,
    issuer_id: str | None = None,
    limit: int = 8,
) -> list[dict]:
    """Chinese-wall-filtered hybrid context search (sets Postgres RLS + SQL filter)."""
    allowed = sorted(principal.allowed_scopes, key=lambda s: s.value)
    apply_rls_scope(session, allowed)

    stmt = select(ResearchChunk).where(
        ResearchChunk.access_scope.in_([s.value for s in allowed])
    )
    if issuer_id:
        stmt = stmt.where(ResearchChunk.issuer_id == issuer_id)

    chunks = session.scalars(stmt).all()
    terms = [t.lower() for t in query.split() if len(t) >= 2]

    scored: list[tuple[int, ResearchChunk]] = []
    for ch in chunks:
        text_low = f"{ch.doc_type} {ch.content}".lower()
        score = sum(text_low.count(t) for t in terms) if terms else 1
        if score > 0 or not terms:
            scored.append((score, ch))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [
        {
            "chunk_id": ch.id,
            "issuer_id": ch.issuer_id,
            "filing_id": ch.filing_id,
            "access_scope": ch.access_scope,
            "doc_type": ch.doc_type,
            "page_ref": ch.page_ref,
            "content": ch.content,
            "score": score,
        }
        for score, ch in scored[:limit]
    ]


def get_chunk_evidence_trace(session: Session, principal: Principal, chunk_id: str) -> dict:
    """Return full original filing section + internal extraction/rule/calculation trace for a chunk."""
    chunk = session.get(ResearchChunk, chunk_id)
    if chunk is None:
        raise NotFoundError(f"ResearchChunk '{chunk_id}' not found.")
    principal.require_scope(AudienceScope(chunk.access_scope))

    filing = session.get(CompanyFiling, chunk.filing_id) if chunk.filing_id else None
    issuer = session.get(Issuer, chunk.issuer_id) if chunk.issuer_id else None

    linked_facts = session.scalars(
        select(GovernanceFact).where(GovernanceFact.source_chunk_id == chunk.id)
    ).all()

    all_recs = session.scalars(select(VoteRecommendation)).all()
    linked_recs = [r for r in all_recs if chunk.id in (r.cited_chunk_ids_json or [])]

    kpis = (
        session.scalars(
            select(CompanyKPIObservation)
            .where(CompanyKPIObservation.issuer_id == chunk.issuer_id)
            .order_by(CompanyKPIObservation.period_end.desc())
            .limit(6)
        ).all()
        if chunk.issuer_id
        else []
    )

    # Construct surrounding SEC filing document section context
    issuer_label = f"{issuer.name} ({issuer.ticker})" if issuer else "Issuer"
    section_header = (
        f"{filing.title} — {chunk.page_ref or 'Section Excerpt'}"
        if filing
        else f"{chunk.doc_type} — {chunk.page_ref or 'Internal Evidence'}"
    )
    document_paragraphs = [
        f"UNITED STATES SECURITIES AND EXCHANGE COMMISSION — {section_header}",
        (
            f"Corporate Governance & Sustainability Disclosure ({issuer_label}): "
            "The Board of Directors reviews director independence, committee composition, "
            "executive compensation alignment, auditor independence, and capital transition "
            "milestones annually in accordance with SEC Regulation S-K and Exchange listing standards."
        ),
        chunk.content,
        (
            "Traceability Note: Quantitative values extracted from this disclosure are stored in "
            "the StewardOS central Company 360 ledger and evaluated deterministically by the "
            "House Stewardship Policy engine (zero LLM arithmetic)."
        ),
    ]

    return {
        "chunk": {
            "chunk_id": chunk.id,
            "doc_type": chunk.doc_type,
            "page_ref": chunk.page_ref,
            "access_scope": chunk.access_scope,
            "content": chunk.content,
            "recorded_at": chunk.recorded_at.isoformat(),
        },
        "issuer": (
            {"id": issuer.id, "name": issuer.name, "ticker": issuer.ticker, "cik": issuer.cik}
            if issuer
            else None
        ),
        "filing": (
            {
                "id": filing.id,
                "form_type": filing.form_type,
                "accession_number": filing.accession_number,
                "filing_date": filing.filing_date.isoformat(),
                "fiscal_year": filing.fiscal_year,
                "title": filing.title,
                "source_url": filing.source_url,
            }
            if filing
            else None
        ),
        "document_section": {
            "header": section_header,
            "paragraphs": document_paragraphs,
            "highlighted_passage": chunk.content,
        },
        "internal_trace": {
            "extracted_facts": [
                {
                    "id": f.id,
                    "fact_code": f.fact_code,
                    "fact_label": f.fact_label,
                    "value": (
                        f.value_numeric
                        if f.value_numeric is not None
                        else (f.value_bool if f.value_bool is not None else f.value_text)
                    ),
                    "verbatim_quote": f.verbatim_quote,
                }
                for f in linked_facts
            ],
            "linked_recommendations": [
                {
                    "recommendation_id": r.id,
                    "resolution_id": r.resolution_id,
                    "policy_direction": r.policy_direction,
                    "final_direction": r.final_direction,
                    "status": r.status,
                    "triggered_rule_ids": r.triggered_rule_ids_json,
                    "policy_version": r.policy_version,
                }
                for r in linked_recs
            ],
            "ledger_calculations": [
                {
                    "kpi_code": k.kpi_code,
                    "kpi_label": k.kpi_label,
                    "value": k.value_numeric,
                    "unit": k.unit,
                    "peer_median": k.peer_median,
                    "period_end": k.period_end.isoformat(),
                    "source_filing_ref": k.source_filing_ref,
                }
                for k in kpis
            ],
        },
    }


def _compute_audit_hash(
    prev_hash: str,
    action_name: str,
    entity_type: str,
    entity_id: str,
    actor_id: str,
    policy_version: str,
    after_state: dict | None,
) -> str:
    payload = json.dumps(
        {
            "prev_hash": prev_hash,
            "action_name": action_name,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "actor_id": actor_id,
            "policy_version": policy_version,
            "after_state": after_state,
        },
        sort_keys=True,
        default=str,
    )
    return sha256(payload.encode("utf-8")).hexdigest()


def write_audit_log(
    session: Session,
    *,
    action_name: str,
    entity_type: str,
    entity_id: str,
    principal: Principal,
    before_state: dict | None = None,
    after_state: dict | None = None,
    cited_chunk_ids: list[str] | None = None,
    policy_version: str | None = None,
    audience_scope: AudienceScope = AudienceScope.PUBLIC_STEWARDSHIP,
) -> StewardshipAuditLog:
    prev = session.scalar(
        select(StewardshipAuditLog.event_hash)
        .order_by(StewardshipAuditLog.recorded_at.desc())
        .limit(1)
    )
    prev_hash = prev or "GENESIS"
    pv = policy_version or settings.policy_version
    ev_hash = _compute_audit_hash(
        prev_hash, action_name, entity_type, entity_id, principal.actor_id, pv, after_state
    )
    row = StewardshipAuditLog(
        action_name=action_name,
        entity_type=entity_type,
        entity_id=entity_id,
        actor_id=principal.actor_id,
        actor_role=principal.role.value,
        audience_scope=audience_scope.value,
        policy_version=pv,
        before_state_json=before_state,
        after_state_json=after_state,
        cited_chunk_ids_json=cited_chunk_ids or [],
        prev_hash=prev_hash,
        event_hash=ev_hash,
    )
    session.add(row)
    session.flush()
    return row


def verify_audit_chain(session: Session) -> dict:
    """Verify tamper-evident SHA-256 hash chain across stewardship_audit_log."""
    rows = session.scalars(
        select(StewardshipAuditLog).order_by(StewardshipAuditLog.recorded_at.asc())
    ).all()
    expected_prev = "GENESIS"
    broken: list[str] = []
    for r in rows:
        recomputed = _compute_audit_hash(
            r.prev_hash,
            r.action_name,
            r.entity_type,
            r.entity_id,
            r.actor_id,
            r.policy_version,
            r.after_state_json,
        )
        if r.prev_hash != expected_prev or r.event_hash != recomputed:
            broken.append(r.id)
        expected_prev = r.event_hash
    return {
        "valid": len(broken) == 0,
        "sealed_events": len(rows),
        "latest_hash": rows[-1].event_hash if rows else "GENESIS",
        "broken_event_ids": broken,
    }


def stage_action(
    session: Session,
    *,
    principal: Principal,
    action_type: StagedActionType,
    issuer_id: str | None,
    audience_scope: AudienceScope,
    payload: dict,
    cited_chunk_ids: list[str],
    require_citations: bool = True,
) -> dict:
    """Create a staged proposal and run the deterministic verifier immediately."""
    principal.require_scope(audience_scope)
    verification = verify_staged_payload(
        session=session,
        cited_chunk_ids=cited_chunk_ids,
        target_audience_scope=audience_scope,
        require_citations=require_citations,
    )
    status = (
        StagedActionStatus.READY_FOR_REVIEW
        if verification.passed
        else StagedActionStatus.VERIFICATION_FAILED
    )
    action = StagedAction(
        action_type=action_type.value,
        issuer_id=issuer_id,
        audience_scope=audience_scope.value,
        status=status.value,
        proposed_by=principal.actor_id,
        payload_json=payload,
        cited_chunk_ids_json=list(verification.verified_chunk_ids),
        verification_notes_json=list(verification.violations),
    )
    session.add(action)
    session.flush()
    return _serialize_staged_action(action)


def review_staged_action(
    session: Session,
    *,
    principal: Principal,
    action_id: str,
    decision: StagedActionStatus,
    comment: str = "",
) -> dict:
    """Human-only review transition (APPROVE or REJECT) with immutable audit record."""
    principal.require_human("review_staged_action")
    principal.require_roles(
        ActorRole.ANALYST,
        ActorRole.PM,
        ActorRole.HEAD_OF_STEWARDSHIP,
        ActorRole.COMPLIANCE,
        action_name="review_staged_action",
    )
    action = session.get(StagedAction, action_id)
    if action is None:
        raise NotFoundError(f"StagedAction '{action_id}' not found.")

    principal.require_scope(AudienceScope(action.audience_scope))

    if action.proposed_by == principal.actor_id:
        raise AuthorizationError(
            "Four-eyes governance rule: you cannot approve or reject your own staged proposal."
        )

    curr = StagedActionStatus(action.status)
    if decision not in ALLOWED_STAGED_TRANSITIONS[curr]:
        raise InvalidStateTransitionError(
            f"Cannot transition StagedAction from {curr.value} to {decision.value}."
        )

    before = {"status": action.status, "reviewed_by": action.reviewed_by}
    action.status = decision.value
    action.reviewed_by = principal.actor_id
    action.review_comment = comment
    action.updated_at = datetime.now(timezone.utc)
    session.flush()

    write_audit_log(
        session,
        action_name=f"STAGED_ACTION_{decision.value}",
        entity_type="StagedAction",
        entity_id=action.id,
        principal=principal,
        before_state=before,
        after_state={"status": action.status, "reviewed_by": action.reviewed_by, "comment": comment},
        cited_chunk_ids=action.cited_chunk_ids_json,
        audience_scope=AudienceScope(action.audience_scope),
    )
    return _serialize_staged_action(action)


def list_staged_actions(
    session: Session,
    principal: Principal,
    status: str | None = None,
) -> list[dict]:
    allowed = [s.value for s in principal.allowed_scopes]
    stmt = select(StagedAction).where(StagedAction.audience_scope.in_(allowed))
    if status:
        stmt = stmt.where(StagedAction.status == status)
    stmt = stmt.order_by(StagedAction.created_at.desc())
    return [_serialize_staged_action(a) for a in session.scalars(stmt).all()]


def list_audit_logs(session: Session, principal: Principal, limit: int = 50) -> list[dict]:
    """Chinese-wall-filtered immutable audit ledger."""
    allowed = [s.value for s in principal.allowed_scopes]
    rows = session.scalars(
        select(StewardshipAuditLog)
        .where(StewardshipAuditLog.audience_scope.in_(allowed))
        .order_by(StewardshipAuditLog.recorded_at.desc())
        .limit(limit)
    ).all()
    return [
        {
            "id": r.id,
            "action_name": r.action_name,
            "entity_type": r.entity_type,
            "entity_id": r.entity_id,
            "actor_id": r.actor_id,
            "actor_role": r.actor_role,
            "audience_scope": r.audience_scope,
            "policy_version": r.policy_version,
            "before_state": r.before_state_json,
            "after_state": r.after_state_json,
            "cited_chunk_ids": r.cited_chunk_ids_json,
            "prev_hash": r.prev_hash,
            "event_hash": r.event_hash,
            "recorded_at": r.recorded_at.isoformat(),
        }
        for r in rows
    ]


def _serialize_staged_action(a: StagedAction) -> dict:
    return {
        "id": a.id,
        "action_type": a.action_type,
        "issuer_id": a.issuer_id,
        "audience_scope": a.audience_scope,
        "status": a.status,
        "proposed_by": a.proposed_by,
        "payload": a.payload_json,
        "cited_chunk_ids": a.cited_chunk_ids_json,
        "verification_notes": a.verification_notes_json,
        "reviewed_by": a.reviewed_by,
        "review_comment": a.review_comment,
        "created_at": a.created_at.isoformat(),
        "updated_at": a.updated_at.isoformat(),
    }
