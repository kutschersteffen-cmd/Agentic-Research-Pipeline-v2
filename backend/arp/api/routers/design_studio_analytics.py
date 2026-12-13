"""Design Studio, Portfolio analytics (spec design-studio-redesign, slice 3): any catalog metric over the holdings of the
picked portfolios, grouped, plus a monthly series and saved views. Reads go through `aggregate_holdings`, so the grant
`holdings_reader` and the trust floor are the semantic layer's. Same prefix as the framework routes (slice 2)."""

from __future__ import annotations

import calendar
import uuid
from datetime import UTC, date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from arp.api.auth import current_user
from arp.api.deps import get_portfolio_store, settings_dep
from arp.api.routers.semantic import _run, list_metrics
from arp.config import Settings
from arp.core.auth import Principal
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import require_dsn
from arp.platform.semantic import query_engine as qe
from arp.platform.semantic import registry
from arp.storage.portfolio_store import PortfolioStore

router = APIRouter(prefix="/api/design-studio", tags=["design-studio"])

VIEWS_NAMESPACE = "design_studio_analytics_views"
GroupBy = Literal["company_id", "sector", "country", "portfolio_id", "asset_class"]
Show = Literal["table", "bars", "scatter", "series"]
MetricIds = Field(min_length=1, max_length=6)
_UNRESOLVED = "(unresolved)"


class AnalyticsRequest(BaseModel):
    portfolio_ids: list[str] | None = None
    metric_ids: list[str] = MetricIds
    group_by: GroupBy
    as_of: date | None = None


class AnalyticsMetric(BaseModel):
    metric_id: str
    name: str
    unit: str | None
    aggregation: str
    covered_weight_pct: float | None


class AnalyticsRow(BaseModel):
    key: str
    label: str
    values: dict[str, float | None]
    matched_rule_ids: list[str] = []


class AnalyticsResponse(BaseModel):
    as_of: str | None
    group_by: GroupBy
    metrics: list[AnalyticsMetric]
    rows: list[AnalyticsRow]
    rows_before_filter: int


class SeriesRequest(BaseModel):
    portfolio_ids: list[str] | None = None
    metric_id: str
    months: int = Field(default=6, ge=2, le=24)
    end: date | None = None


class SeriesPoint(BaseModel):
    as_of: str
    values: dict[str, float | None]


class SeriesResponse(BaseModel):
    metric_id: str
    unit: str | None
    labels: dict[str, str]
    points: list[SeriesPoint]


class ViewIn(BaseModel):
    name: str
    metric_ids: list[str] = MetricIds
    group_by: GroupBy
    show: Show

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("name must not be blank")
        return v.strip()

    @model_validator(mode="after")
    def _metric_count(self) -> ViewIn:
        needed = {"scatter": 2, "series": 1}.get(self.show)
        if needed is not None and len(self.metric_ids) != needed:
            raise ValueError(f"{self.show} needs exactly {needed} measure(s)")
        return self


class AnalyticsView(ViewIn):
    view_id: str
    author: str | None
    created_at: str | None


class AnalyticsViewList(BaseModel):
    views: list[AnalyticsView]


BUILT_IN_VIEW = AnalyticsView(
    view_id="standard", name="Financed emissions", metric_ids=["financed_emissions_pcaf", "waci", "portfolio_weight_pct"],
    group_by="company_id", show="table", author=None, created_at=None)


def _aggregate(user: Principal, metric_id: str, portfolio_ids: list[str] | None, group_by: str, as_of: str | None):
    req = qe.AggregateHoldingsRequest(portfolio_ids=portfolio_ids, metric_id=metric_id, group_by=group_by, as_of=as_of)
    res = _run(qe.aggregate_holdings, req, user)
    if metric_id == "portfolio_weight_pct" and group_by != "portfolio_id":
        res = _weight_of_scope(user, res, portfolio_ids, group_by, as_of)
    return res


def _weight_of_scope(user: Principal, res, portfolio_ids: list[str] | None, group_by: str, as_of: str | None):
    """Portfolio weight over the whole picked scope, so the groups add up to 100 % (the engine divides by the
    portfolios that hold the group, which differs per row when several portfolios are picked)."""
    mv = _aggregate(user, "market_value_eur", portfolio_ids, group_by, as_of)
    total = mv.value
    groups = [g.model_copy(update={"value": g.value * 100 / total if total and g.value is not None else None})
              for g in mv.groups or []]
    return res.model_copy(update={"groups": groups})


def _labels(group_by: str, keys: set[str], store: PortfolioStore) -> dict[str, str]:
    """Display name per group key: registry company name, portfolio name, else the key itself."""
    names = {k: k for k in keys}
    if group_by == "company_id":
        names.update({k: info.name for k, info in registry.get("EntityResolver").describe(sorted(keys)).items()})
    elif group_by == "portfolio_id":
        names.update({p.portfolio_id: p.name for p in store.list_portfolios() if p.portfolio_id in keys})
    names[_UNRESOLVED] = "Unresolved"
    return names


def _sort_key(first: str):
    def key(row: AnalyticsRow):
        value = row.values.get(first)
        return (value is None, -(value or 0.0), row.label)

    return key


@router.post("/analytics", response_model=AnalyticsResponse)
def analytics(
    req: AnalyticsRequest, user: Principal = Depends(current_user), store: PortfolioStore = Depends(get_portfolio_store),
) -> AnalyticsResponse:
    as_of = req.as_of.isoformat() if req.as_of else None
    results = {m: _aggregate(user, m, req.portfolio_ids, req.group_by, as_of) for m in dict.fromkeys(req.metric_ids)}
    catalog = {m.field_id: m for m in list_metrics(include_retired=True)}
    keys = {g.key for res in results.values() for g in res.groups or []}
    labels = _labels(req.group_by, keys, store)
    values: dict[str, dict[str, float | None]] = {k: {} for k in keys}
    for metric_id, res in results.items():
        found = {g.key: g.value for g in res.groups or []}
        for key in keys:
            values[key][metric_id] = found.get(key)
    rows = sorted((AnalyticsRow(key=k, label=labels[k], values=v) for k, v in values.items()), key=_sort_key(req.metric_ids[0]))
    metrics = [AnalyticsMetric(metric_id=m, name=catalog[m].name, unit=catalog[m].unit, aggregation=res.aggregation,
                               covered_weight_pct=res.provenance.covered_weight_pct) for m, res in results.items()]
    return AnalyticsResponse(as_of=as_of, group_by=req.group_by, metrics=metrics, rows=rows, rows_before_filter=len(rows))


def _month_ends(end: date, months: int) -> list[str]:
    out = []
    for back in range(months - 1, -1, -1):
        index = end.year * 12 + end.month - 1 - back
        year, month = divmod(index, 12)
        out.append(date(year, month + 1, calendar.monthrange(year, month + 1)[1]).isoformat())
    return out


def _previous_month(today: date) -> date:
    return date(today.year - 1, 12, 1) if today.month == 1 else date(today.year, today.month - 1, 1)


@router.post("/analytics/series", response_model=SeriesResponse)
def analytics_series(
    req: SeriesRequest, user: Principal = Depends(current_user), store: PortfolioStore = Depends(get_portfolio_store),
) -> SeriesResponse:
    end = req.end or _previous_month(datetime.now(UTC).date())
    names = {p.portfolio_id: p.name for p in store.list_portfolios()}
    wanted = req.portfolio_ids if req.portfolio_ids is not None else sorted(names)
    labels = {pid: names.get(pid, pid) for pid in wanted}
    points = []
    for as_of in _month_ends(end, req.months):
        res = _aggregate(user, req.metric_id, req.portfolio_ids, "portfolio_id", as_of)
        found = {g.key: g.value for g in res.groups or []}
        points.append(SeriesPoint(as_of=as_of, values={pid: found.get(pid) for pid in labels}))
    unit = next((m.unit for m in list_metrics(include_retired=True) if m.field_id == req.metric_id), None)
    return SeriesResponse(metric_id=req.metric_id, unit=unit, labels=labels, points=points)


def _views(settings: Settings) -> JsonDocumentRepo:
    return JsonDocumentRepo(require_dsn(settings), VIEWS_NAMESPACE)


@router.get("/analytics-views", response_model=AnalyticsViewList)
def list_views(settings: Settings = Depends(settings_dep)) -> AnalyticsViewList:
    saved = [AnalyticsView.model_validate(doc) for _, doc in _views(settings).list_items()]
    return AnalyticsViewList(views=[BUILT_IN_VIEW, *sorted(saved, key=lambda v: v.name.casefold())])


@router.post("/analytics-views", response_model=AnalyticsView, status_code=201)
def create_view(
    body: ViewIn, user: Principal = Depends(current_user), settings: Settings = Depends(settings_dep),
) -> AnalyticsView:
    taken = {v.name.casefold() for v in list_views(settings).views}
    if body.name.casefold() in taken:
        raise HTTPException(409, "A view with this name exists.")
    view = AnalyticsView(**body.model_dump(), view_id=f"aview_{uuid.uuid4().hex[:12]}", author=user.user_id,
                         created_at=datetime.now(UTC).isoformat(timespec="microseconds"))
    _views(settings).put(view.view_id, view.model_dump())
    return view


@router.delete("/analytics-views/{view_id}", status_code=204)
def delete_view(view_id: str, user: Principal = Depends(current_user), settings: Settings = Depends(settings_dep)) -> Response:
    if view_id == BUILT_IN_VIEW.view_id:
        raise HTTPException(409, "The built-in view cannot be deleted.")
    repo = _views(settings)
    doc = repo.get(view_id)
    if doc is None:
        raise HTTPException(404, "Unknown view.")
    if doc["author"] != user.user_id:
        raise HTTPException(403, "Only the author can delete this view.")
    repo.delete(view_id)
    return Response(status_code=204)
