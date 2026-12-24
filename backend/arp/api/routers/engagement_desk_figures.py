"""The Engagement Desk (spec `engagement-desk`, slice 3): figures of a year, their targets and own dashboards. Reading
needs a viewer and changing an analyst, through the router-level `authorize`; the emissions need `holdings_reader`."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field, field_validator

from arp.api.routers.engagement_desk import DeskUser, Year
from arp.domains.stewardiq.desk import dashboards
from arp.domains.stewardiq.desk.dashboards import ChangedFigureDashboard, FigureDashboard, NewFigureDashboard
from arp.domains.stewardiq.desk.figures import EngagementFigures, figures
from arp.domains.stewardiq.desk.target_path import EngagementTargets, TargetPath, Wanted, set_engagement_targets, set_target_path
from arp.domains.stewardiq.desk.themes import ThemeId

router = APIRouter(prefix="/api/engagement/desk", tags=["engagement"])
Percent = Annotated[float, Field(ge=0, le=100)]


class NewTargetPath(BaseModel):
    target: Annotated[list[Percent], Field(min_length=4, max_length=4)]
    version: int

    @field_validator("target")
    @classmethod
    def _never_falls(cls, target: list[float]) -> list[float]:
        if target != sorted(target):
            raise ValueError("Each number must be at least the one before.")
        return target


class NewTargets(BaseModel):
    """All targets of the year; without a number, or left out, there is none."""

    version: int
    total: Wanted | None = None
    themes: dict[ThemeId, Wanted | None] = {}


@router.get("/figures/{year}")
def get_figures(year: Year, user: DeskUser = Depends()) -> EngagementFigures:
    return figures(user.dsn, year, user.sees_holdings)


@router.put("/figures/{year}/target")
def put_target(year: Year, body: NewTargetPath, user: DeskUser = Depends()) -> TargetPath:
    return set_target_path(user.dsn, year, body.version, body.target)


@router.put("/figures/{year}/targets")
def put_engagement_targets(year: Year, body: NewTargets, user: DeskUser = Depends()) -> EngagementTargets:
    themes = {theme: wanted for theme, wanted in body.themes.items() if wanted is not None}
    return set_engagement_targets(user.dsn, year, body.version, body.total, themes)


@router.get("/dashboards")
def list_dashboards(user: DeskUser = Depends()) -> list[FigureDashboard]:
    return dashboards.all_dashboards(user.dsn)


@router.post("/dashboards", status_code=201)
def add_dashboard(body: NewFigureDashboard, user: DeskUser = Depends()) -> FigureDashboard:
    return dashboards.create_dashboard(user.dsn, body)


@router.put("/dashboards/{dashboard_id}")
def change_dashboard(dashboard_id: str, body: ChangedFigureDashboard, user: DeskUser = Depends()) -> FigureDashboard:
    return dashboards.change_dashboard(user.dsn, dashboard_id, body)


@router.delete("/dashboards/{dashboard_id}", status_code=204)
def remove_dashboard(dashboard_id: str, user: DeskUser = Depends()) -> Response:
    dashboards.delete_dashboard(user.dsn, dashboard_id)
    return Response(status_code=204)
