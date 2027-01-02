"""Declarative Kinetic Action Registry for 1-click (`low`) and 2-click inspect-then-run (`medium`/`high`) execution.

Every registered action declares its domain, risk tier, input schema, preview diff generator, and transactional
executor. Executing an action validates role + MNPI (including nested payload/params) + state-bound `preview_hash`
(for medium/high risk) + optional `idempotency_key`, and records an immutable audit entry in `ontology_action_logs`.
"""

from __future__ import annotations

import hashlib
import json
import threading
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


def preview_hash_for(
    action_id: str,
    entity_kind: str,
    entity_id: str,
    payload: dict[str, Any],
    changes: list[dict[str, Any]] | None = None,
) -> str:
    """Deterministic SHA-256 fingerprint binding an inspected preview (inputs + server `before`/`after` state)."""
    canonical = json.dumps(
        {
            "action_id": action_id,
            "entity_kind": entity_kind,
            "entity_id": entity_id,
            "payload": payload,
            "changes": changes or [],
        },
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
    preview_hash: str
    estimated_cost_usd: float = 0.0
    changes: list[ActionDiffItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ActionSpecSummary(BaseModel):
    action_id: str
    domain: str
    title: str
    description: str
    risk_tier: RiskTier
    approval_policy: ApprovalPolicy
    required_role: str
    input_schema: dict[str, Any] = Field(default_factory=dict)


class ActionPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_id: str = Field(min_length=1, max_length=120)
    payload: dict[str, Any] = Field(default_factory=dict)


class ActionExecuteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_id: str = Field(min_length=1, max_length=120)
    payload: dict[str, Any] = Field(default_factory=dict)
    preview_hash: str | None = Field(default=None, max_length=64)
    rationale: str | None = Field(default=None, max_length=2000)
    idempotency_key: str | None = Field(default=None, max_length=128)
    four_eyes: bool = False


@dataclass(frozen=True)
class ActionDefinition:
    """Declarative specification of one platform/domain Kinetic Action."""

    action_id: str
    domain: str
    title: str
    description: str
    risk_tier: RiskTier
    required_role: str
    target_entity_kind: EntityKind
    input_model: type[BaseModel]
    preview_fn: Callable[[BaseModel, Principal], tuple[str, list[ActionDiffItem], list[str], float, str | None]]
    execute_fn: Callable[[BaseModel, Principal], dict[str, Any]]
    action_kind: ActionKind = ActionKind.PROPOSE_ENGAGEMENT_CHANGE

    @property
    def approval_policy(self) -> ApprovalPolicy:
        return "one_click" if self.risk_tier == "low" else "two_click_inspect"


_ACTIONS: dict[str, ActionDefinition] = {}
_IDEMPOTENCY_LOCK = threading.Lock()
_IDEMPOTENCY_CACHE: dict[tuple[str, str, str], ActionReceipt] = {}


def _load_idempotent(store: ActionStore, user_id: str, action_id: str, key: str) -> ActionReceipt | None:
    cache_key = (user_id, action_id, key)
    with _IDEMPOTENCY_LOCK:
        if cache_key in _IDEMPOTENCY_CACHE:
            return _IDEMPOTENCY_CACHE[cache_key]
    for item in store.list_actions(limit=200):
        if (
            item.proposed_by == user_id
            and isinstance(item.payload, dict)
            and item.payload.get("action_id") == action_id
            and item.payload.get("idempotency_key") == key
        ):
            with _IDEMPOTENCY_LOCK:
                _IDEMPOTENCY_CACHE[cache_key] = item
            return item
    return None


def _save_idempotent(user_id: str, action_id: str, key: str, receipt: ActionReceipt) -> None:
    with _IDEMPOTENCY_LOCK:
        _IDEMPOTENCY_CACHE[(user_id, action_id, key)] = receipt


def register_action(definition: ActionDefinition) -> None:
    _ACTIONS[definition.action_id] = definition


def get_action(action_id: str) -> ActionDefinition:
    defn = _ACTIONS.get(action_id)
    if defn is None:
        raise ActionNotFoundError(f"Unknown kinetic action: {action_id}")
    return defn


def list_actions(*, domain: str | None = None) -> list[ActionSpecSummary]:
    out: list[ActionSpecSummary] = []
    for defn in sorted(_ACTIONS.values(), key=lambda d: (d.domain, d.action_id)):
        if domain and defn.domain != domain:
            continue
        out.append(ActionSpecSummary(
            action_id=defn.action_id,
            domain=defn.domain,
            title=defn.title,
            description=defn.description,
            risk_tier=defn.risk_tier,
            approval_policy=defn.approval_policy,
            required_role=defn.required_role,
            input_schema=defn.input_model.model_json_schema(),
        ))
    return out


def _check_authority(defn: ActionDefinition, principal: Principal) -> None:
    needed = max(ROLE_RANK.get(defn.required_role, ROLE_RANK["analyst"]), ROLE_RANK["analyst"])
    if defn.risk_tier == "high":
        needed = max(needed, ROLE_RANK["approver"])
    if ROLE_RANK.get(principal.role, -1) < needed:
        role_name = "approver" if needed >= ROLE_RANK["approver"] else defn.required_role
        raise ActionForbiddenError(f"Role {role_name!r} or higher is required for action {defn.action_id}")


def _extract_company_refs(company_id: str | None, normalized: dict[str, Any]) -> list[str]:
    refs: list[str] = []
    if company_id:
        refs.append(company_id)
    for container in (normalized, normalized.get("params") if isinstance(normalized.get("params"), dict) else None):
        if not isinstance(container, dict):
            continue
        single = container.get("company_id")
        if isinstance(single, str) and single.strip():
            refs.append(single.strip())
        many = container.get("company_ids")
        if isinstance(many, list):
            refs.extend(item.strip() for item in many if isinstance(item, str) and item.strip())
    return list(dict.fromkeys(refs))


def _check_mnpi(store: ActionStore, company_id: str | None, normalized: dict[str, Any]) -> None:
    for ref in _extract_company_refs(company_id, normalized):
        if store.is_company_restricted(ref):
            raise ActionForbiddenError(f"Cannot execute action on restricted (MNPI) company {ref}")


def _compute_preview(
    store: ActionStore, defn: ActionDefinition, payload: dict[str, Any], principal: Principal,
) -> tuple[BaseModel, dict[str, Any], ActionPreview, str | None]:
    _check_authority(defn, principal)
    parsed = defn.input_model.model_validate(payload)
    normalized = parsed.model_dump(mode="json")
    summary, changes, warnings, cost_usd, company_id = defn.preview_fn(parsed, principal)
    _check_mnpi(store, company_id, normalized)
    target_id = company_id or defn.action_id
    diff_dicts = [c.model_dump(mode="json") for c in changes]
    p_hash = preview_hash_for(defn.action_id, defn.target_entity_kind.value, target_id, normalized, diff_dicts)
    preview = ActionPreview(
        action_id=defn.action_id,
        domain=defn.domain,
        title=defn.title,
        summary=summary,
        risk_tier=defn.risk_tier,
        approval_policy=defn.approval_policy,
        preview_hash=p_hash,
        estimated_cost_usd=cost_usd,
        changes=changes,
        warnings=warnings,
    )
    return parsed, normalized, preview, company_id


def preview_action(store: ActionStore, req: ActionPreviewRequest, principal: Principal) -> ActionPreview:
    """Dry-run an action, enforce role & MNPI checks, and return a deterministic state-bound `preview_hash`."""
    defn = get_action(req.action_id)
    _, _, preview, _ = _compute_preview(store, defn, req.payload, principal)
    return preview


def execute_action(store: ActionStore, req: ActionExecuteRequest, principal: Principal) -> ActionReceipt:
    """Execute a declared Kinetic Action with 1-click (`low`), 2-click `preview_hash` (`medium`/`high`), durable idempotency, and optional 4-eyes."""
    defn = get_action(req.action_id)
    if req.idempotency_key:
        cached = _load_idempotent(store, principal.user_id, defn.action_id, req.idempotency_key)
        if cached is not None:
            return cached

    parsed, normalized, preview, company_id = _compute_preview(store, defn, req.payload, principal)
    if defn.risk_tier in ("medium", "high"):
        if not req.preview_hash:
            raise ActionConflictError(
                f"Action {defn.action_id} is {defn.risk_tier} risk; call /api/semantic/actions/preview first and pass preview_hash.",
            )
        if req.preview_hash != preview.preview_hash:
            raise ActionConflictError(
                "preview_hash does not match the current action inputs/state; re-inspect before confirming.",
            )

    payload_doc: dict[str, Any] = {"action_id": defn.action_id, "preview_hash": preview.preview_hash, "inputs": normalized}
    if req.idempotency_key:
        payload_doc["idempotency_key"] = req.idempotency_key
    proposal = ActionProposal(
        action_kind=defn.action_kind,
        target_entity_kind=defn.target_entity_kind,
        target_entity_id=company_id or defn.action_id,
        company_id=company_id,
        rationale=(req.rationale or f"Executed {defn.action_id}: {preview.summary}")[:2000],
        payload=payload_doc,
    )
    receipt = store.create(proposal, principal.user_id)
    if req.four_eyes:
        if req.idempotency_key:
            _save_idempotent(principal.user_id, defn.action_id, req.idempotency_key, receipt)
        return receipt
    note = f"{defn.approval_policy} ({defn.risk_tier} risk, hash={preview.preview_hash})"
    store.decide(receipt.action_id, ActionStatus.APPROVED, principal.user_id, note)
    with telemetry.span("kinetic_action.execute", action_id=defn.action_id, risk_tier=defn.risk_tier):
        try:
            result = defn.execute_fn(parsed, principal)
            final = store.record_execution(
                receipt.action_id, ActionStatus.EXECUTED,
                {**result, "executed_at": datetime.now(UTC).isoformat()}, None,
            )
            if req.idempotency_key:
                _save_idempotent(principal.user_id, defn.action_id, req.idempotency_key, final)
            return final
        except Exception as exc:  # noqa: BLE001
            return store.record_execution(receipt.action_id, ActionStatus.FAILED, None, str(exc))
