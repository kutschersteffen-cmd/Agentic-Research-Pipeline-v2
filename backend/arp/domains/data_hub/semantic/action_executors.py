"""Default post-approval executors for governed ontology actions, persisted in `app_documents` (`JsonDocumentRepo`)."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from arp.config import get_settings
from arp.core.auth import Principal
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import require_dsn
from arp.platform.semantic.actions import ActionKind, ActionReceipt, register_action_executor

_NAMESPACES: dict[ActionKind, str] = {
    ActionKind.PROPOSE_FACT_CORRECTION: "ontology_fact_correction",
    ActionKind.PROPOSE_ENGAGEMENT_COMMITMENT: "ontology_engagement_commitment",
    ActionKind.PROPOSE_TAXONOMY_EDIT: "ontology_taxonomy_edit",
    ActionKind.PROPOSE_REVIEW_RESOLUTION: "ontology_review_resolution",
    ActionKind.PROPOSE_ALERT_ACKNOWLEDGEMENT: "ontology_alert_acknowledgement",
}


def _make_doc_executor(namespace: str):
    def _execute(receipt: ActionReceipt, approver: Principal) -> dict[str, Any]:
        repo = JsonDocumentRepo(require_dsn(get_settings()), namespace)
        record = {
            "action_id": receipt.action_id,
            "action_kind": receipt.action_kind.value,
            "target_entity_kind": receipt.target_entity_kind.value,
            "target_entity_id": receipt.target_entity_id,
            "company_id": receipt.company_id,
            "rationale": receipt.rationale,
            "payload": receipt.payload,
            "evidence_ids": receipt.evidence_ids,
            "proposed_by": receipt.proposed_by,
            "approved_by": approver.user_id,
            "executed_at": datetime.now(UTC).isoformat(),
        }
        repo.put(receipt.action_id, record)
        return {"namespace": namespace, "record_id": receipt.action_id, "applied": True}

    return _execute


def register_default_action_executors() -> None:
    """Register idempotent Postgres-backed post-approval executors for all 5 governed `ActionKind`s."""
    for kind, namespace in _NAMESPACES.items():
        register_action_executor(kind, _make_doc_executor(namespace))
