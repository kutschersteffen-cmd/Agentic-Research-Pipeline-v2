"""Kinetic Layer: governed, propose-only write-back actions, `ActionReceipt` and post-approval executors
(`docs/AGENTIC_ARCHITECTURE.md` §1, §2).

Agents and analysts never mutate operational records directly: every state-changing intent is submitted as a typed
`ActionProposal`, checked against role and MNPI (`companies.is_restricted`) guardrails, persisted in
`ontology_action_logs` as `PENDING_APPROVAL`, and requires an independent `approver` to approve or reject.
When approved and an executor is registered for `action_kind`, the executor runs and records `EXECUTED` or `FAILED`.
Platform layer: imports only `arp.platform` and `arp.core`.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import datetime
from enum import StrEnum
from types import MappingProxyType
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from arp.core.auth import ROLE_RANK, Principal, needs_second_person
from arp.platform.semantic.ontology import EntityKind

RiskTier = Literal["low", "medium", "high"]
ApprovalPolicy = Literal["one_click", "two_click_inspect", "four_eyes_opt_in"]


def preview_hash_for(
    action_kind: str,
    target_entity_kind: str,
    target_entity_id: str,
    payload: dict[str, Any],
) -> str:
    """Deterministic SHA-256 fingerprint of an action's inspected payload for 2-click verification."""
    canonical = json.dumps(
        {
            "action_kind": action_kind,
            "target_entity_kind": target_entity_kind,
            "target_entity_id": target_entity_id,
            "payload": payload,
        },
        sort_keys=True,
        default=str,
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]


class ActionKind(StrEnum):
    PROPOSE_FACT_CORRECTION = "propose_fact_correction"
    PROPOSE_ENGAGEMENT_COMMITMENT = "propose_engagement_commitment"
    PROPOSE_ENGAGEMENT_CHANGE = "propose_engagement_change"
    PROPOSE_TAXONOMY_EDIT = "propose_taxonomy_edit"
    PROPOSE_REVIEW_RESOLUTION = "propose_review_resolution"
    PROPOSE_ALERT_ACKNOWLEDGEMENT = "propose_alert_acknowledgement"


class ActionStatus(StrEnum):
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXECUTED = "EXECUTED"
    FAILED = "FAILED"


class ActionProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_kind: ActionKind
    target_entity_kind: EntityKind
    target_entity_id: str = Field(min_length=1, max_length=200)
    company_id: str | None = Field(default=None, max_length=200)
    rationale: str = Field(min_length=1, max_length=2000)
    payload: dict[str, Any] = Field(default_factory=dict)
    evidence_ids: list[str] = Field(default_factory=list, max_length=50)
    skill_id: str | None = Field(default=None, max_length=80)
    exploration_id: str | None = Field(default=None, max_length=80)


class ActionDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(default=None, max_length=1000)


class ActionReceipt(BaseModel):
    action_id: str
    action_kind: ActionKind
    status: ActionStatus
    target_entity_kind: EntityKind
    target_entity_id: str
    company_id: str | None = None
    rationale: str
    payload: dict[str, Any] = Field(default_factory=dict)
    evidence_ids: list[str] = Field(default_factory=list)
    skill_id: str | None = None
    exploration_id: str | None = None
    proposed_by: str
    proposed_at: datetime
    decided_by: str | None = None
    decided_at: datetime | None = None
    decision_note: str | None = None
    execution_result: dict[str, Any] | None = None
    execution_error: str | None = None


class ActionError(Exception):
    """Base error for governed ontology action violations."""


class ActionForbiddenError(ActionError):
    """Caller lacks authority, self-approved, or targeted a restricted (MNPI) issuer."""


class ActionNotFoundError(ActionError):
    """No action receipt exists for the given action_id."""


class ActionConflictError(ActionError):
    """Action is no longer pending approval."""


@runtime_checkable
class ActionStore(Protocol):
    """Persistence port for `ontology_action_logs`."""

    def is_company_restricted(self, company_id: str) -> bool: ...

    def create(self, req: ActionProposal, proposed_by: str) -> ActionReceipt: ...

    def get(self, action_id: str) -> ActionReceipt | None: ...

    def list_actions(
        self, *, status: ActionStatus | None = None, company_id: str | None = None,
        action_kind: ActionKind | None = None, limit: int = 50,
    ) -> list[ActionReceipt]: ...

    def decide(self, action_id: str, status: ActionStatus, decided_by: str, note: str | None) -> ActionReceipt: ...

    def record_execution(
        self, action_id: str, status: ActionStatus, result: dict[str, Any] | None, error: str | None,
    ) -> ActionReceipt: ...


ActionExecutor = Callable[[ActionReceipt, Principal], dict[str, Any]]
_executors: dict[ActionKind, ActionExecutor] = {}


def register_action_executor(kind: ActionKind, executor: ActionExecutor) -> None:
    """Register the post-approval domain executor for one `ActionKind` (called from `wire()`)."""
    _executors[kind] = executor


def action_executors() -> MappingProxyType[ActionKind, ActionExecutor]:
    return MappingProxyType(_executors)


def clear_action_executors() -> None:
    _executors.clear()


def _checked_company_refs(req: ActionProposal) -> list[str]:
    refs: list[str] = []
    if req.company_id:
        refs.append(req.company_id)
    if req.target_entity_kind == EntityKind.COMPANY and req.target_entity_id:
        refs.append(req.target_entity_id)
    for container in (req.payload, req.payload.get("params") if isinstance(req.payload.get("params"), dict) else None):
        if not isinstance(container, dict):
            continue
        single = container.get("company_id")
        if isinstance(single, str) and single.strip():
            refs.append(single.strip())
        many = container.get("company_ids")
        if isinstance(many, list):
            refs.extend(item.strip() for item in many if isinstance(item, str) and item.strip())
    return list(dict.fromkeys(refs))


def propose_action(store: ActionStore, req: ActionProposal, principal: Principal) -> ActionReceipt:
    """Validate authority and MNPI restrictions, then record a `PENDING_APPROVAL` ActionReceipt."""
    if ROLE_RANK.get(principal.role, -1) < ROLE_RANK["analyst"]:
        raise ActionForbiddenError("analyst or approver role is required to propose an ontology action")
    for company_ref in _checked_company_refs(req):
        if store.is_company_restricted(company_ref):
            raise ActionForbiddenError(f"cannot propose write-back actions for restricted (MNPI) company {company_ref}")
    return store.create(req, principal.user_id)


def decide_action(
    store: ActionStore, action_id: str, decision: Literal["approve", "reject"], principal: Principal,
    *, note: str | None = None,
) -> ActionReceipt:
    """Approve or reject a pending ActionReceipt; enforces `approver` role, blocks self-approval, and runs any
    registered post-approval executor for `action_kind`."""
    if ROLE_RANK.get(principal.role, -1) < ROLE_RANK["approver"]:
        raise ActionForbiddenError("approver role is required to decide an ontology action")
    existing = store.get(action_id)
    if existing is None:
        raise ActionNotFoundError(f"unknown action {action_id}")
    if existing.status != ActionStatus.PENDING_APPROVAL:
        raise ActionConflictError(f"action {action_id} is already {existing.status.value}")
    if decision == "approve" and needs_second_person(principal.user_id, [existing.proposed_by], principal.approves_own):
        raise ActionForbiddenError("proposer cannot self-approve an ontology action")
    target_status = ActionStatus.APPROVED if decision == "approve" else ActionStatus.REJECTED
    receipt = store.decide(action_id, target_status, principal.user_id, note)
    if decision != "approve":
        return receipt
    executor = _executors.get(receipt.action_kind)
    if executor is None:
        return receipt
    try:
        outcome = executor(receipt, principal)
    except Exception as exc:  # noqa: BLE001 - executor failure must be audited on the receipt
        return store.record_execution(action_id, ActionStatus.FAILED, None, str(exc)[:1000])
    return store.record_execution(action_id, ActionStatus.EXECUTED, dict(outcome or {}), None)
