"""Authentication dependency translating request headers / tokens into a Principal."""

from __future__ import annotations

from fastapi import Header, HTTPException

from stewardos.core.auth import Principal
from stewardos.core.types import ActorRole, AudienceScope

# Dev/demo actor directory (replaced by OIDC/JWT validation in production VPC)
DEMO_PRINCIPALS: dict[str, Principal] = {
    "analyst": Principal(
        actor_id="elena.rossi@stewardos.local",
        role=ActorRole.ANALYST,
        allowed_scopes=frozenset({AudienceScope.PUBLIC_STEWARDSHIP}),
    ),
    "pm": Principal(
        actor_id="marcus.chen@stewardos.local",
        role=ActorRole.PM,
        allowed_scopes=frozenset({AudienceScope.PUBLIC_STEWARDSHIP}),
        portfolio_ids=frozenset({"GLOBAL_CORE_EQ"}),
    ),
    "head": Principal(
        actor_id="sarah.lindqvist@stewardos.local",
        role=ActorRole.HEAD_OF_STEWARDSHIP,
        allowed_scopes=frozenset({AudienceScope.PUBLIC_STEWARDSHIP}),
    ),
    "compliance": Principal(
        actor_id="david.patel@stewardos.local",
        role=ActorRole.COMPLIANCE,
        allowed_scopes=frozenset(
            {AudienceScope.PUBLIC_STEWARDSHIP, AudienceScope.PRIVATE_CREDIT}
        ),
    ),
    "agent": Principal(
        actor_id="agent:stewardos-langgraph",
        role=ActorRole.AGENT,
        allowed_scopes=frozenset({AudienceScope.PUBLIC_STEWARDSHIP}),
    ),
}


def get_principal(
    x_stewardos_actor: str = Header(default="analyst", alias="X-StewardOS-Actor"),
) -> Principal:
    """Resolve authenticated actor; fail closed (401) on any unknown actor key."""
    key = x_stewardos_actor.strip().lower()
    principal = DEMO_PRINCIPALS.get(key)
    if principal is None:
        raise HTTPException(
            status_code=401,
            detail=f"Unknown or unauthorized actor '{x_stewardos_actor}'.",
        )
    return principal
