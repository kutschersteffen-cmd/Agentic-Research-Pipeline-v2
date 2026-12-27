"""Response shapes of the Company Ledger API (spec company-data-model, slice 6): the company list, the head every
ledger tab shares, the value row, and what each tab returns."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from arp.db import models as m
from arp.db.company_view import HolderOut, IdentifierOut
from arp.platform.semantic.query_engine import CompanyDriver

Tab = Literal[
    "profile", "activities", "trends", "finances", "segments", "relations", "transition", "stewardship", "holdings",
    "sources", "statements",
]


class Money(BaseModel):
    value: float
    unit: str | None
    fy: int  # the year of the value's period end


class Filing(BaseModel):
    doc_id: str
    doc_type: str
    fiscal_year: int | None
    source_url: str | None


class SegmentShare(BaseModel):
    name: str
    share_pct: float | None


class Metrics(BaseModel):
    """The figures the list rows and the ledger head share."""

    latest_filing: Filing | None = None
    revenue: Money | None = None
    capex: Money | None = None
    rnd: Money | None = None
    capex_pct: float | None = None
    rnd_pct: float | None = None
    top_segment: SegmentShare | None = None


class CompanyListRow(Metrics):
    id: UUID
    name: str
    ticker: str | None
    country: str | None
    sector: str | None


class CompanyList(BaseModel):
    total: int
    rows: list[CompanyListRow]
    countries: list[str]  # the countries of the companies matching every filter but `country`, so a country filter can be switched


class CompanyBrief(BaseModel):
    id: UUID
    name: str


class LedgerHead(BaseModel):
    id: UUID
    name: str
    ticker: str | None
    sector: str | None
    country: str | None
    identifiers: list[IdentifierOut]
    parent: CompanyBrief | None
    latest_filing: Filing | None
    revenue: Money | None
    capex: Money | None
    rnd: Money | None
    capex_pct: float | None
    rnd_pct: float | None


class ValueRow(BaseModel):
    fact_id: int
    field_id: str
    label: str
    fy: int | None
    period_end: date | None
    value: Any
    unit: str | None
    basis: str
    source_kind: m.SourceKind
    source_label: str
    status: m.FactStatus
    marks: list[str]  # `simulated`, `pending_review`


class RiskLine(BaseModel):
    title: str
    theme: str


class Concentration(BaseModel):
    top_segment: SegmentShare | None


class ProfileContent(BaseModel):
    risks: list[RiskLine]
    risk_count: int
    concentration: Concentration
    description: ValueRow | None = None
    employees: ValueRow | None = None


class ClassificationRow(BaseModel):
    scheme: str
    code: str
    title: str | None = None  # the code's name, for GICS and NACE
    share_pct: float | None
    basis: str
    source: str
    marks: list[str]  # `mapped`


class ThemeRun(BaseModel):
    run_id: str
    created_at: datetime


class ThemeEvidence(BaseModel):
    """A text that matched a tracked theme's activity: the keyword that made it match and the sentence around it."""

    content_hash: str
    title: str
    url: str
    published_at: str | None
    activity_id: str
    keyword: str
    snippet: str


class TrackedThemeLine(BaseModel):
    """A tracked theme (spec theme-tracking) that texts tied to this company; the router fills it, as this module may not
    import a domain."""

    candidate_id: str
    name: str
    flag: str
    period: str
    mention_count: int
    role: str | None
    role_rationale: str | None
    in_company_search: bool
    evidence: list[ThemeEvidence]


class ExposureRow(BaseModel):
    """A company's verdict on one theme graph node in its newest run of a taxonomy (spec ontology-context). Shares are
    fractions from 0 to 1."""

    taxonomy_id: str
    taxonomy_version: int
    node_id: str
    node_name: str
    activity_id: str
    verdict: str
    exposure_estimate: str
    share: float | None
    share_low: float | None
    share_high: float | None
    basis: str | None
    role: str | None
    run_id: str
    evidence_count: int


class ActivitiesContent(BaseModel):
    classifications: list[ClassificationRow]
    themes: list[ThemeRun]
    exposures: list[ExposureRow] = []
    tracked_themes: list[TrackedThemeLine] = []
    drivers: list[CompanyDriver] = []  # the router fills it from the drivers read (spec theme-drivers, slice 3)


class SeriesContent(BaseModel):
    """Trends and finances: each series is aligned with `years`."""

    years: list[int]
    series: dict[str, list[ValueRow | None]]


class TrendsContent(SeriesContent):
    cagr_pct: float | None


class SegmentItem(BaseModel):
    name: str
    value: float
    share_pct: float | None
    unit: str | None = Field(None, exclude_if=lambda v: v is None)  # as printed; absent where the old `USD million` reading applies


class SegmentAxis(BaseModel):
    axis: str
    fy: int | None  # the year of its amounts: the company's own report and the provider can differ
    items: list[SegmentItem]


class SegmentsContent(BaseModel):
    fy: int | None
    axes: list[SegmentAxis]


class RelationRow(BaseModel):
    kind: str
    company: CompanyBrief
    share_pct: float | None
    source: str
    quote: str | None
    grounded: bool
    effective_date: date


class RelationsContent(BaseModel):
    out: list[RelationRow]
    in_: list[RelationRow] = Field(serialization_alias="in")


class TransitionContent(BaseModel):
    rows: list[ValueRow]


class EngagementLine(BaseModel):
    engagement_id: str
    status: str | None
    theme: str | None


class VoteMeetingLine(BaseModel):
    meeting_id: str
    meeting_date: datetime | None
    meeting_type: str | None
    items: int


class StewardshipContent(BaseModel):
    engagements: list[EngagementLine]
    votes: list[VoteMeetingLine]


class HoldingsContent(BaseModel):
    holders: list[HolderOut]
    holders_available: bool


class DocumentLine(BaseModel):
    doc_id: str
    doc_type: str
    title: str
    published_at: date | None


class RunLine(BaseModel):
    run_id: str
    run_type: str
    status: str
    created_at: datetime


class ProviderLoad(BaseModel):
    source_label: str
    as_of: date | None


class SourcesContent(BaseModel):
    documents: list[DocumentLine]
    runs: list[RunLine]
    provider_loads: list[ProviderLoad]


Content = (
    ProfileContent | ActivitiesContent | TrendsContent | SeriesContent | SegmentsContent | RelationsContent
    | TransitionContent | StewardshipContent | HoldingsContent | SourcesContent
)


class LedgerOut(BaseModel):
    head: LedgerHead
    tab: Tab
    content: Content
