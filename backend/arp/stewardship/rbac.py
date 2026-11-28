"""Pure domain RBAC & Rule R1 ('model' guard) helpers for StewardIQ (Feature F02).

FastAPI dependency wrappers (``require_human_principal``, ``require_analyst``, ``require_approver``,
``require_internal_audit``) live in ``arp.api.stewardship_rbac`` so this domain module never imports
upward into ``arp.api``.
"""

from __future__ import annotations

from typing import Any, Protocol

from fastapi import HTTPException

ROLE_RANK: dict[str, int] = {
    "viewer": 0,
    "analyst": 1,
    "approver": 2,
    "admin": 3,
}


class _PrincipalLike(Protocol):
    user_id: str
    role: str

    def model_copy(self, *, update: dict[str, Any] | None = None) -> Any: ...


def normalize_actor_id(raw: str | None, *, status_code: int = 403) -> str:
    """Normalize an actor/user identifier to stripped lowercase and reject blank or reserved ``'model'``."""
    cleaned = (raw or "").strip().lower()
    if not cleaned:
        raise HTTPException(status_code, "Authenticated human actor identity is required")
    if cleaned == "model":
        raise HTTPException(status_code, "Reserved actor 'model' is forbidden by Rule R1")
    return cleaned


def normalized_principal(user: _PrincipalLike) -> Any:
    """Return a copy of ``Principal`` with normalized ``user_id`` after enforcing the Rule R1 ``'model'`` guard."""
    norm_id = normalize_actor_id(user.user_id, status_code=403)
    if norm_id == user.user_id:
        return user
    return user.model_copy(update={"user_id": norm_id})


def enforce_four_eyes(
    actor_id: str,
    validator: _PrincipalLike,
    *,
    action: str = "action",
) -> str:
    """Enforce Approver role + distinct human identity (``validator != actor``, case/space-insensitive)."""
    if ROLE_RANK.get(validator.role, -1) < ROLE_RANK["approver"]:
        raise HTTPException(403, f"Requires role 'approver' to ratify {action}")
    norm_actor = normalize_actor_id(actor_id, status_code=403)
    norm_validator = normalize_actor_id(validator.user_id, status_code=403)
    if norm_actor == norm_validator:
        raise HTTPException(403, f"Four-eyes violation: {action} requires an approver distinct from the initiator")
    return norm_validator


def requires_four_eyes_for_selection(
    *,
    action: str,
    tier: str | None = None,
    escalation_step: int | None = None,
) -> bool:
    """Return True when a selection lifecycle action triggers mandatory Approver Four-Eyes ratification."""
    act = (action or "").strip().upper()
    norm_tier = (tier or "").strip().lower()
    if act == "TERMINATE":
        return True
    if act == "INCLUDE" and norm_tier == "bilateral":
        return True
    return escalation_step is not None and escalation_step >= 2


__all__ = [
    "ROLE_RANK",
    "enforce_four_eyes",
    "normalize_actor_id",
    "normalized_principal",
    "requires_four_eyes_for_selection",
]
