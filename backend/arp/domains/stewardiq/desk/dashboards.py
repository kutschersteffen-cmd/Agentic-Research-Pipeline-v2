"""Own dashboards of the engagement figures (spec `engagement-desk`, slice 3), shared by all users. The ready-made ones are
part of the page."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.stewardiq.desk.lists import STALE, DeskError
from arp.domains.stewardiq.vote_dashboards import MAX_WIDGETS, Chart, Name

NAMESPACE = "engagement_dashboards"
Kind = Literal[
    "key_figures", "trend", "emissions", "emissions_by_company", "emissions_by_sector", "by_sector", "by_region", "by_theme",
    "steps", "contacts", "escalated", "results",
]


class FigureWidget(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Name
    kind: Kind
    size: Literal[2, 3, 4, 6] = 3  # sixths of the width
    table: bool = False  # shown as a table instead of the chart
    chart: Chart = "bar"


class NewFigureDashboard(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Name
    widgets: Annotated[list[FigureWidget], Field(max_length=MAX_WIDGETS)]


class ChangedFigureDashboard(NewFigureDashboard):
    version: int


class FigureDashboard(ChangedFigureDashboard):
    id: str


def _repo(dsn: str) -> JsonDocumentRepo:
    return JsonDocumentRepo(dsn, NAMESPACE)


def all_dashboards(dsn: str) -> list[FigureDashboard]:
    found = [FigureDashboard(id=key, **doc) for key, doc in _repo(dsn).list_items()]
    return sorted(found, key=lambda d: (d.title.casefold(), d.id))


def create_dashboard(dsn: str, body: NewFigureDashboard) -> FigureDashboard:
    new = FigureDashboard(id=uuid4().hex, version=1, **body.model_dump())
    _repo(dsn).put(new.id, new.model_dump(exclude={"id"}))
    return new


def change_dashboard(dsn: str, dashboard_id: str, body: ChangedFigureDashboard) -> FigureDashboard:
    def updated(doc: dict | None) -> dict:
        if doc is None:
            raise DeskError(404, "No such dashboard")
        if doc["version"] != body.version:
            raise DeskError(409, STALE)
        return {**body.model_dump(), "version": body.version + 1}

    return FigureDashboard(id=dashboard_id, **_repo(dsn).update(dashboard_id, updated))


def delete_dashboard(dsn: str, dashboard_id: str) -> None:
    if not _repo(dsn).delete(dashboard_id):
        raise DeskError(404, "No such dashboard")
