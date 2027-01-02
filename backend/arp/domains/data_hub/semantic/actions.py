"""Postgres adapter for `ontology_action_logs` (`ActionStore` port)."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from arp.db import models as m
from arp.db.agent_models import OntologyActionLog
from arp.db.session import transaction
from arp.platform.semantic.actions import (
    ActionConflictError,
    ActionKind,
    ActionNotFoundError,
    ActionProposal,
    ActionReceipt,
    ActionStatus,
)
from arp.platform.semantic.ontology import EntityKind


def _to_receipt(row: OntologyActionLog) -> ActionReceipt:
    return ActionReceipt(
        action_id=row.action_id,
        action_kind=ActionKind(row.action_kind),
        status=ActionStatus(row.status),
        target_entity_kind=EntityKind(row.target_entity_kind),
        target_entity_id=row.target_entity_id,
        company_id=row.company_id,
        rationale=row.rationale,
        payload=dict(row.payload_json or {}),
        evidence_ids=list(row.evidence_ids or []),
        skill_id=row.skill_id,
        exploration_id=row.exploration_id,
        proposed_by=row.proposed_by,
        proposed_at=row.proposed_at,
        decided_by=row.decided_by,
        decided_at=row.decided_at,
        decision_note=row.decision_note,
        execution_result=dict(row.execution_result_json) if row.execution_result_json is not None else None,
        execution_error=row.execution_error,
    )


class PostgresActionStore:
    """Data Hub persistence adapter for governed ontology action proposals and approvals."""

    def is_company_restricted(self, company_id: str) -> bool:
        from arp.db.company_view import resolve_ref

        cid: uuid.UUID | None = None
        try:
            cid = uuid.UUID(company_id)
        except ValueError:
            cid = None
        with transaction() as session:
            if cid is None and hasattr(session, "execute"):
                cid = resolve_ref(session, company_id)
            if cid is None:
                return False
            company = session.get(m.Company, cid)
            return bool(company and company.is_restricted)

    def create(self, req: ActionProposal, proposed_by: str) -> ActionReceipt:
        now = datetime.now(UTC)
        row = OntologyActionLog(
            action_id=f"act_{uuid.uuid4().hex}",
            action_kind=req.action_kind.value,
            status=ActionStatus.PENDING_APPROVAL.value,
            target_entity_kind=req.target_entity_kind.value,
            target_entity_id=req.target_entity_id,
            company_id=req.company_id,
            rationale=req.rationale,
            payload_json=dict(req.payload),
            evidence_ids=list(req.evidence_ids),
            skill_id=req.skill_id,
            exploration_id=req.exploration_id,
            proposed_by=proposed_by,
            proposed_at=now,
        )
        with transaction() as session:
            session.add(row)
            session.flush()
            return _to_receipt(row)

    def get(self, action_id: str) -> ActionReceipt | None:
        with transaction() as session:
            row = session.get(OntologyActionLog, action_id)
            return _to_receipt(row) if row is not None else None

    def list_actions(
        self, *, status: ActionStatus | None = None, company_id: str | None = None,
        action_kind: ActionKind | None = None, limit: int = 50,
    ) -> list[ActionReceipt]:
        stmt = select(OntologyActionLog).order_by(OntologyActionLog.proposed_at.desc()).limit(max(1, min(limit, 200)))
        if status is not None:
            stmt = stmt.where(OntologyActionLog.status == status.value)
        if company_id is not None:
            stmt = stmt.where(OntologyActionLog.company_id == company_id)
        if action_kind is not None:
            stmt = stmt.where(OntologyActionLog.action_kind == action_kind.value)
        with transaction() as session:
            return [_to_receipt(r) for r in session.scalars(stmt)]

    def decide(self, action_id: str, status: ActionStatus, decided_by: str, note: str | None) -> ActionReceipt:
        with transaction() as session:
            row = session.get(OntologyActionLog, action_id)
            if row is None:
                raise ActionNotFoundError(f"unknown action {action_id}")
            if row.status != ActionStatus.PENDING_APPROVAL.value:
                raise ActionConflictError(f"action {action_id} is already {row.status}")
            row.status = status.value
            row.decided_by = decided_by
            row.decided_at = datetime.now(UTC)
            row.decision_note = note
            session.flush()
            return _to_receipt(row)

    def record_execution(
        self, action_id: str, status: ActionStatus, result: dict[str, Any] | None, error: str | None,
    ) -> ActionReceipt:
        with transaction() as session:
            row = session.get(OntologyActionLog, action_id)
            if row is None:
                raise ActionNotFoundError(f"unknown action {action_id}")
            row.status = status.value
            row.execution_result_json = result
            row.execution_error = error
            session.flush()
            return _to_receipt(row)
