"""The company list and the figures its rows share with the ledger head (spec company-data-model, slice 6): revenue,
capex and R&D from SEC company facts and the imported dataset, the share of revenue they make, the largest segment, the newest annual
filing."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import date
from typing import Literal, NamedTuple, TypeVar
from uuid import UUID

from sqlalchemy import Numeric, cast, func, or_, select, text
from sqlalchemy.orm import Session

from arp.core.fiscal_year import fiscal_year_of
from arp.db import models as m
from arp.db import postgres_models as pm
from arp.db.companies import normalise_identifier
from arp.db.company_ledger_models import CompanyList, CompanyListRow, Filing, Metrics, Money, SegmentShare
from arp.db.company_merge import not_merged_away
from arp.db.company_view import named_by_people

ANNUAL_DOC_TYPES = ("10-K", "20-F", "40-F", "annual_report", "esef")
HEAD_METRICS = ("revenue", "capex", "rnd")
SortKey = Literal["name", "sector", "country"]


SEC_SOURCE = "sec_company_facts"  # arp.domains.data_hub.sec_load writes it
_SEC, _IMPORTED = f"prov:{SEC_SOURCE}:", "prov:strata_"


def figure_like(metric: str) -> tuple[str, str]:
    """LIKE patterns (escape `\\`) of the metric's fields: SEC company facts and the imported dataset."""
    return tuple(f"{prefix}:{metric}".replace("_", "\\_") for prefix in (f"prov:{SEC_SOURCE}", "prov:strata_%"))


def metric_of(field_id: str) -> str | None:
    return field_id.rsplit(":", 1)[1] if field_id.startswith((_SEC, _IMPORTED)) else None


class Point(NamedTuple):
    """The part of a current fact the figures are picked from; a `CompanyFactRow` has the same attributes."""

    field_id: str
    period_end: date | None
    basis: str
    value: object
    unit: str | None


P = TypeVar("P")  # a Point, or a fact with its attributes


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def totals_by_year(points: Iterable[P], metric: str) -> dict[int, P]:
    """The metric's value without a breakdown per fiscal year: SEC company facts before the imported dataset, then the latest period end."""
    mine = [p for p in points if metric_of(p.field_id) == metric and p.basis == "" and p.period_end and _is_number(p.value)]
    ranked = sorted(mine, key=lambda p: (p.field_id.startswith(_SEC), p.period_end, p.field_id))
    return {fiscal_year_of(p.period_end): p for p in ranked}  # later ones win


def total_of(points: Iterable[Point], metric: str) -> Point | None:
    """The metric's value without a breakdown for its latest fiscal year."""
    totals = totals_by_year(points, metric)
    return totals[max(totals)] if totals else None


def pct(part: float, whole: float) -> float | None:
    return round(part / whole * 100, 1) if whole else None


def money(p: Point | None) -> Money | None:
    return None if p is None else Money(value=float(p.value), unit=p.unit, fy=fiscal_year_of(p.period_end))


def revenue_parts(points: Iterable[P]) -> list[P]:
    """The items of the revenue breakdowns."""
    return [p for p in points if metric_of(p.field_id) == "revenue" and p.basis and p.period_end and _is_number(p.value)]


def split_revenue(points: list[P]) -> P | None:
    """The revenue total of the newest fiscal year that also has a breakdown: segments may lag behind the totals."""
    totals, years = totals_by_year(points, "revenue"), {fiscal_year_of(p.period_end) for p in revenue_parts(points)}
    return max((t for year, t in totals.items() if year in years), key=lambda t: t.period_end, default=None)


def top_segment(points: list[Point], revenue: Point | None) -> SegmentShare | None:
    """The largest revenue breakdown item of the fiscal year of `revenue`, as a share of it."""
    if revenue is None:
        return None
    items = [p for p in revenue_parts(points) if fiscal_year_of(p.period_end) == fiscal_year_of(revenue.period_end)]
    if not items:
        return None
    best = max(items, key=lambda p: (p.value, p.basis))
    return SegmentShare(name=best.basis.partition(":")[2], share_pct=pct(best.value, revenue.value))


def share_of(part: Point | None, revenue: Point | None) -> float | None:
    """`part` as a percentage of revenue, only when both are of one fiscal year and one unit: each metric takes its own
    latest year, and capex of one year over revenue of another is not a share."""
    if part is None or revenue is None or fiscal_year_of(part.period_end) != fiscal_year_of(revenue.period_end) or part.unit != revenue.unit:
        return None
    return pct(part.value, revenue.value)


def metrics_of(points: list[Point], filing: Filing | None) -> Metrics:
    revenue, capex, rnd = (total_of(points, k) for k in HEAD_METRICS)
    return Metrics(
        latest_filing=filing, revenue=money(revenue), capex=money(capex), rnd=money(rnd),
        capex_pct=share_of(capex, revenue),
        rnd_pct=share_of(rnd, revenue),
        top_segment=top_segment(points, split_revenue(points)))


def strata_points(session: Session, company_ids: list[UUID]) -> dict[UUID, list[Point]]:
    """The current revenue, capex and R&D facts (totals and breakdowns) of each company."""
    f, o = m.CompanyFact, m.FieldObservation
    rows = session.execute(
        select(f.company_id, f.field_id, f.period_end, f.basis, f.value, o.unit)
        .join(o, o.id == f.observation_id)
        .where(f.company_id.in_(company_ids), f.valid_to.is_(None),
               or_(*(f.field_id.like(p, escape="\\") for k in HEAD_METRICS for p in figure_like(k)))))
    out: dict[UUID, list[Point]] = defaultdict(list)
    for company_id, *point in rows:
        out[company_id].append(Point(*point))
    return out


def latest_filings(session: Session, company_ids: list[UUID]) -> dict[UUID, Filing]:
    """Each company's newest annual document; `fiscal_year` is the year before publication when that is in January to June."""
    d = m.Document
    docs = session.scalars(
        select(d).where(d.company_id.in_(company_ids), d.doc_type.in_(ANNUAL_DOC_TYPES))
        .distinct(d.company_id).order_by(d.company_id, d.published_at.desc().nulls_last(), d.doc_id))
    out = {}
    for doc in docs:
        p = doc.published_at
        year = None if p is None else p.year - 1 if p.month <= 6 else p.year
        out[doc.company_id] = Filing(doc_id=doc.doc_id, doc_type=doc.doc_type, fiscal_year=year, source_url=doc.source_url)
    return out


def tickers(session: Session, company_ids: list[UUID]) -> dict[UUID, str]:
    ci = m.CompanyIdentifier
    rows = session.execute(select(ci.company_id, ci.value).where(
        ci.company_id.in_(company_ids), ci.scheme == "TICKER", ci.valid_to.is_(None)).order_by(ci.value.desc()))
    return dict(rows.all())  # later rows win, so the smallest value stays


def _filters(q: str, country: str | None, nace: str | None, portfolio: str | None) -> list:
    c, k, h = m.Company, m.CompanyClassification, pm.HoldingModel
    where = [named_by_people(), not_merged_away()]
    if q.strip():
        alias = select(m.CompanyIdentifier.company_id).where(
            m.CompanyIdentifier.valid_to.is_(None), m.CompanyIdentifier.value.ilike(f"%{normalise_identifier('', q.strip())}%"))
        where.append(or_(c.name.ilike(f"%{q.strip()}%"), c.id.in_(alias)))
    if country:
        where.append(c.country == country)
    if nace:
        where.append(c.id.in_(select(k.company_id).where(
            k.scheme == "NACE2.1", k.valid_to.is_(None), k.code.startswith(nace, autoescape=True))))
    if portfolio:
        latest = select(func.max(h.as_of_date)).where(h.portfolio_id == portfolio).scalar_subquery()
        where.append(c.id.in_(select(h.company_id).where(
            h.portfolio_id == portfolio, h.as_of_date == latest, h.company_id.is_not(None))))
    return where


def _by_revenue():
    """Each company's latest revenue total (`revenue`), for ordering the list."""
    f = m.CompanyFact
    number = cast(f.value.op("#>>")(text("'{}'")), Numeric)
    year = func.extract("year", f.period_end - 7)  # as `fiscal_year_of`
    return (select(f.company_id, number.label("revenue"))
            .where(f.valid_to.is_(None), f.basis == "", or_(*(f.field_id.like(p, escape="\\") for p in figure_like("revenue"))),
                   func.jsonb_typeof(f.value) == "number")
            .distinct(f.company_id)
            .order_by(f.company_id, year.desc().nulls_last(), f.field_id.startswith(_SEC, autoescape=True).desc(), f.period_end.desc(), f.field_id)
            .subquery())


def _by_text(sort: SortKey, desc: bool) -> list:
    """Capital and small letters alike, companies without a value last in both directions, ties by name, then id. Collation C is the order
    of the code points, which the browser uses for the lists it sorts itself."""
    c = m.Company
    value = func.lower(func.nullif(getattr(c, sort), "")).collate("C")
    return [(value.desc() if desc else value.asc()).nulls_last(), func.lower(c.name).collate("C"), c.id]


def list_companies(
    session: Session, *, q: str = "", country: str | None = None, nace: str | None = None, portfolio: str | None = None,
    limit: int = 50, offset: int = 0, sort: SortKey | None = None, desc: bool = False,
) -> CompanyList:
    """Ordered by `sort`, else by revenue, largest first, companies without one last, then by name."""
    c = m.Company
    where = _filters(q, country, nace, portfolio)
    total = session.scalar(select(func.count()).select_from(c).where(*where))
    if sort:
        rows_in_order = select(c).order_by(*_by_text(sort, desc))
    else:
        revenue = _by_revenue()
        rows_in_order = (select(c).outerjoin(revenue, revenue.c.company_id == c.id)
                         .order_by(revenue.c.revenue.desc().nulls_last(), c.name, c.id))
    page = session.scalars(rows_in_order.where(*where).limit(limit).offset(offset)).all()
    ids = [x.id for x in page]
    points, filings, ticker = strata_points(session, ids), latest_filings(session, ids), tickers(session, ids)
    rows = [CompanyListRow(id=x.id, name=x.name, ticker=ticker.get(x.id), country=x.country, sector=x.sector,
                           **dict(metrics_of(points.get(x.id, []), filings.get(x.id))))
            for x in page]
    countries = session.scalars(select(c.country).where(*_filters(q, None, nace, portfolio), c.country.is_not(None)).distinct().order_by(c.country)).all()
    return CompanyList(total=total, rows=rows, countries=list(countries))
