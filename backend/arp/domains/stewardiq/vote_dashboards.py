"""Saved layouts of the Voting Analytics pages (spec voting-dashboards, slices D and G): a layout has a page, a title and
widgets, each widget a chart of the votes or one of the special widgets. Layouts are documents in `app_documents`, shared
by all users."""

from __future__ import annotations

from typing import Annotated, Any, Literal, Self

from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.stewardiq.vote_stats import ALL_SOURCES, GROUPS

NAMESPACE = "vote_dashboards"
MAX_WIDGETS = 30
# the browser counts these from the fact file; `/votes/stats` knows the groups of GROUPS only
_CUBE_GROUPS = ("month", "vote", "meeting_type", "fund", "legal_entity", "pillar", "topic", "area", "guideline")
Group = Literal[(*GROUPS, *_CUBE_GROUPS)]  # type: ignore[valid-type]
Measure = Literal["items", "voted", "against_management", "against_pct", "meetings", "fund_votes", "for_pct", "share_pct", "with_reason"]
Page = Literal["overview", "proposals", "company", "benchmark"]
Kind = Literal[
    "chart", "key_figures", "proposals", "against_by_year", "by_category", "by_year", "by_pillar", "timeline", "peers", "master_data",
    "funds", "agenda", "how_to_read", "gap", "over_the_years", "new_topics", "vote_lines", "repeats", "breaches",
]  # fmt: skip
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
    """The filter parameters of `GET /votes/stats`; without a source the layout counts our own votes, `all` is every source."""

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
    month: Annotated[list[int], Field(max_length=12)] = []
    vote: Values = []
    meeting_type: Values = []
    pillar: Values = []
    topic: Values = []
    area: Values = []
    guideline: Values = []
    against_only: bool = False
    q: Annotated[str, StringConstraints(max_length=200)] | None = None


class Widget(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Name
    kind: Kind = "chart"
    size: Literal[2, 3, 4, 6] = 3  # sixths of the width
    table: bool = False  # shown as a table instead of the chart
    group_by: Group | None = None
    then_by: Group | None = None
    measure: Measure = "items"
    more: Annotated[list[Measure], Field(max_length=3)] = []  # shown beside `measure`
    chart: Chart = "table"
    hide: Values = []  # key figures left out
    filters: WidgetFilters = WidgetFilters()

    @model_validator(mode="after")
    def _chart_has_a_group(self) -> Self:
        if self.kind == "chart" and self.group_by is None:
            raise ValueError("A chart needs `group_by`")
        return self


class DashboardIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Name
    page: Page = "overview"
    widgets: Annotated[list[Widget], Field(max_length=MAX_WIDGETS)]


class Dashboard(DashboardIn):
    id: str


class DashboardItem(BaseModel):
    id: str
    title: str
    page: Page
    widgets: int


def repo(dsn: str) -> JsonDocumentRepo:
    return JsonDocumentRepo(dsn, NAMESPACE)


def _document(body: DashboardIn) -> dict[str, Any]:
    """Without `page` when the caller did not send it: that is the screen from before the pages, see `read`."""
    return body.model_dump(mode="json", exclude=None if "page" in body.model_fields_set else {"page"})


def save(dsn: str, dashboard_id: str, body: DashboardIn) -> None:
    repo(dsn).put(dashboard_id, _document(body))


def read(dsn: str, dashboard_id: str) -> dict[str, Any] | None:
    doc = repo(dsn).get(dashboard_id)
    if doc is None:
        return None
    if "page" not in doc:  # saved when no source still meant every source
        for widget in doc["widgets"]:
            filters = widget.setdefault("filters", {})
            filters["source"] = filters.get("source") or [ALL_SOURCES]
    return {"id": dashboard_id, **doc}


def listing(dsn: str) -> list[dict[str, Any]]:
    items = [
        {"id": key, "title": doc["title"], "page": doc.get("page", "overview"), "widgets": len(doc["widgets"])}
        for key, doc in repo(dsn).list_items()
    ]
    return sorted(items, key=lambda i: (i["title"].casefold(), i["id"]))
