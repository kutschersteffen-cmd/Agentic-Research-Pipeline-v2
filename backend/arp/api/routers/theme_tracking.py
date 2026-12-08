"""Theme tracking API (spec theme-tracking, slice 3): the tracked catalog themes with their trend, companies and
evidence. Read-only; the router needs a logged-in user (`authorize`)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from arp.api.deps import settings_dep
from arp.config import Settings
from arp.db.company_ledger_models import ThemeEvidence
from arp.db.session import require_dsn
from arp.domains.rd_lab import public as rd_lab
from arp.emerging_themes.radar import HISTORY_SCANS

router = APIRouter(prefix="/api/theme-tracking", tags=["theme-tracking"])


class ActivityTrend(BaseModel):
    activity_id: str
    name: str
    flag: str
    share: float
    mention_count: int


class HistoryPoint(BaseModel):
    period: str
    mention_count: int
    share: float


class ThemeTrendOut(BaseModel):
    candidate_id: str
    name: str
    taxonomy_id: str | None
    flag: str
    share: float
    baseline_share: float
    burst: float
    mention_count: int
    company_count: int
    activities: list[ActivityTrend]
    history: list[HistoryPoint]


class TrackingOverview(BaseModel):
    periods: list[str]
    themes: list[ThemeTrendOut]


class TrackedCompany(BaseModel):
    company_id: str
    company_uuid: str | None
    name: str
    mention_count: int
    role: str | None
    role_rationale: str | None
    in_company_search: bool
    evidence: list[ThemeEvidence]


class TrackedThemeDetail(BaseModel):
    candidate_id: str
    name: str
    flag: str
    period: str
    activities: list[ActivityTrend]
    companies: list[TrackedCompany]
    evidence: list[ThemeEvidence]


@router.get("", response_model=TrackingOverview)
def overview(settings: Settings = Depends(settings_dep)) -> TrackingOverview:
    dsn = require_dsn(settings)
    documents = rd_lab.load_documents(dsn)
    themes = [
        ThemeTrendOut(
            candidate_id=r.candidate_id, name=r.name, taxonomy_id=r.taxonomy_id, flag=r.trend.flag, share=r.trend.share,
            baseline_share=r.trend.baseline_share, burst=r.trend.burst, mention_count=r.trend.mention_count,
            company_count=r.company_count, activities=r.activities, history=r.history,
        )
        for r in rd_lab.theme_trends(rd_lab.load_records(dsn), documents)
    ]
    return TrackingOverview(periods=list(documents)[-HISTORY_SCANS:], themes=themes)


@router.get("/themes/{candidate_id}", response_model=TrackedThemeDetail)
def theme(candidate_id: str, settings: Settings = Depends(settings_dep)) -> dict:
    dsn = require_dsn(settings)
    try:
        return rd_lab.theme_detail(rd_lab.load_records(dsn), rd_lab.load_documents(dsn), candidate_id)
    except rd_lab.TrackingError as e:
        raise HTTPException(404, str(e)) from e
