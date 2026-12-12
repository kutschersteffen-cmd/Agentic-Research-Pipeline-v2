"""Domain-level error hierarchy."""

from __future__ import annotations


class StewardOSError(Exception):
    """Base error for StewardOS."""


class NotFoundError(StewardOSError):
    """Requested entity does not exist."""


class PolicyViolationError(StewardOSError):
    """Deterministic policy or Chinese-wall check rejected the operation."""

    def __init__(self, message: str, rule_ids: list[str] | None = None) -> None:
        super().__init__(message)
        self.rule_ids = rule_ids or []


class InvalidStateTransitionError(StewardOSError):
    """Attempted an illegal FSM state transition."""


class VerificationFailedError(StewardOSError):
    """Post-generation deterministic citation or metric verification failed."""

    def __init__(self, message: str, violations: list[str]) -> None:
        super().__init__(message)
        self.violations = violations


class AuthorizationError(StewardOSError):
    """Caller lacks required role or audience scope."""
