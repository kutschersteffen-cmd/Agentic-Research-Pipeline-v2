"""FastAPI dependency wrappers for StewardIQ tiered Four-Eyes RBAC (Feature F02).

Lives in ``arp.api`` so ``arp.stewardship.rbac`` remains a pure domain module with zero upward
imports into ``arp.api`` (satisfies ``arch_guard.py`` layer DAG).
"""

from __future__ import annotations

from fastapi import Depends, HTTPException

from arp.api.auth import ROLE_RANK, Principal, current_user
from arp.stewardship.rbac import (
    enforce_four_eyes,
    normalize_actor_id,
    normalized_principal,
    requires_four_eyes_for_selection,
)


async def require_human_principal(user: Principal = Depends(current_user)) -> Principal:
    """Any signed-in human principal (rejects blank or ``'model'`` user IDs)."""
    return normalized_principal(user)


async def require_analyst(user: Principal = Depends(require_human_principal)) -> Principal:
    """Requires ``analyst`` or ``approver`` role."""
    if ROLE_RANK[user.role] < ROLE_RANK["analyst"]:
        raise HTTPException(403, "Requires role 'analyst' or higher")
    return user


async def require_approver(user: Principal = Depends(require_human_principal)) -> Principal:
    """Requires ``approver`` role."""
    if ROLE_RANK[user.role] < ROLE_RANK["approver"]:
        raise HTTPException(403, "Requires role 'approver' for Four-Eyes gated action")
    return user


async def require_internal_audit(user: Principal = Depends(require_human_principal)) -> Principal:
    """Restricts ``internal_audit`` views (53-col unmasked Layer A) to ``analyst`` / ``approver`` (``viewer`` -> 403)."""
    if ROLE_RANK[user.role] < ROLE_RANK["analyst"]:
        raise HTTPException(403, "Internal audit views require role 'analyst' or 'approver'")
    return user


__all__ = [
    "enforce_four_eyes",
    "normalize_actor_id",
    "normalized_principal",
    "require_analyst",
    "require_approver",
    "require_human_principal",
    "require_internal_audit",
    "requires_four_eyes_for_selection",
]
