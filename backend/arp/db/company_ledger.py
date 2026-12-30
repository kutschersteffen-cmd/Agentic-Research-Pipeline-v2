"""The Company Ledger: one company's head and its ten tabs (spec company-data-model, slice 6). Reads only; every
number comes from facts, classifications, relations, documents and runs that other code wrote."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from arp.core.fiscal_year import fiscal_year_of
from arp.core.nace import nace_title
from arp.db import company_view as view
from arp.db import models as m
from arp.db.company_data import company_names, relations_at
from arp.db.company_ledger_models import (
    ActivitiesContent,
    ClassificationRow,
    CompanyBrief,
    Concentration,
    Content,
    DocumentLine,
    EngagementLine,
    ExposureRow,
    HoldingsContent,
    LedgerHead,
    LedgerOut,
    ProfileContent,
    ProviderLoad,
    RelationRow,
    RelationsContent,
    RiskLine,
    RunLine,
    SegmentAxis,
    SegmentItem,
    SegmentsContent,
    SeriesContent,
    SourcesContent,
    StewardshipContent,
    Tab,
    ThemeRun,
    TransitionContent,
    TrendsContent,
    ValueRow,
    VoteMeetingLine,
)
from arp.db.company_list import (
    HEAD_METRICS,
    figure_like,
    latest_filings,
    metric_of,
    metrics_of,
    pct,
    revenue_parts,
    strata_points,
    totals_by_year,
)
from arp.db.origin_facts import PUBLISHED, origin_facts, segment_facts
from arp.db.postgres_models import ThemeGraphNodeModel
from arp.db.runs import HIDDEN_RUN_TYPES
from arp.db.strata_dataset import gics_titles, shown_source
from arp.db.theme_exposure_read import current_exposures
from arp.db.to_observations import theme_field_id
from arp.schemas.company_profile_fields import DESCRIPTION, EMPLOYEES
from arp.schemas.segment_fields import EXTERNAL, GROUP

TREND_METRICS = HEAD_METRICS
FINANCE_METRICS = ("operating_income", "free_cash_flow", "net_debt")
# Every key figure SEC company facts have, as the statements print them (spec sec-filings, slice 2)
STATEMENT_METRICS = (
    "revenue", "gross_profit", "sga", "rnd", "depreciation", "operating_income", "income_tax", "net_income", "eps_diluted", "diluted_shares",
    "operating_cash_flow", "capex", "free_cash_flow", "investing_cash_flow", "financing_cash_flow", "dividends", "buybacks", "stock_compensation",
    "total_assets", "current_assets", "cash", "goodwill", "total_liabilities", "current_liabilities", "long_term_debt", "equity",
)  # fmt: skip
TREND_YEARS = 5
SEGMENT_AXES = ("segment", "operating_segment")  # the breakdowns shown as `By segment`
RISKS_SHOWN = 10
VOTES_SHOWN = 10
FILED_VOTES = "npx_urth_demo"  # the filed votes of the index fund, a benchmark and not our own (arp.stewardship.npx_load.SOURCE)
_ALL = 5000  # `facts()` needs a limit; no company has more current facts of one tab


@dataclass(frozen=True)
class Ctx:
    session: Session
    company_id: UUID
    today: date
    store: object  # the portfolio store, for the holdings tab
    questions: dict[str, str]  # field id -> the indicator question that labels it on the transition tab


def _labels(session: Session, field_ids: set[str]) -> dict[str, str]:
    rows = session.execute(select(m.FieldDefinition.field_id, m.FieldDefinition.name)
                           .where(m.FieldDefinition.field_id.in_(field_ids)).order_by(m.FieldDefinition.version))
    return dict(rows.all())  # later versions win


def _marks(f: view.CompanyFactRow) -> list[str]:
    return [mark for mark, on in (("simulated", f.source_kind == "simulated"), ("pending_review", f.status == m.FactStatus.PENDING_REVIEW)) if on]


def _year_of(f: view.CompanyFactRow) -> int | None:
    if f.period_end is None:
        return None
    return fiscal_year_of(f.period_end) if metric_of(f.field_id) else f.period_end.year


def _value_rows(facts: list[view.CompanyFactRow], session: Session, labels: dict[str, str] | None = None) -> dict[int, ValueRow]:
    """fact id -> value row; `labels` (field id -> text) wins over the field definition's name."""
    names = _labels(session, {f.field_id for f in facts}) | (labels or {})
    return {f.fact_id: ValueRow(
        fact_id=f.fact_id, field_id=f.field_id, label=names.get(f.field_id, f.field_id),
        fy=_year_of(f), period_end=f.period_end, value=f.value, unit=f.unit,
        basis=f.basis, source_kind=f.source_kind, source_label=f.source_label, status=f.status, marks=_marks(f))
        for f in facts}


def _facts_like(ctx: Ctx, *patterns: str) -> list[view.CompanyFactRow]:
    return view.facts(ctx.session, ctx.company_id, field_like=patterns, limit=_ALL, doubtful=False)


def _head(ctx: Ctx) -> LedgerHead:
    s, cid = ctx.session, ctx.company_id
    company = s.get(m.Company, cid)
    identifiers = [i for i in view.identifiers_of(s, cid) if i.scheme != m.IdScheme.MERGED_INTO]
    parent_ids = [r.subject_id for r in relations_at(s, ctx.today, kind="parent_of", company_id=cid) if r.object_id == cid]
    parent = CompanyBrief(id=parent_ids[0], name=company_names(s, set(parent_ids[:1]))[parent_ids[0]]) if parent_ids else None
    figures = metrics_of(strata_points(s, [cid]).get(cid, []), latest_filings(s, [cid]).get(cid))
    return LedgerHead(
        id=cid, name=company.name, ticker=next((i.value for i in identifiers if i.scheme == "TICKER"), None),
        sector=company.sector, country=company.country, identifiers=identifiers, parent=parent,
        **{k: v for k, v in figures if k != "top_segment"})


def profile_values(session: Session, company_id: UUID) -> dict[str, ValueRow]:
    """The newest published value of each field of the company profile, by field id."""
    origins = {(o.field_id, o.period_end): o.origin_id for o in origin_facts((DESCRIPTION, EMPLOYEES), [company_id], session=session)}
    if not origins:
        return {}
    ids = {field_id.replace("_", "\\_") for field_id, _ in origins}  # a project's copy of the schema publishes under its own ids
    facts = [f for f in view.facts(session, company_id, field_like=sorted(ids), limit=_ALL)
             if f.status in PUBLISHED and (f.field_id, f.period_end) in origins]
    rows = _value_rows(facts, session)
    newest = sorted(facts, key=lambda f: (f.period_end or date.min, f.valid_from))
    return {origins[f.field_id, f.period_end]: rows[f.fact_id] for f in newest}  # the newest comes last and wins


def _profile(ctx: Ctx) -> ProfileContent:
    risks = view.risk_factors(ctx.session, ctx.company_id).risks
    figures = metrics_of(strata_points(ctx.session, [ctx.company_id]).get(ctx.company_id, []), None)
    said = profile_values(ctx.session, ctx.company_id)
    return ProfileContent(description=said.get(DESCRIPTION), employees=said.get(EMPLOYEES),
                          risks=[RiskLine(title=r.heading, theme=r.theme) for r in risks[:RISKS_SHOWN]], risk_count=len(risks),
                          concentration=Concentration(top_segment=figures.top_segment))


def _exposures(ctx: Ctx) -> list[ExposureRow]:
    """The company's `include` and `uncertain` exposures (newest run per taxonomy), largest share first."""
    s = ctx.session
    rows = [e for e in current_exposures(s, ctx.company_id) if e.verdict != "exclude"]
    if not rows:
        return []
    nodes = {(n.taxonomy_id, n.taxonomy_version, n.node_id): n.name for n in s.scalars(
        select(ThemeGraphNodeModel).where(ThemeGraphNodeModel.node_id.in_({e.node_id for e in rows})))}
    cites = {(run_id, field_id): n for run_id, field_id, n in s.execute(
        select(m.FieldObservation.run_id, m.FieldObservation.field_id, func.count(m.ValueCitation.id))
        .join(m.ValueCitation, m.ValueCitation.observation_id == m.FieldObservation.id)
        .where(m.FieldObservation.company_id == ctx.company_id, m.FieldObservation.run_id.in_({e.run_id for e in rows}))
        .group_by(m.FieldObservation.run_id, m.FieldObservation.field_id))}

    def number(value) -> float | None:
        return None if value is None else float(value)

    out = [ExposureRow(
        taxonomy_id=e.taxonomy_id, taxonomy_version=e.taxonomy_version, node_id=e.node_id,
        node_name=nodes[e.taxonomy_id, e.taxonomy_version, e.node_id], activity_id=e.activity_id, verdict=e.verdict,
        exposure_estimate=e.exposure_estimate, share=number(e.share), share_low=number(e.share_low),
        share_high=number(e.share_high), basis=e.basis, role=e.role, run_id=e.run_id,
        evidence_count=cites.get((e.run_id, theme_field_id(e.activity_id)), 0)) for e in rows]
    return sorted(out, key=lambda x: (x.share is None, -(x.share or 0), x.node_name, x.taxonomy_id))


def _class_title(scheme: str, code: str) -> str | None:
    if scheme == "GICS":
        return gics_titles().get(code)
    return nace_title(code, scheme.removeprefix("NACE")) if scheme in ("NACE2", "NACE2.1") else None


def _activities(ctx: Ctx) -> ActivitiesContent:
    s, k = ctx.session, m.CompanyClassification
    classes = s.scalars(select(k).where(k.company_id == ctx.company_id, k.valid_to.is_(None)).order_by(k.scheme, k.code))
    runs = s.execute(
        select(m.Run.run_id, m.Run.created_at).join(m.RunCompany, m.RunCompany.run_id == m.Run.run_id)
        .where(m.Run.run_type == "theme", m.RunCompany.company_id == ctx.company_id).order_by(m.Run.created_at.desc(), m.Run.run_id))
    return ActivitiesContent(
        classifications=[ClassificationRow(
            scheme=c.scheme, code=c.code, title=_class_title(c.scheme, c.code), share_pct=None if c.share_pct is None else float(c.share_pct), basis=c.basis,
            source=shown_source(c.source), marks=["mapped"] if c.basis == "mapped" else []) for c in classes],
        themes=[ThemeRun(run_id=r, created_at=t) for r, t in runs], exposures=_exposures(ctx))


Picked = dict[str, dict[int, view.CompanyFactRow]]  # metric -> year -> the fact shown for that year


def _picked(ctx: Ctx, metrics: tuple[str, ...]) -> Picked:
    facts = _facts_like(ctx, *(p for k in metrics for p in figure_like(k)))
    return {k: totals_by_year(facts, k) for k in metrics}


def _years(picked: Picked) -> list[int]:
    """The newest years that have a revenue, capex or R&D value, oldest first."""
    return sorted({y for k in TREND_METRICS for y in picked[k]})[-TREND_YEARS:]


def _aligned(ctx: Ctx, picked: Picked, years: list[int], metrics: tuple[str, ...]) -> dict[str, list[ValueRow | None]]:
    """For each metric one value row per year, None where it has none."""
    rows = _value_rows([f for k in metrics for y in years if (f := picked[k].get(y))], ctx.session)
    return {k: [rows[picked[k][y].fact_id] if y in picked[k] else None for y in years] for k in metrics}


def _trends(ctx: Ctx) -> TrendsContent:
    picked = _picked(ctx, TREND_METRICS)
    years = _years(picked)
    with_revenue = [y for y in years if y in picked["revenue"]]
    cagr = None
    if len(with_revenue) >= 2:
        first, last = (float(picked["revenue"][y].value) for y in (with_revenue[0], with_revenue[-1]))
        if first > 0:
            cagr = round(((last / first) ** (1 / (with_revenue[-1] - with_revenue[0])) - 1) * 100, 1)
    return TrendsContent(years=years, series=_aligned(ctx, picked, years, TREND_METRICS), cagr_pct=cagr)


def _finances(ctx: Ctx) -> SeriesContent:
    picked = _picked(ctx, (*TREND_METRICS, *FINANCE_METRICS))
    years = _years(picked)
    return SeriesContent(years=years, series=_aligned(ctx, picked, years, FINANCE_METRICS))


def _statements(ctx: Ctx) -> SeriesContent:
    picked = _picked(ctx, STATEMENT_METRICS)
    years = _years(picked)
    return SeriesContent(years=years, series=_aligned(ctx, picked, years, STATEMENT_METRICS))


def _published_segments(session: Session, company_id: UUID) -> SegmentAxis | None:
    """The published `seg_revenue_external` of the latest year, one run per year (`segment_facts`); none when there is none."""
    facts = segment_facts([company_id], session=session)
    external = [f for f in facts if f.origin_id == EXTERNAL and f.period_end and isinstance(f.value, int | float)]
    if not external:
        return None
    end = max(f.period_end for f in external)

    def amount(f) -> float:  # canonical, so segments in millions and a group in billions still compare
        return float(f.value if f.canonical_value is None else f.canonical_value)

    total = next((amount(f) for f in facts if f.origin_id == GROUP and f.period_end == end and isinstance(f.value, int | float)), None)
    items = [SegmentItem(name=f.basis.removeprefix("segment:"), value=f.value, share_pct=None if total is None else pct(amount(f), total), unit=f.unit)
             for f in sorted((f for f in external if f.period_end == end), key=lambda f: (-amount(f), f.basis))]
    return SegmentAxis(axis="segment", fy=end.year, items=items)


def _provider_segments(facts: list[view.CompanyFactRow]) -> list[SegmentAxis]:
    """The provider's breakdowns of the latest year that has one."""
    parts = revenue_parts(facts)
    if not parts:
        return []
    end = max(f.period_end for f in parts)
    total = totals_by_year(facts, "revenue").get(fiscal_year_of(end))
    axes: dict[str, list[SegmentItem]] = {}
    for f in sorted((f for f in parts if f.period_end == end), key=lambda f: (-f.value, f.basis)):
        axis, _, name = f.basis.partition(":")
        axes.setdefault(axis, []).append(SegmentItem(name=name, value=f.value, share_pct=None if total is None else pct(f.value, total.value)))
    return [SegmentAxis(axis=a, fy=fiscal_year_of(end), items=i) for a, i in axes.items()]


def segment_axes(session: Session, company_id: UUID, facts: list[view.CompanyFactRow]) -> list[SegmentAxis]:
    """Where the revenue comes from: the published segments of the company's own report stand in for the provider's segments;
    the provider's regions and product lines (read from `facts`) stay."""
    provider = _provider_segments(facts)
    if (own := _published_segments(session, company_id)) is not None:
        provider = [own, *(a for a in provider if a.axis not in SEGMENT_AXES)]
    return sorted(provider, key=lambda a: a.axis)


def _segments(ctx: Ctx) -> SegmentsContent:
    axes = segment_axes(ctx.session, ctx.company_id, _facts_like(ctx, *figure_like("revenue")))
    return SegmentsContent(fy=max((a.fy for a in axes if a.fy), default=None), axes=axes)


def _relations(ctx: Ctx) -> RelationsContent:
    rels = relations_at(ctx.session, ctx.today, company_id=ctx.company_id)
    names = company_names(ctx.session, {i for r in rels for i in (r.subject_id, r.object_id)})

    def row(r: m.CompanyRelation, other: UUID) -> RelationRow:
        return RelationRow(
            kind=r.kind, company=CompanyBrief(id=other, name=names[other]), share_pct=None if r.share_pct is None else float(r.share_pct),
            source=shown_source(r.source), quote=r.quote, grounded=r.grounded, effective_date=r.effective_date)

    def lines(rows: list[RelationRow]) -> list[RelationRow]:
        return sorted(rows, key=lambda x: (x.company.name, x.kind))

    return RelationsContent(
        out=lines([row(r, r.object_id) for r in rels if r.subject_id == ctx.company_id]),
        in_=lines([row(r, r.subject_id) for r in rels if r.object_id == ctx.company_id]))


def _transition(ctx: Ctx) -> TransitionContent:
    facts = _facts_like(ctx, "tp\\_%", "tc\\_%")
    rows = _value_rows(facts, ctx.session, ctx.questions)
    return TransitionContent(rows=[rows[f.fact_id] for f in facts])


def _stewardship(ctx: Ctx) -> StewardshipContent:
    s, params = ctx.session, {"id": ctx.company_id, "n": VOTES_SHOWN, "filed": FILED_VOTES}
    engagements = s.execute(text("""SELECT engagement_id, status, theme FROM stw_engagements WHERE company_uuid = :id
        ORDER BY started_at DESC NULLS LAST, engagement_id"""), params)
    meetings = s.execute(text("""SELECT v.meeting_id, v.meeting_date, v.meeting_type,
        (SELECT count(*) FROM vote_items i WHERE i.meeting_id = v.meeting_id) FROM vote_meetings v WHERE v.company_uuid = :id
        AND v.source <> :filed
        ORDER BY v.meeting_date DESC NULLS LAST, v.meeting_id LIMIT :n"""), params)
    return StewardshipContent(engagements=[EngagementLine(engagement_id=a, status=b, theme=c) for a, b, c in engagements],
                              votes=[VoteMeetingLine(meeting_id=a, meeting_date=b, meeting_type=c, items=n) for a, b, c, n in meetings])


def _holdings(ctx: Ctx) -> HoldingsContent:
    holders = view.holders_of(ctx.session, ctx.company_id, ctx.store, ctx.today) if ctx.store is not None else []
    return HoldingsContent(holders=holders, holders_available=ctx.store is not None)


def _sources(ctx: Ctx) -> SourcesContent:
    s, cid = ctx.session, ctx.company_id
    docs = s.scalars(select(m.Document).where(m.Document.company_id == cid).order_by(m.Document.published_at.desc().nulls_last(), m.Document.doc_id))
    runs = s.execute(
        select(m.Run.run_id, m.Run.run_type, m.Run.status, m.Run.created_at).join(m.RunCompany, m.RunCompany.run_id == m.Run.run_id)
        .where(m.RunCompany.company_id == cid, m.Run.run_type.not_in(HIDDEN_RUN_TYPES)).order_by(m.Run.created_at.desc(), m.Run.run_id)).all()
    f, o, load, src = m.CompanyFact, m.FieldObservation, m.SourceLoad, m.DataSource
    loads = s.execute(
        select(src.slug, src.name, func.max(load.as_of)).select_from(f).join(o, o.id == f.observation_id)
        .join(load, load.load_id == o.load_id).join(src, src.source_id == load.source_id)
        .where(f.company_id == cid, f.valid_to.is_(None)).group_by(src.slug, src.name).order_by(src.name))
    return SourcesContent(
        documents=[DocumentLine(doc_id=d.doc_id, doc_type=d.doc_type, title=d.title, published_at=d.published_at) for d in docs],
        runs=[RunLine(run_id=r.run_id, run_type=r.run_type, status=str(r.status), created_at=r.created_at) for r in runs],
        provider_loads=[ProviderLoad(source_label=shown_source(slug, name), as_of=as_of) for slug, name, as_of in loads])


TABS: dict[str, Callable[[Ctx], Content]] = {
    "profile": _profile, "activities": _activities, "trends": _trends, "finances": _finances, "segments": _segments,
    "relations": _relations, "transition": _transition, "stewardship": _stewardship, "holdings": _holdings, "sources": _sources,
    "statements": _statements,
}


def ledger(session: Session, company_id: UUID, tab: Tab, *, today: date, store=None, questions: dict[str, str] | None = None) -> LedgerOut:
    ctx = Ctx(session, company_id, today, store, questions or {})
    return LedgerOut(head=_head(ctx), tab=tab, content=TABS[tab](ctx))
