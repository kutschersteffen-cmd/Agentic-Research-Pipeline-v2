"""Custom voting dashboards (spec voting-dashboards, slice D): a dashboard is a title and widgets, each widget one
`/votes/stats` query shown as a table or a chart. Dashboards are documents in `app_documents`, shared by all users."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.stewardiq.vote_stats import GROUPS

NAMESPACE = "vote_dashboards"
MAX_WIDGETS = 30
Group = Literal[GROUPS]  # type: ignore[valid-type]
Measure = Literal["items", "voted", "against_management", "against_pct", "meetings"]
Chart = Literal[
    "table", "bar", "line", "ranking", "lollipop", "stacked", "donut", "treemap", "waffle", "diverging", "scatter", "heatmap", "small"
]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class WidgetFilters(BaseModel):
    """The filter parameters of `GET /votes/stats`."""

    model_config = ConfigDict(extra="forbid")
    year: list[int] = []
    company: list[str] = []
    category: list[str] = []
    country: list[str] = []
    region: list[str] = []
    sector: list[str] = []
    source: list[str] = []
    proponent: list[str] = []
    fund: list[str] = []
    legal_entity: list[str] = []
    against_only: bool = False
    q: str | None = None


class Widget(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Name
    group_by: Group
    then_by: Group | None = None
    measure: Measure = "items"
    chart: Chart = "table"
    filters: WidgetFilters = WidgetFilters()


class DashboardIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Name
    widgets: Annotated[list[Widget], Field(max_length=MAX_WIDGETS)]


class Dashboard(DashboardIn):
    id: str


class DashboardItem(BaseModel):
    id: str
    title: str
    widgets: int


def repo(dsn: str) -> JsonDocumentRepo:
    return JsonDocumentRepo(dsn, NAMESPACE)


def listing(dsn: str) -> list[dict]:
    items = [{"id": key, "title": doc["title"], "widgets": len(doc["widgets"])} for key, doc in repo(dsn).list_items()]
    return sorted(items, key=lambda i: (i["title"].casefold(), i["id"]))
