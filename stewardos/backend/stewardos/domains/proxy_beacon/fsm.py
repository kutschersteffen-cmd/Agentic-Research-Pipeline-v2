"""Recommendation-only Finite State Machine for ProxyBeacon vote recommendations.

Invariant: There is NO 'EXECUTED' or 'DISPATCHED' state. StewardOS stops cleanly at
APPROVED_RECOMMENDATION.
"""

from __future__ import annotations

from stewardos.core.errors import InvalidStateTransitionError
from stewardos.core.types import RecommendationStatus

ALLOWED_RECOMMENDATION_TRANSITIONS: dict[RecommendationStatus, set[RecommendationStatus]] = {
    RecommendationStatus.POLICY_EVALUATED: {
        RecommendationStatus.UNDER_REVIEW,
        RecommendationStatus.OVERRIDE_REQUESTED,
        RecommendationStatus.APPROVED_RECOMMENDATION,
        RecommendationStatus.SUPERSEDED,
    },
    RecommendationStatus.UNDER_REVIEW: {
        RecommendationStatus.OVERRIDE_REQUESTED,
        RecommendationStatus.APPROVED_RECOMMENDATION,
        RecommendationStatus.SUPERSEDED,
    },
    RecommendationStatus.OVERRIDE_REQUESTED: {
        RecommendationStatus.APPROVED_RECOMMENDATION,
        RecommendationStatus.UNDER_REVIEW,
        RecommendationStatus.SUPERSEDED,
    },
    RecommendationStatus.APPROVED_RECOMMENDATION: {RecommendationStatus.SUPERSEDED},
    RecommendationStatus.SUPERSEDED: set(),
}


def validate_recommendation_transition(
    current: RecommendationStatus, target: RecommendationStatus
) -> None:
    if target not in ALLOWED_RECOMMENDATION_TRANSITIONS[current]:
        raise InvalidStateTransitionError(
            f"Illegal VoteRecommendation transition: {current.value} -> {target.value}"
        )
