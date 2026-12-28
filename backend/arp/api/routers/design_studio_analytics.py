"""Design Studio, Portfolio analytics (spec design-studio-redesign, slice 3): any catalog metric over the holdings of the
picked portfolios, grouped, plus a monthly series. Reads go through `aggregate_holdings`, so the grant
`holdings_reader` and the trust floor are the semantic layer's."""

from __future__ import annotations

import calendar
from datetime import UTC, date, datetime
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from arp.api.auth import current_user
from arp.api.deps import get_portfolio_store
from arp.api.routers.semantic import _run, list_metrics
from arp.core.auth import Principal
from arp.platform.semantic import query_engine as qe
from arp.platform.semantic import registry
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore

router = APIRouter(prefix="/api/design-studio", tags=["design-studio"])

GroupBy = Literal["company_id", "sector", "country", "portfolio_id", "asset_class"]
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


class AnalyticsResponse(BaseModel):
    as_of: str | None
    group_by: GroupBy
    metrics: list[AnalyticsMetric]
    rows: list[AnalyticsRow]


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


def _aggregate(user: Principal, metric_id: str, portfolio_ids: list[str] | None, group_by: str, as_of: str | None):
    req = qe.AggregateHoldingsRequest(portfolio_ids=portfolio_ids, metric_id=metric_id, group_by=group_by, as_of=as_of)
    return _run(qe.aggregate_holdings, req, user)


def _labels(group_by: str, keys: set[str], store: PostgresPortfolioStore) -> dict[str, str]:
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
    req: AnalyticsRequest, user: Principal = Depends(current_user), store: PostgresPortfolioStore = Depends(get_portfolio_store),
) -> AnalyticsResponse:
    as_of = req.as_of.isoformat() if req.as_of else None
    shown = list(dict.fromkeys(req.metric_ids))
    results = {m: _aggregate(user, m, req.portfolio_ids, req.group_by, as_of) for m in shown}
    catalog = {m.field_id: m for m in list_metrics(include_retired=True)}
    keys = {g.key for m in shown for g in results[m].groups or []}
    labels = _labels(req.group_by, keys, store)
    values: dict[str, dict[str, float | None]] = {k: {} for k in keys}
    for metric_id, res in results.items():
        found = {g.key: g.value for g in res.groups or []}
        for key in keys:
            values[key][metric_id] = found.get(key)
    rows = [AnalyticsRow(key=k, label=labels[k], values=v) for k, v in values.items()]
    rows.sort(key=_sort_key(req.metric_ids[0]))
    metrics = [AnalyticsMetric(metric_id=m, name=catalog[m].name, unit=catalog[m].unit, aggregation=results[m].aggregation,
                               covered_weight_pct=results[m].provenance.covered_weight_pct) for m in shown]
    return AnalyticsResponse(as_of=as_of, group_by=req.group_by, metrics=metrics, rows=rows)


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
    req: SeriesRequest, user: Principal = Depends(current_user), store: PostgresPortfolioStore = Depends(get_portfolio_store),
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
