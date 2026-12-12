"""Finite State Machine for Engagement lifecycle milestones (Stages 1-4 + Stalled/Escalated)."""

from __future__ import annotations

from stewardos.core.errors import InvalidStateTransitionError
from stewardos.core.types import EngagementStage

ALLOWED_ENGAGEMENT_TRANSITIONS: dict[EngagementStage, set[EngagementStage]] = {
    EngagementStage.STAGE_1_OBJECTIVE_SET: {
        EngagementStage.STAGE_2_ACKNOWLEDGED,
        EngagementStage.STALLED,
        EngagementStage.CLOSED,
    },
    EngagementStage.STAGE_2_ACKNOWLEDGED: {
        EngagementStage.STAGE_3_STRATEGY_COMMITTED,
        EngagementStage.STALLED,
        EngagementStage.CLOSED,
    },
    EngagementStage.STAGE_3_STRATEGY_COMMITTED: {
        EngagementStage.STAGE_4_DEMONSTRATED_OUTCOME,
        EngagementStage.STALLED,
        EngagementStage.CLOSED,
    },
    EngagementStage.STAGE_4_DEMONSTRATED_OUTCOME: {
        EngagementStage.CLOSED,
    },
    EngagementStage.STALLED: {
        EngagementStage.ESCALATED,
        EngagementStage.STAGE_2_ACKNOWLEDGED,
        EngagementStage.STAGE_3_STRATEGY_COMMITTED,
        EngagementStage.CLOSED,
    },
    EngagementStage.ESCALATED: {
        EngagementStage.STAGE_3_STRATEGY_COMMITTED,
        EngagementStage.STAGE_4_DEMONSTRATED_OUTCOME,
        EngagementStage.CLOSED,
    },
    EngagementStage.CLOSED: set(),
}


def validate_engagement_transition(current: EngagementStage, target: EngagementStage) -> None:
    if target not in ALLOWED_ENGAGEMENT_TRANSITIONS[current]:
        raise InvalidStateTransitionError(
            f"Illegal Engagement transition: {current.value} -> {target.value}"
        )
