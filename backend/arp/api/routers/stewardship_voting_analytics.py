"""StewardIQ Institutional Voting Analytics & Dashboard Studio API routes
(spec stewardiq-voting-studio).

Mounted under `/api/stewardship/voting/analytics/*`. Backed exclusively by the ISS VDS Postgres tables (`vds_funds`, `vds_meetings`, `vds_meeting_funds`, `vds_ballot_items`)
and Postgres JSONB custom dashboard persistence (`app_documents`).
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import settings_dep
from arp.config import Settings
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq import vds_analytics, vds_dashboards, vds_exports

router = APIRouter(prefix="/api/stewardship/voting/analytics", tags=["stewardship"])


class FundOptionOut(BaseModel):
    fund_id: int
    fund_name: str
    fund_family_name: str


class FilterPayload(BaseModel):
    years: list[int] = Field(default_factory=list)
    countries: list[str] = Field(default_factory=list)
    companies: list[str] = Field(default_factory=list)
    sectors: list[str] = Field(default_factory=list)
    company_basket: str | None = None
    meeting_types: list[str] = Field(default_factory=list)
    fund_families: list[str] = Field(default_factory=list)
    fund_ids: list[int] = Field(default_factory=list)
    fund_group_id: str | None = None
    esg_pillars: list[str] = Field(default_factory=list)
    sponsors: list[str] = Field(default_factory=list)
    proposal_categories: list[str] = Field(default_factory=list)
    house_votes: list[str] = Field(default_factory=list)
    policy_clauses: list[str] = Field(default_factory=list)
    against_only: bool = False
    search: str | None = None


class FilterOptionsOut(BaseModel):
    years: list[int]
    countries: list[str]
    companies: list[str] = Field(default_factory=list)
    sectors: list[str] = Field(default_factory=list)
    company_baskets: list[str] = Field(default_factory=list)
    meeting_types: list[str]
    fund_families: list[str]
    funds: list[FundOptionOut] = Field(default_factory=list)
    proposal_categories: list[str] = Field(default_factory=list)
    house_votes: list[str]
    policy_clauses: list[str]


class OverviewOut(BaseModel):
    unique_meetings: int
    fund_meetings: int
    countries: int
    active_funds: int
    ballot_meetings: int
    proposals: int
    votable_proposals: int
    dissent_count: int
    dissent_rate_pct: float
    with_rationale: int


class WidgetColumnOut(BaseModel):
    key: str
    label: str


class WidgetPointOut(BaseModel):
    label: str
    value: float | int
    secondary: int
    share_pct: float
    values: dict[str, float | int] = Field(default_factory=dict)


class WidgetQueryIn(BaseModel):
    dimension: vds_analytics.Dimension
    metric: vds_analytics.Metric
    metrics: list[vds_analytics.Metric] = Field(default_factory=list)
    limit: int = Field(default=12, ge=1, le=50)
    sort_dir: Literal["desc", "asc"] = "desc"
    filters: FilterPayload = Field(default_factory=FilterPayload)


class WidgetQueryOut(BaseModel):
    dimension: str
    metric: str
    metrics: list[str] = Field(default_factory=list)
    columns: list[WidgetColumnOut] = Field(default_factory=list)
    total: int
    points: list[WidgetPointOut]


class ProposalRowOut(BaseModel):
    id: int
    year: int
    meeting_id: int
    company_name: str
    ticker: str
    country: str
    meeting_date: str
    meeting_type: str
    item_number: str
    proposal_text: str
    mgmt_rec: str
    house_vote: str
    voted_against_mgmt: bool
    esg_pillar: str = "G"
    sponsor: str = "Management"
    proposal_category: str = "Other / Routine"
    policy_clause: str
    rationale: str


class ProposalsQueryIn(BaseModel):
    filters: FilterPayload = Field(default_factory=FilterPayload)
    limit: int = Field(default=50, ge=1, le=500)
    offset: int = Field(default=0, ge=0)


class ProposalsQueryOut(BaseModel):
    total: int
    items: list[ProposalRowOut]


class WidgetSpec(BaseModel):
    widget_id: str
    title: str
    subtitle: str = ""
    chart_type: Literal["bar", "hbar", "line", "donut", "stacked", "table"] = "bar"
    dimension: vds_analytics.Dimension
    metric: vds_analytics.Metric
    metrics: list[vds_analytics.Metric] = Field(default_factory=list)
    limit: int = Field(default=12, ge=1, le=50)
    sort_dir: Literal["desc", "asc"] = "desc"
    span: Literal[1, 2] = 1


class DashboardIn(BaseModel):
    dashboard_id: str | None = None
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=400)
    default_filters: dict[str, Any] = Field(default_factory=dict)
    widgets: list[WidgetSpec] = Field(default_factory=list)


class DashboardOut(BaseModel):
    dashboard_id: str
    name: str
    description: str = ""
    builtin: bool = False
    default_filters: dict[str, Any] = Field(default_factory=dict)
    widgets: list[WidgetSpec] = Field(default_factory=list)
    created_by: str | None = None
    updated_by: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class DuplicateDashboardIn(BaseModel):
    name: str | None = None


class ExportRequestIn(BaseModel):
    dashboard_id: str | None = None
    dashboard: DashboardIn | None = None
    filters: FilterPayload = Field(default_factory=FilterPayload)
    format: Literal["xlsx", "pptx", "docx", "pdf"] = "xlsx"
    proposal_limit: int = Field(default=500, ge=10, le=2000)


_EXPORT_META = {
    "xlsx": (
        vds_exports.build_excel,
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "xlsx",
    ),
    "pptx": (
        vds_exports.build_pptx,
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "pptx",
    ),
    "docx": (
        vds_exports.build_docx,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "docx",
    ),
    "pdf": (vds_exports.build_pdf, "application/pdf", "pdf"),
}


class FundGroupIn(BaseModel):
    group_id: str | None = None
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=300)
    fund_ids: list[int] = Field(min_length=1)


class FundGroupOut(BaseModel):
    group_id: str
    name: str
    description: str = ""
    fund_ids: list[int] = Field(default_factory=list)
    created_by: str | None = None
    updated_by: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


def _resolve_filter(dsn: str, body: FilterPayload) -> vds_analytics.VotingFilter:
    raw = body.model_dump()
    if body.fund_group_id:
        grp = vds_dashboards.get_fund_group(dsn, body.fund_group_id)
        if grp is None:
            raise HTTPException(status_code=404, detail=f"Fund group '{body.fund_group_id}' not found")
        raw["fund_ids"] = sorted({*raw.get("fund_ids", []), *grp.get("fund_ids", [])})
    return vds_analytics.VotingFilter.from_dict(raw)


@router.get("/filters", response_model=FilterOptionsOut)
def get_filters(
    _user: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep),
) -> FilterOptionsOut:
    with transaction(require_dsn(settings)) as s:
        return FilterOptionsOut(**vds_analytics.get_filter_options(s))


@router.post("/overview", response_model=OverviewOut)
def post_overview(
    body: FilterPayload,
    _user: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep),
) -> OverviewOut:
    dsn = require_dsn(settings)
    flt = _resolve_filter(dsn, body)
    with transaction(dsn) as s:
        return OverviewOut(**vds_analytics.get_overview(s, flt))


@router.post("/query", response_model=WidgetQueryOut)
def post_widget_query(
    body: WidgetQueryIn,
    _user: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep),
) -> WidgetQueryOut:
    dsn = require_dsn(settings)
    flt = _resolve_filter(dsn, body.filters)
    with transaction(dsn) as s:
        res = vds_analytics.query_widget(
            s,
            flt,
            dimension=body.dimension,
            metric=body.metric,
            metrics=body.metrics or None,
            limit=body.limit,
            sort_dir=body.sort_dir,
        )
        return WidgetQueryOut(**res)


class TimelineDissentOut(BaseModel):
    item_number: str = ""
    proposal_text: str
    house_vote: str = ""
    mgmt_rec: str = ""
    voted_against_mgmt: bool = False
    esg_pillar: str = "G"
    sponsor: str = "Management"
    proposal_category: str = "Other / Routine"
    topic_key: str = ""
    policy_clause: str = ""
    rationale: str = ""
    repeat_item_years: list[int] = Field(default_factory=list)
    repeat_reason_years: list[int] = Field(default_factory=list)


class CompanyTimelineEventOut(BaseModel):
    meeting_id: int
    year: int
    meeting_date: str
    meeting_type: str
    company_name: str
    country: str = ""
    ticker: str = ""
    funds_count: int = 0
    proposals_total: int = 0
    votable_proposals: int = 0
    for_count: int = 0
    against_count: int = 0
    abstain_count: int = 0
    withhold_count: int = 0
    dissent_count: int = 0
    for_rate_pct: float = 0.0
    dissent_rate_pct: float = 0.0
    esg_counts: dict[str, int] = Field(default_factory=dict)
    key_clauses: list[str] = Field(default_factory=list)
    key_categories: list[str] = Field(default_factory=list)
    top_dissents: list[TimelineDissentOut] = Field(default_factory=list)
    agenda: list[TimelineDissentOut] = Field(default_factory=list)


class CompanyProfileOut(BaseModel):
    company_name: str = ""
    ticker: str = ""
    country: str = ""
    region: str = ""
    sector: str = ""
    gics_code: str = ""
    market_cap: str = ""
    business_model: str = ""
    segments: list[str] = Field(default_factory=list)


class LegalEntityHoldingOut(BaseModel):
    legal_entity: str
    fund_count: int = 0
    meetings_voted: int = 0


class FundHoldingOut(BaseModel):
    fund_id: int
    fund_name: str
    legal_entity: str
    meetings_voted: int = 0
    latest_meeting_date: str = ""


class CompanyPersistentIssueOut(BaseModel):
    company_name: str
    sector: str = ""
    country: str = ""
    policy_clause: str
    streak_years: int = 0
    years: list[int] = Field(default_factory=list)
    latest_year: int = 0
    status: str = "Persistent"
    latest_rationale: str = ""


class CompanyTimelineOut(BaseModel):
    company_name: str = ""
    company_profile: CompanyProfileOut | None = None
    legal_entity_holdings: list[LegalEntityHoldingOut] = Field(default_factory=list)
    fund_holdings: list[FundHoldingOut] = Field(default_factory=list)
    persistence_status: str = "None"
    persistent_issues: list[CompanyPersistentIssueOut] = Field(default_factory=list)
    events: list[CompanyTimelineEventOut] = Field(default_factory=list)


@router.post("/company-timeline", response_model=CompanyTimelineOut)
def post_company_timeline(
    body: FilterPayload,
    _user: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep),
) -> CompanyTimelineOut:
    dsn = require_dsn(settings)
    flt = _resolve_filter(dsn, body)
    with transaction(dsn) as s:
        return CompanyTimelineOut(**vds_analytics.query_company_timeline(s, flt))


class RegionalBenchmarkIn(BaseModel):
    focus: str = "Europe (ex-UK)"
    benchmark: str = "all_other"
    sector: str | None = None
    filters: FilterPayload = Field(default_factory=FilterPayload)


class BenchmarkRatesOut(BaseModel):
    proposals: int = 0
    votable: int = 0
    for_rate_pct: float = 0.0
    dissent_rate_pct: float = 0.0


class BenchmarkYearOut(BaseModel):
    year: int
    focus_dissent_pct: float = 0.0
    benchmark_dissent_pct: float = 0.0
    focus_for_pct: float = 0.0
    benchmark_for_pct: float = 0.0


class BenchmarkGapRowOut(BaseModel):
    label: str
    focus_proposals: int = 0
    focus_dissent_pct: float = 0.0
    benchmark_dissent_pct: float = 0.0
    gap_pp: float = 0.0


class EmergingTopicOut(BaseModel):
    topic: str
    pillar: str
    total: int
    for_rate_pct: float = 0.0
    growth_pct: float = 0.0
    top_region: str = "Global"
    by_year: dict[str, int] = Field(default_factory=dict)


class RegionalBenchmarkOut(BaseModel):
    focus: str
    benchmark: str
    sector: str
    focus_summary: BenchmarkRatesOut
    benchmark_summary: BenchmarkRatesOut
    yearly: list[BenchmarkYearOut] = Field(default_factory=list)
    by_category: list[BenchmarkGapRowOut] = Field(default_factory=list)
    by_sector: list[BenchmarkGapRowOut] = Field(default_factory=list)
    emerging_topics: list[EmergingTopicOut] = Field(default_factory=list)


@router.post("/regional-benchmark", response_model=RegionalBenchmarkOut)
def post_regional_benchmark(
    body: RegionalBenchmarkIn,
    _user: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep),
) -> RegionalBenchmarkOut:
    dsn = require_dsn(settings)
    flt = _resolve_filter(dsn, body.filters)
    with transaction(dsn) as s:
        return RegionalBenchmarkOut(
            **vds_analytics.query_regional_benchmark(
                s, flt, focus=body.focus, benchmark=body.benchmark, sector=body.sector
            )
        )


class CompanyPeerBenchmarkIn(BaseModel):
    company_name: str | None = None
    sector: str | None = None
    region: str | None = None
    min_votable: int = Field(default=5, ge=1, le=100)
    limit: int = Field(default=10, ge=3, le=25)
    filters: FilterPayload = Field(default_factory=FilterPayload)


class CompanyPeerRowOut(BaseModel):
    company_name: str
    country: str = ""
    ticker: str = ""
    sector: str = ""
    region: str = ""
    meetings: int = 0
    votable_proposals: int = 0
    dissent_count: int = 0
    dissent_rate_pct: float = 0.0
    for_rate_pct: float = 0.0
    vs_peer_pp: float = 0.0
    worst_rank: int = 0
    percentile: float = 50.0
    top_clauses: list[str] = Field(default_factory=list)


class CompanyPeerBenchmarkOut(BaseModel):
    peer_group_label: str
    peer_count: int = 0
    peer_avg_dissent_pct: float = 0.0
    peer_median_dissent_pct: float = 0.0
    focus_company: CompanyPeerRowOut | None = None
    worst_performers: list[CompanyPeerRowOut] = Field(default_factory=list)
    best_performers: list[CompanyPeerRowOut] = Field(default_factory=list)


@router.post("/company-peers", response_model=CompanyPeerBenchmarkOut)
def post_company_peers(
    body: CompanyPeerBenchmarkIn,
    _user: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep),
) -> CompanyPeerBenchmarkOut:
    dsn = require_dsn(settings)
    flt = _resolve_filter(dsn, body.filters)
    with transaction(dsn) as s:
        return CompanyPeerBenchmarkOut(
            **vds_analytics.query_company_peer_benchmark(
                s,
                flt,
                company_name=body.company_name,
                sector=body.sector,
                region=body.region,
                min_votable=body.min_votable,
                limit=body.limit,
            )
        )


@router.post("/proposals", response_model=ProposalsQueryOut)
def post_proposals(
    body: ProposalsQueryIn,
    _user: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep),
) -> ProposalsQueryOut:
    dsn = require_dsn(settings)
    flt = _resolve_filter(dsn, body.filters)
    with transaction(dsn) as s:
        res = vds_analytics.query_proposals(s, flt, limit=body.limit, offset=body.offset)
        return ProposalsQueryOut(**res)


@router.get("/fund-groups", response_model=list[FundGroupOut])
def list_fund_groups(
    _user: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep),
) -> list[FundGroupOut]:
    return [FundGroupOut(**g) for g in vds_dashboards.list_fund_groups(require_dsn(settings))]


@router.post("/fund-groups", response_model=FundGroupOut)
def save_fund_group(
    body: FundGroupIn,
    user: Principal = Depends(require_role("analyst")),
    settings: Settings = Depends(settings_dep),
) -> FundGroupOut:
    saved = vds_dashboards.save_fund_group(require_dsn(settings), body.model_dump(), actor=user.subject)
    return FundGroupOut(**saved)


@router.delete("/fund-groups/{group_id}", status_code=204)
def delete_fund_group(
    group_id: str,
    _user: Principal = Depends(require_role("analyst")),
    settings: Settings = Depends(settings_dep),
) -> Response:
    if not vds_dashboards.delete_fund_group(require_dsn(settings), group_id):
        raise HTTPException(status_code=404, detail=f"Fund group '{group_id}' not found")
    return Response(status_code=204)


@router.get("/dashboards", response_model=list[DashboardOut])
def list_dashboards(
    _user: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep),
) -> list[DashboardOut]:
    dsn = require_dsn(settings)
    return [DashboardOut(**d) for d in vds_dashboards.list_dashboards(dsn)]


@router.post("/dashboards", response_model=DashboardOut)
def save_dashboard(
    body: DashboardIn,
    user: Principal = Depends(require_role("analyst")),
    settings: Settings = Depends(settings_dep),
) -> DashboardOut:
    dsn = require_dsn(settings)
    saved = vds_dashboards.save_dashboard(dsn, body.model_dump(), actor=user.subject)
    return DashboardOut(**saved)


@router.post("/dashboards/{dashboard_id}/duplicate", response_model=DashboardOut)
def duplicate_dashboard(
    dashboard_id: str,
    body: DuplicateDashboardIn,
    user: Principal = Depends(require_role("analyst")),
    settings: Settings = Depends(settings_dep),
) -> DashboardOut:
    dsn = require_dsn(settings)
    copied = vds_dashboards.duplicate_dashboard(dsn, dashboard_id, name=body.name, actor=user.subject)
    if copied is None:
        raise HTTPException(status_code=404, detail=f"Dashboard '{dashboard_id}' not found")
    return DashboardOut(**copied)


@router.delete("/dashboards/{dashboard_id}", status_code=204)
def delete_dashboard(
    dashboard_id: str,
    _user: Principal = Depends(require_role("analyst")),
    settings: Settings = Depends(settings_dep),
) -> Response:
    dsn = require_dsn(settings)
    if not vds_dashboards.delete_dashboard(dsn, dashboard_id):
        raise HTTPException(status_code=404, detail="Dashboard not found or is a built-in preset")
    return Response(status_code=204)


@router.post("/export")
def export_dashboard(
    body: ExportRequestIn,
    _user: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep),
) -> Response:
    dsn = require_dsn(settings)
    dash: dict[str, Any] | None = None
    if body.dashboard is not None:
        dash = body.dashboard.model_dump()
    elif body.dashboard_id:
        dash = vds_dashboards.get_dashboard(dsn, body.dashboard_id)
    if dash is None:
        dash = dict(vds_dashboards.BUILTIN_DASHBOARDS[0])

    flt = _resolve_filter(dsn, body.filters)
    with transaction(dsn) as s:
        bundle = vds_exports.collect_export_bundle(s, dash, flt, proposal_limit=body.proposal_limit)

    builder, media_type, ext = _EXPORT_META[body.format]
    try:
        payload = builder(bundle)
    except RuntimeError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc

    slug = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in dash.get("name", "voting_report"))[:50]
    return Response(
        content=payload,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{slug}.{ext}"'},
    )


class RepeatOffenderItemOut(BaseModel):
    company_name: str
    country: str = ""
    sector: str = ""
    policy_clause: str
    streak_years: int = 0
    years: list[int] = Field(default_factory=list)
    latest_year: int = 0
    status: str = "Persistent"
    latest_rationale: str = ""


class RepeatOffendersOut(BaseModel):
    remediated_count: int = 0
    evaluated_transitions: int = 0
    remediation_rate_pct: float = 0.0
    total_repeat_offenders: int = 0
    items: list[RepeatOffenderItemOut] = Field(default_factory=list)


@router.post("/repeat-offenders", response_model=RepeatOffendersOut)
def post_repeat_offenders(
    body: FilterPayload,
    _user: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep),
) -> RepeatOffendersOut:
    dsn = require_dsn(settings)
    flt = _resolve_filter(dsn, body)
    with transaction(dsn) as s:
        return RepeatOffendersOut(**vds_analytics.query_repeat_offenders(s, flt))


class SplitVoteItemOut(BaseModel):
    company_name: str
    country: str = ""
    meeting_date: str = ""
    item_number: str = ""
    proposal_text: str = ""
    policy_clause: str = ""
    rationale: str = ""
    votes_by_entity: dict[str, str] = Field(default_factory=dict)


class SplitVotesOut(BaseModel):
    total_resolutions_checked: int = 0
    split_count: int = 0
    alignment_pct: float = 100.0
    items: list[SplitVoteItemOut] = Field(default_factory=list)


@router.post("/split-votes", response_model=SplitVotesOut)
def post_split_votes(
    body: FilterPayload,
    _user: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep),
) -> SplitVotesOut:
    dsn = require_dsn(settings)
    flt = _resolve_filter(dsn, body)
    with transaction(dsn) as s:
        return SplitVotesOut(**vds_analytics.query_split_votes(s, flt))

