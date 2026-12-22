"""Stewardship API: composes the area routers under `/api/stewardship`."""

from __future__ import annotations

from fastapi import APIRouter

from arp.api.routers import (
    stewardship_case_studies,
    stewardship_lifecycle,
    stewardship_mandates,
    stewardship_monitoring,
    stewardship_outreach,
    stewardship_policies,
    stewardship_reporting,
    stewardship_review,
    stewardship_triage,
    stewardship_voting,
    stewardship_voting_analytics,
    stewardship_voting_dashboards,
    stewardship_voting_stats,
    stewardship_war_room,
)

router = APIRouter()
router.include_router(stewardship_policies.router)
router.include_router(stewardship_monitoring.router)
router.include_router(stewardship_reporting.router)
router.include_router(stewardship_outreach.router)
router.include_router(stewardship_case_studies.router)
router.include_router(stewardship_mandates.router)
router.include_router(stewardship_lifecycle.router)
router.include_router(stewardship_review.router)
router.include_router(stewardship_triage.router)
router.include_router(stewardship_voting.router)
router.include_router(stewardship_voting_analytics.router)
router.include_router(stewardship_voting_dashboards.router)
router.include_router(stewardship_voting_stats.router)
router.include_router(stewardship_war_room.router)
