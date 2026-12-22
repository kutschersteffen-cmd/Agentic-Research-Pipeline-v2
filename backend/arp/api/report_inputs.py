"""Reads what each standard report says and builds its content (spec fast-rfp-and-reports, slice 3). The reports
themselves are in `arp.reporting.standard`; this is the edge that reads Postgres and the stores."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from datetime import date
from uuid import UUID

from fastapi import Depends, HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from arp.api import company_overview_inputs as overview_inputs
from arp.api.deps import settings_dep
from arp.config import Settings
from arp.db import company_view as view
from arp.db import models as m
from arp.db.company_ledger import published_segments
from arp.db.company_list import metric_of, pct
from arp.db.session import require_dsn, transaction
from arp.domains.argus.public import ProjectError, project_results
from arp.domains.data_hub.semantic.facts import SIMULATED_SLUG
from arp.domains.stewardiq import war_room
from arp.domains.stewardiq.public import (
    HouseUniverseSetting,
    PostgresEngagementStore,
    VoteFilter,
    issue_lines,
    unknown_vote_funds,
    vote_figures,
    vote_funds,
    vote_lines,
)
from arp.reporting.standard import company, fact_sheet, stewardship, voting_season
from arp.reporting.standard import project_results as project_report
from arp.reporting.standard.content import ReportContent
from arp.reporting.standard.project_results import ProjectInputs, ResultCellIn

SAMPLE_REFUSED = "This report needs real holdings. The house universe is set to the sample."
_NOT_SHOWN = (m.FactStatus.PENDING_REVIEW, m.FactStatus.HELD)
_METRICS = ("revenue", "capex", "rnd", "operating_income", "free_cash_flow", "net_debt")
_EXTRACTED = {"tc_capex_total": "capex"}  # extracted fields that stand in for a provider total of the same year
_MAX_FACTS = 5000  # `facts()` needs a limit; no company has more current facts


def refuse_sample(dsn: str) -> None:
    """409 while the house universe is the synthetic sample: a report on it would show invented companies."""
    if HouseUniverseSetting(dsn).get()["source"] == "sample":
        raise HTTPException(409, SAMPLE_REFUSED)


def real_holdings_only(settings: Settings = Depends(settings_dep)) -> None:
    """Route dependency of the two old stewardship report routes."""
    refuse_sample(require_dsn(settings))


def stewardship_report(dsn: str, year: int, today: date) -> ReportContent:
    refuse_sample(dsn)
    store = PostgresEngagementStore(dsn)
    as_of, lines = issue_lines(store.list_all(), store.closed_at(), year, today)
    return stewardship.build(year, as_of, lines)


def _figures(row: dict) -> voting_season.Figures:
    return voting_season.Figures(row["meetings"], row["items"], row["voted"], row["against_management"], row["against_pct"])


def _groups(session: Session, flt: VoteFilter, group_by: str, **kw) -> list[tuple[str, voting_season.Figures]]:
    return [(r["key"], _figures(r)) for r in vote_figures(session, flt, group_by=group_by, **kw)["rows"]]


def _vote_lines(session: Session, flt: VoteFilter) -> list[voting_season.VoteLine]:
    return [
        voting_season.VoteLine(v["company"], v["meeting_date"], v["item_number"], v["description"], v["vote"], v["rationale"])
        for v in vote_lines(session, flt)
    ]


def voting_report(dsn: str, year: int, fund: str | None, today: date) -> ReportContent:
    with transaction(dsn) as session:
        name = None
        if fund:
            if unknown_vote_funds(session, [fund]):
                raise HTTPException(404, "Unknown fund.")
            name = next(f["name"] for f in vote_funds(session) if f["fund_id"] == fund)
        flt = VoteFilter(year=[year], fund=[fund] if fund else [])
        against = replace(flt, against_only=True)
        totals = _figures(vote_figures(session, flt, group_by="year")["totals"])
        return voting_season.build(
            year, today, name, totals, _groups(session, flt, "category", limit=500), _groups(session, flt, "region", limit=50),
            _groups(session, flt, "company", sort="against_pct", limit=10), _vote_lines(session, against))


def _number(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _simulated_ids(session: Session, company_id: UUID) -> set[int]:
    """Current facts whose data source is the simulated one (trust tier SIMULATED)."""
    f, o, d = m.CompanyFact, m.FieldObservation, m.DataSource
    query = (select(f.id).join(o, o.id == f.observation_id).join(d, d.source_id == o.source_id)
             .where(f.company_id == company_id, f.valid_to.is_(None), d.slug == SIMULATED_SLUG))
    return set(session.scalars(query))


def _metric(field_id: str) -> str | None:
    return metric_of(field_id) or _EXTRACTED.get(field_id)


def _extracted_money(f: view.CompanyFactRow) -> company.Money | None:
    """An extracted total in its canonical value and unit; money is shown in millions like the provider figures."""
    if f.canonical_value is None:
        return None
    unit = f.canonical_unit or ""
    return (f.canonical_value / 1e6, f"{unit} million") if len(unit) == 3 and unit.isupper() else (f.canonical_value, unit)


def _provider_totals(facts: list[view.CompanyFactRow], metric: str) -> dict[int, company.Money]:
    """Per year the provider total (basis empty) whose period end is latest in that year."""
    best: dict[int, company.Money] = {}
    for f in sorted((f for f in facts if metric_of(f.field_id) == metric and f.basis == "" and f.period_end and _number(f.value) is not None), key=lambda f: (f.period_end, f.field_id)):
        best[f.period_end.year] = (float(f.value), f.unit or "")
    return best


def _extracted_totals(facts: list[view.CompanyFactRow], metric: str) -> dict[int, company.Money]:
    """Per year the extracted total that stands in for a provider total, whatever its basis text. A year whose latest period
    end holds two different values gets none: there is no way to choose between them."""
    ends: dict[int, date] = {}
    values: dict[int, set[company.Money]] = {}
    for f in facts:
        money = _extracted_money(f) if metric_of(f.field_id) is None and _metric(f.field_id) == metric and f.period_end else None
        if money is None:
            continue
        year = f.period_end.year
        if f.period_end > ends.get(year, f.period_end):
            values[year] = set()
        ends[year] = max(f.period_end, ends.get(year, f.period_end))
        if f.period_end == ends[year]:
            values.setdefault(year, set()).add(money)
    return {year: next(iter(v)) for year, v in values.items() if len(v) == 1}


def _latest_per_year(facts: list[view.CompanyFactRow], metric: str) -> dict[int, company.Money]:
    """The provider total of each year; where a year has none, the approved extracted total."""
    return _extracted_totals(facts, metric) | _provider_totals(facts, metric)


def _segments(session: Session, company_id: UUID, facts: list[view.CompanyFactRow]) -> tuple[int | None, list[company.Segment]]:
    """The published segments of the company's own report when there are any, as the ledger reads them, else the provider's."""
    if (own := published_segments(session, company_id)) is not None:
        return own.fy, [company.Segment(a.axis, i.name, float(i.value), i.unit or "", i.share_pct) for a in own.axes for i in a.items]
    parts = [f for f in facts if metric_of(f.field_id) == "revenue" and f.basis and f.period_end and _number(f.value) is not None]
    if not parts:
        return None, []
    end = max(f.period_end for f in parts)
    total = next((f.value for f in facts if metric_of(f.field_id) == "revenue" and f.basis == "" and f.period_end == end and _number(f.value) is not None), None)
    items = []
    for f in sorted((f for f in parts if f.period_end == end), key=lambda f: (-f.value, f.basis)):
        axis, _, name = f.basis.partition(":")
        items.append(company.Segment(axis, name, float(f.value), f.unit or "", None if total is None else pct(f.value, total)))
    return end.year, items


def _engagements(session: Session, company_id: UUID) -> list[tuple[str, str, date | None]]:
    rows = session.execute(text("SELECT theme, status, started_at FROM stw_engagements WHERE company_uuid = :id "
                                "ORDER BY started_at DESC NULLS LAST, engagement_id"), {"id": company_id})
    return [(theme.replace("_", " "), status, started.date() if started else None) for theme, status, started in rows]


def company_report(dsn: str, ref: str, today: date, holdings=None, one_page: bool = False) -> ReportContent:
    """`holdings`: the portfolio store, or None when the reader may not see holdings. `one_page`: the fact sheet instead of the long report."""
    with transaction(dsn) as session:
        company_id = view.resolve_ref(session, ref)
        if company_id is None:
            raise HTTPException(404, "Unknown company.")
        row = session.get(m.Company, company_id)
        all_facts = view.facts(session, company_id, limit=_MAX_FACTS)
        simulated = _simulated_ids(session, company_id)
        in_review = [f for f in all_facts if f.fact_id not in simulated and f.status in _NOT_SHOWN]
        shown = [f for f in all_facts if f.fact_id not in simulated and f.status not in _NOT_SHOWN]
        wanted = [f for f in shown if _metric(f.field_id) in _METRICS]
        pending = frozenset(k for f in in_review if (f.basis == "" or metric_of(f.field_id) is None) and (k := _metric(f.field_id)) in _METRICS)
        segment_year, segments = _segments(session, company_id, wanted)
        metrics = {k: _latest_per_year(wanted, k) for k in _METRICS}
        meetings = war_room.meetings(session, company_id)
        votes, against = overview_inputs.votes(meetings, row.name)
        inputs = company.CompanyInputs(
            name=row.name, country=row.country, sector=row.sector, metrics=metrics,
            segment_year=segment_year, segments=segments, votes=votes,
            vote_lines=against,
            engagements=_engagements(session, company_id),
            sources=sorted(Counter(f.source_label for f in wanted).items()), in_review=len(in_review), simulated=len(simulated), pending=pending,
            own_report=tuple(sorted(set(_extracted_totals(wanted, "capex")) - set(_provider_totals(wanted, "capex")))),
            overview=overview_inputs.read(session, company_id, metrics, meetings, holdings, today))
        return (fact_sheet if one_page else company).build(inputs, today)


def project_report_content(project_id: str, addon: str | None, sector: str | None, run_store, flows, today: date) -> ReportContent:
    try:
        name, data = project_results(project_id, run_store, flows, addon, sector)
    except ProjectError as exc:
        text = str(exc)
        raise HTTPException(404, "Unknown add-on." if addon and "Add-on" in text else "Unknown sector." if sector and "sector" in text else "Unknown project.") from exc
    inputs = ProjectInputs(
        project=name, year=data.year, fields=[(f.field_id, f.name) for f in data.fields],
        rows=[(r.name, {k: ResultCellIn(c.value, c.unit, c.status) for k, c in r.values.items()}) for r in data.rows])
    return project_report.build(inputs, today)


