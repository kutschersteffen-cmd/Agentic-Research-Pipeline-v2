"""Authentication principal and Chinese-wall audience-scope dominance rules."""

from __future__ import annotations

from dataclasses import dataclass

from stewardos.core.errors import AuthorizationError
from stewardos.core.types import ActorRole, AudienceScope

# Higher rank dominates lower rank for reading; background agents default to PUBLIC_STEWARDSHIP.
SCOPE_RANK: dict[AudienceScope, int] = {
    AudienceScope.PUBLIC_STEWARDSHIP: 1,
    AudienceScope.PRIVATE_CREDIT: 2,
    AudienceScope.RESTRICTED: 3,
}


@dataclass(frozen=True)
class Principal:
    actor_id: str
    role: ActorRole
    allowed_scopes: frozenset[AudienceScope]
    portfolio_ids: frozenset[str] = frozenset()

    @property
    def is_human(self) -> bool:
        return self.role != ActorRole.AGENT

    def require_human(self, action_name: str) -> None:
        if not self.is_human:
            raise AuthorizationError(
                f"Zero Silent Execution: agent '{self.actor_id}' cannot commit '{action_name}'."
            )

    def require_roles(self, *roles: ActorRole, action_name: str = "action") -> None:
        if self.role not in roles:
            allowed = ", ".join(r.value for r in roles)
            raise AuthorizationError(
                f"Role '{self.role.value}' is not permitted for '{action_name}' "
                f"(requires one of: {allowed})."
            )

    def can_access_scope(self, scope: AudienceScope) -> bool:
        return scope in self.allowed_scopes

    def require_scope(self, scope: AudienceScope) -> None:
        if not self.can_access_scope(scope):
            raise AuthorizationError(
                f"Chinese Wall violation: actor '{self.actor_id}' lacks scope '{scope.value}'."
            )
