"""Declarative Kinetic Action Registry for 1-click (`low`) and 2-click inspect-then-run (`medium`/`high`) execution.

Every registered action declares its domain, risk tier, input schema, preview diff generator, and transactional
executor. Executing an action validates role + MNPI + `preview_hash` (for medium/high risk) and records an
immutable audit entry in `ontology_action_logs` (`ActionStore`). Platform layer: imports only `arp.platform` and `arp.core`.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from arp.core.auth import ROLE_RANK, Principal
from arp.platform import telemetry
from arp.platform.semantic.actions import (
    ActionConflictError,
    ActionForbiddenError,
    ActionKind,
    ActionNotFoundError,
    ActionProposal,
    ActionReceipt,
    ActionStatus,
    ActionStore,
)
from arp.platform.semantic.ontology import EntityKind

RiskTier = Literal["low", "medium", "high"]
ApprovalPolicy = Literal["one_click", "two_click_inspect", "four_eyes_opt_in"]


def preview_hash_for(action_id: str, entity_kind: str, entity_id: str, payload: dict[str, Any]) -> str:
    """Deterministic SHA-256 fingerprint binding an inspected preview to the exact payload executed."""
    canonical = json.dumps(
        {"action_id": action_id, "entity_kind": entity_kind, "entity_id": entity_id, "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]


class ActionDiffItem(BaseModel):
    label: str
    before: str | None = None
    after: str


class ActionPreview(BaseModel):
    action_id: str
    domain: str
    title: str
    summary: str
    risk_tier: RiskTier
    approval_policy: ApprovalPolicy
    target_entity_kind: EntityKind
    target_entity_id: str
    company_id: str | None = None
    preview_hash: str
    estimated_cost_usd: float | None = None
    changes: list[ActionDiffItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    normalized_payload: dict[str, Any] = Field(default_factory=dict)


class ActionCatalogItem(BaseModel):
    action_id: str
    domain: str
    title: str
    description: str
    risk_tier: RiskTier
    approval_policy: ApprovalPolicy
    target_entity_kind: EntityKind
    input_schema: dict[str, Any]


class ActionPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_id: str = Field(min_length=1, max_length=120)
    payload: dict[str, Any] = Field(default_factory=dict)
    rationale: str = Field(default="Requested via Agent OS", min_length=1, max_length=2000)


class ActionExecuteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_id: str = Field(min_length=1, max_length=120)
    payload: dict[str, Any] = Field(default_factory=dict)
    rationale: str = Field(default="Executed via Agent OS", min_length=1, max_length=2000)
    preview_hash: str | None = Field(default=None, max_length=64)
    evidence_ids: list[str] = Field(default_factory=list, max_length=50)
    skill_id: str | None = Field(default=None, max_length=80)


@dataclass(frozen=True)
class ActionDefinition:
    action_id: str
    domain: str
    title: str
    description: str
    risk_tier: RiskTier
    target_entity_kind: EntityKind
    input_model: type[BaseModel]
    preview_fn: Callable[[BaseModel, Principal], dict[str, Any]]
    execute_fn: Callable[[BaseModel, Principal], dict[str, Any]]
    audit_kind: ActionKind = ActionKind.PROPOSE_REVIEW_RESOLUTION
    mnpi_required: bool = False

    @property
    def approval_policy(self) -> ApprovalPolicy:
        return "one_click" if self.risk_tier == "low" else "two_click_inspect"


_registry: dict[str, ActionDefinition] = {}


def register_action_definition(defn: ActionDefinition) -> None:
    """Register one declarative kinetic action (called from `wire()`)."""
    _registry[defn.action_id] = defn


def get_action_definition(action_id: str) -> ActionDefinition:
    defn = _registry.get(action_id)
    if defn is None:
        raise ActionNotFoundError(f"unknown action_id: {action_id}")
    return defn


def list_action_definitions(*, domain: str | None = None) -> list[ActionCatalogItem]:
    items = [
        ActionCatalogItem(
            action_id=d.action_id,
            domain=d.domain,
            title=d.title,
            description=d.description,
            risk_tier=d.risk_tier,
            approval_policy=d.approval_policy,
            target_entity_kind=d.target_entity_kind,
            input_schema=d.input_model.model_json_schema(),
        )
        for d in sorted(_registry.values(), key=lambda x: (x.domain, x.action_id))
        if domain is None or d.domain == domain
    ]
    return items


def clear_action_definitions() -> None:
    _registry.clear()


def _check_mnpi(store: ActionStore, defn: ActionDefinition, company_id: str | None) -> None:
    if company_id and store.is_company_restricted(company_id):
        raise ActionForbiddenError(f"cannot execute {defn.action_id} on restricted (MNPI) company {company_id}")
    if defn.mnpi_required and not company_id:
        raise ActionForbiddenError(f"action {defn.action_id} requires a canonical company_id for MNPI verification")


def preview_action(store: ActionStore, req: ActionPreviewRequest, principal: Principal) -> ActionPreview:
    """Validate inputs, check role + MNPI, compute diff and deterministic `preview_hash` for 2-click inspection."""
    if ROLE_RANK.get(principal.role, -1) < ROLE_RANK["analyst"]:
        raise ActionForbiddenError("analyst or approver role is required to preview actions")
    defn = get_action_definition(req.action_id)
    parsed = defn.input_model.model_validate(req.payload)
    normalized = parsed.model_dump(mode="json")
    info = defn.preview_fn(parsed, principal)
    target_id = str(info.get("target_entity_id") or normalized.get("id") or normalized.get("project_id") or defn.action_id)
    company_id = info.get("company_id") or normalized.get("company_id")
    _check_mnpi(store, defn, company_id)
    changes = [
        c if isinstance(c, ActionDiffItem) else ActionDiffItem(**c)
        for c in (info.get("changes") or [])
    ]
    p_hash = preview_hash_for(defn.action_id, defn.target_entity_kind.value, target_id, normalized)
    return ActionPreview(
        action_id=defn.action_id,
        domain=defn.domain,
        title=info.get("title") or defn.title,
        summary=info.get("summary") or defn.description,
        risk_tier=defn.risk_tier,
        approval_policy=defn.approval_policy,
        target_entity_kind=defn.target_entity_kind,
        target_entity_id=target_id,
        company_id=company_id,
        preview_hash=p_hash,
        estimated_cost_usd=info.get("estimated_cost_usd"),
        changes=changes,
        warnings=list(info.get("warnings") or []),
        normalized_payload=normalized,
    )


def execute_action(store: ActionStore, req: ActionExecuteRequest, principal: Principal) -> ActionReceipt:
    """Execute a registered kinetic action (`1-click` for low risk, `2-click` verified by `preview_hash` for medium/high)."""
    with telemetry.span("semantic.action.execute", action_id=req.action_id, user_id=principal.user_id):
        preview = preview_action(
            store,
            ActionPreviewRequest(action_id=req.action_id, payload=req.payload, rationale=req.rationale),
            principal,
        )
        defn = get_action_definition(req.action_id)
        if defn.risk_tier in ("medium", "high"):
            if not req.preview_hash:
                raise ActionConflictError(
                    f"action {defn.action_id} ({defn.risk_tier} risk) requires 2-click inspection: pass preview_hash from /preview"
                )
            if req.preview_hash != preview.preview_hash:
                raise ActionConflictError("action payload changed since inspection; refresh preview and confirm again")
        parsed = defn.input_model.model_validate(req.payload)
        proposal = ActionProposal(
            action_kind=defn.audit_kind,
            target_entity_kind=defn.target_entity_kind,
            target_entity_id=preview.target_entity_id,
            company_id=preview.company_id,
            rationale=req.rationale,
            payload={"kinetic_action_id": defn.action_id, "risk_tier": defn.risk_tier,
                     "preview_hash": preview.preview_hash, **preview.normalized_payload},
            evidence_ids=req.evidence_ids,
            skill_id=req.skill_id,
        )
        receipt = store.create(proposal, principal.user_id)
        store.decide(
            receipt.action_id,
            ActionStatus.APPROVED,
            principal.user_id,
            f"Inline {defn.approval_policy} execution at {datetime.now(UTC).isoformat()}",
        )
        try:
            outcome = defn.execute_fn(parsed, principal)
        except Exception as exc:  # noqa: BLE001 - executor failure must be recorded on the receipt
            return store.record_execution(receipt.action_id, ActionStatus.FAILED, None, str(exc)[:1000])
        return store.record_execution(receipt.action_id, ActionStatus.EXECUTED, dict(outcome or {}), None)
