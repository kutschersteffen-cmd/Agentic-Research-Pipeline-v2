"""Custom voting dashboards (spec voting-dashboards, slice D): a dashboard is a title and widgets, each widget one
`/votes/stats` query shown as a table or a chart. Dashboards are documents in `app_documents`, shared by all users."""

from __future__ import annotations

from typing import Annotated, Literal

from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.stewardiq.vote_stats import GROUPS

NAMESPACE = "vote_dashboards"
MAX_WIDGETS = 30
Group = Literal[GROUPS]  # type: ignore[valid-type]
Measure = Literal["items", "voted", "against_management", "against_pct", "meetings"]
Chart = Literal[
    "table", "bar", "line", "ranking", "lollipop", "stacked", "donut", "treemap", "waffle", "diverging", "scatter", "heatmap", "small"
]
MAX_FILTER_VALUES = 50


def clean(text: str) -> str:
    """No character a spreadsheet or document file refuses; every text of a dashboard or an export goes through here."""
    return ILLEGAL_CHARACTERS_RE.sub("", text)


def _named(text: str) -> str:
    if not (text := clean(text).strip()):
        raise ValueError("A name needs at least one printable character")
    return text


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200), AfterValidator(_named)]
Values = Annotated[list[Annotated[str, StringConstraints(max_length=200)]], Field(max_length=MAX_FILTER_VALUES)]


class WidgetFilters(BaseModel):
    """The filter parameters of `GET /votes/stats`."""

    model_config = ConfigDict(extra="forbid")
    year: Annotated[list[int], Field(max_length=MAX_FILTER_VALUES)] = []
    company: Values = []
    category: Values = []
    country: Values = []
    region: Values = []
    sector: Values = []
    source: Values = []
    proponent: Values = []
    fund: Values = []
    legal_entity: Values = []
    against_only: bool = False
    q: Annotated[str, StringConstraints(max_length=200)] | None = None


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
