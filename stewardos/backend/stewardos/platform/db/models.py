"""Unified bitemporal Company 360 ORM models.

Integrates:
1. Entity Spine & Consolidated Holdings (CorporateGroup -> Issuer -> Security -> PortfolioHolding)
2. Economic Value-Chain Ontology (ValueChainNode, ValueChainEdge, IssuerValueChainLink)
3. Company Fundamentals & Sustainability KPIs Time-Series (CompanyKPIObservation)
4. Filings & RLS-Scoped Context Chunks (CompanyFiling, ResearchChunk)
5. Engagement Record & Performance Tracking (Engagement, EngagementInteraction,
   EngagementCommitment, EngagementKPITarget)
6. ProxyBeacon Voting & Recommendation Record (ProxyMeeting, ProxyResolution,
   GovernanceFact, VoteRecommendation, VoteOverrideRequest) — Recommendation-only!
7. Governance & Immutable Audit Spine (StagedAction, StewardshipAuditLog)
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from stewardos.platform.db.session import Base


def _uuid() -> str:
    return str(uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# 1. Entity Spine & Consolidated Holdings
# ---------------------------------------------------------------------------


class CorporateGroup(Base):
    __tablename__ = "corporate_groups"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    ultimate_lei: Mapped[str | None] = mapped_column(String(20), unique=True, index=True)
    headquarters_country: Mapped[str] = mapped_column(String(3), nullable=False, default="USA")
    gics_sector: Mapped[str] = mapped_column(String(80), nullable=False)
    gics_industry: Mapped[str] = mapped_column(String(120), nullable=False)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    issuers: Mapped[list[Issuer]] = relationship(back_populates="corporate_group")


class Issuer(Base):
    __tablename__ = "issuers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    corporate_group_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("corporate_groups.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    ticker: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    cik: Mapped[str | None] = mapped_column(String(20), index=True)
    lei: Mapped[str | None] = mapped_column(String(20), unique=True, index=True)
    country: Mapped[str] = mapped_column(String(3), nullable=False, default="USA")
    sector: Mapped[str] = mapped_column(String(80), nullable=False)
    industry: Mapped[str] = mapped_column(String(120), nullable=False)
    market_cap_usd_m: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    arp_company_id: Mapped[str | None] = mapped_column(
        String(64), nullable=True, index=True
    )  # Canonical bridge to Agentic-Research-Pipeline-v2
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    corporate_group: Mapped[CorporateGroup] = relationship(back_populates="issuers")
    securities: Mapped[list[Security]] = relationship(back_populates="issuer")


class Security(Base):
    __tablename__ = "securities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    issuer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("issuers.id"), nullable=False, index=True
    )
    isin: Mapped[str] = mapped_column(String(16), nullable=False, unique=True, index=True)
    asset_class: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)

    issuer: Mapped[Issuer] = relationship(back_populates="securities")


class PortfolioHolding(Base):
    __tablename__ = "portfolio_holdings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    portfolio_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    portfolio_name: Mapped[str] = mapped_column(String(120), nullable=False)
    security_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("securities.id"), nullable=False, index=True
    )
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    market_value_usd: Mapped[float] = mapped_column(Float, nullable=False)
    weight_pct: Mapped[float] = mapped_column(Float, nullable=False)
    shares_or_par: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)


# ---------------------------------------------------------------------------
# 2. Economic Value-Chain Ontology
# ---------------------------------------------------------------------------


class ValueChainNode(Base):
    __tablename__ = "value_chain_nodes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    node_code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    stage: Mapped[str] = mapped_column(String(24), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    embedding_json: Mapped[list[float] | None] = mapped_column(JSON, nullable=True)


class ValueChainEdge(Base):
    __tablename__ = "value_chain_edges"
    __table_args__ = (
        UniqueConstraint("source_node_id", "target_node_id", "edge_type", name="uq_vc_edge"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    source_node_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("value_chain_nodes.id"), nullable=False, index=True
    )
    target_node_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("value_chain_nodes.id"), nullable=False, index=True
    )
    edge_type: Mapped[str] = mapped_column(String(24), nullable=False)
    criticality_score: Mapped[float] = mapped_column(Float, nullable=False)


class IssuerValueChainLink(Base):
    __tablename__ = "issuer_value_chain_links"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    issuer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("issuers.id"), nullable=False, index=True
    )
    vc_node_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("value_chain_nodes.id"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    revenue_share_est: Mapped[float] = mapped_column(Float, nullable=False)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="AUTO_PROPOSED")
    source_priority: Mapped[str] = mapped_column(String(32), nullable=False, default="PIPELINE")
    quote_evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


# ---------------------------------------------------------------------------
# 3. Company Fundamentals & Sustainability KPIs Time-Series
# ---------------------------------------------------------------------------


class CompanyKPIObservation(Base):
    __tablename__ = "company_kpi_observations"
    __table_args__ = (
        Index("ix_kpi_issuer_code_period", "issuer_id", "kpi_code", "period_end"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    issuer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("issuers.id"), nullable=False, index=True
    )
    kpi_code: Mapped[str] = mapped_column(String(64), nullable=False)
    kpi_label: Mapped[str] = mapped_column(String(160), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    value_numeric: Mapped[float] = mapped_column(Float, nullable=False)
    peer_median: Mapped[float | None] = mapped_column(Float, nullable=True)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    source_filing_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


# ---------------------------------------------------------------------------
# 4. Filings & RLS-Scoped Research Context Chunks
# ---------------------------------------------------------------------------


class CompanyFiling(Base):
    __tablename__ = "company_filings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    issuer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("issuers.id"), nullable=False, index=True
    )
    form_type: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    accession_number: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    filing_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    fiscal_year: Mapped[int] = mapped_column(Integer, nullable=False)
    source_url: Mapped[str] = mapped_column(String(400), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)


class ResearchChunk(Base):
    __tablename__ = "research_chunks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    issuer_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("issuers.id"), nullable=True, index=True
    )
    filing_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("company_filings.id"), nullable=True, index=True
    )
    vc_node_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    access_scope: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PUBLIC_STEWARDSHIP", index=True
    )
    doc_type: Mapped[str] = mapped_column(String(48), nullable=False)
    page_ref: Mapped[str | None] = mapped_column(String(40), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding_json: Mapped[list[float] | None] = mapped_column(JSON, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


# ---------------------------------------------------------------------------
# 5. Engagement Lifecycle & Company Performance Tracking
# ---------------------------------------------------------------------------


class Engagement(Base):
    __tablename__ = "engagements"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    issuer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("issuers.id"), nullable=False, index=True
    )
    vc_node_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("value_chain_nodes.id"), nullable=True, index=True
    )
    theme: Mapped[str] = mapped_column(String(120), nullable=False)
    thematic_program: Mapped[str] = mapped_column(
        String(120), nullable=False, default="Core Climate & Governance"
    )
    selection_rationale: Mapped[str] = mapped_column(
        Text, nullable=False, default="Selected based on consolidated AUM materiality and governance indicators."
    )
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    stage: Mapped[str] = mapped_column(String(40), nullable=False, default="STAGE_1_OBJECTIVE_SET")
    lead_analyst: Mapped[str] = mapped_column(String(120), nullable=False)
    priority_tier: Mapped[str] = mapped_column(String(16), nullable=False, default="TIER_1")
    opened_date: Mapped[date] = mapped_column(Date, nullable=False)
    last_activity_date: Mapped[date] = mapped_column(Date, nullable=False)
    next_scheduled_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    next_scheduled_agenda: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_resolution_category: Mapped[str | None] = mapped_column(String(48), nullable=True)
    escalation_triggered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class EngagementInteraction(Base):
    __tablename__ = "engagement_interactions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    engagement_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("engagements.id"), nullable=False, index=True
    )
    interaction_type: Mapped[str] = mapped_column(String(32), nullable=False)
    interaction_date: Mapped[date] = mapped_column(Date, nullable=False)
    counterparties: Mapped[str] = mapped_column(String(240), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    cited_chunk_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    recorded_by: Mapped[str] = mapped_column(String(120), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class EngagementCommitment(Base):
    __tablename__ = "engagement_commitments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    engagement_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("engagements.id"), nullable=False, index=True
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    company_owner: Mapped[str] = mapped_column(String(120), nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="OPEN")
    linked_kpi_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    evidence_chunk_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


# ---------------------------------------------------------------------------
# 6. ProxyBeacon Voting & Recommendation Record (Recommendation-Only!)
# ---------------------------------------------------------------------------


class ProxyMeeting(Base):
    __tablename__ = "proxy_meetings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    issuer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("issuers.id"), nullable=False, index=True
    )
    meeting_type: Mapped[str] = mapped_column(String(16), nullable=False, default="AGM")
    meeting_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    vote_deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    filing_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("company_filings.id"), nullable=True
    )
    fiscal_year: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="UPCOMING")


class ProxyResolution(Base):
    __tablename__ = "proxy_resolutions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    meeting_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("proxy_meetings.id"), nullable=False, index=True
    )
    ballot_number: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(280), nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False)
    proponent: Mapped[str] = mapped_column(String(24), nullable=False, default="MANAGEMENT")
    management_rec: Mapped[str] = mapped_column(String(16), nullable=False, default="FOR")
    advisor_rec: Mapped[str | None] = mapped_column(String(16), nullable=True)
    is_contentious: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    escalated_from_engagement_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("engagements.id"), nullable=True
    )


class GovernanceFact(Base):
    __tablename__ = "governance_facts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    meeting_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("proxy_meetings.id"), nullable=False, index=True
    )
    resolution_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("proxy_resolutions.id"), nullable=True, index=True
    )
    fact_code: Mapped[str] = mapped_column(String(64), nullable=False)
    fact_label: Mapped[str] = mapped_column(String(180), nullable=False)
    value_numeric: Mapped[float | None] = mapped_column(Float, nullable=True)
    value_text: Mapped[str | None] = mapped_column(String(240), nullable=True)
    value_bool: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    source_chunk_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("research_chunks.id"), nullable=True
    )
    verbatim_quote: Mapped[str] = mapped_column(Text, nullable=False)


class VoteRecommendation(Base):
    """Recommendation-only record. StewardOS never dispatches votes to external execution APIs."""

    __tablename__ = "vote_recommendations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    resolution_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("proxy_resolutions.id"), nullable=False, index=True
    )
    policy_version: Mapped[str] = mapped_column(String(48), nullable=False)
    policy_direction: Mapped[str] = mapped_column(String(16), nullable=False)
    final_direction: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="POLICY_EVALUATED")
    triggered_rule_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    cited_chunk_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    override_requested_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    compliance_signed_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    as_of_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


# ---------------------------------------------------------------------------
# 7. Governance & Immutable Audit Spine
# ---------------------------------------------------------------------------


class StagedAction(Base):
    __tablename__ = "staged_actions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    action_type: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    issuer_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("issuers.id"), nullable=True, index=True
    )
    audience_scope: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PUBLIC_STEWARDSHIP"
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PROPOSED", index=True)
    proposed_by: Mapped[str] = mapped_column(String(120), nullable=False)
    payload_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    cited_chunk_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    verification_notes_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    reviewed_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    review_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class StewardshipAuditLog(Base):
    """Append-only immutable audit ledger."""

    __tablename__ = "stewardship_audit_log"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    action_name: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(48), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    actor_id: Mapped[str] = mapped_column(String(120), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    audience_scope: Mapped[str] = mapped_column(
        String(32), nullable=False, default="PUBLIC_STEWARDSHIP", index=True
    )
    policy_version: Mapped[str] = mapped_column(String(48), nullable=False)
    before_state_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    after_state_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    cited_chunk_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="GENESIS")
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )


# ---------------------------------------------------------------------------
# 8. Extended Company Ledger (Financial Segments, News/Events, Saved Thematic Universes)
# ---------------------------------------------------------------------------


class CompanySegment(Base):
    __tablename__ = "company_segments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    issuer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("issuers.id"), nullable=False, index=True
    )
    segment_name: Mapped[str] = mapped_column(String(160), nullable=False)
    revenue_usd_m: Mapped[float] = mapped_column(Float, nullable=False)
    revenue_share_pct: Mapped[float] = mapped_column(Float, nullable=False)
    operating_margin_pct: Mapped[float] = mapped_column(Float, nullable=False)
    fiscal_year: Mapped[int] = mapped_column(Integer, nullable=False, default=2025)


class CompanyNewsEvent(Base):
    __tablename__ = "company_news_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    issuer_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("issuers.id"), nullable=False, index=True
    )
    event_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(48), nullable=False)  # ESG | FINANCIAL | GOVERNANCE | REGULATORY
    sentiment: Mapped[str] = mapped_column(String(16), nullable=False)  # POSITIVE | NEUTRAL | NEGATIVE
    headline: Mapped[str] = mapped_column(String(280), nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)


class ThematicUniverse(Base):
    """Saved thematic engagement universe defined by indicator/threshold/emissions rules."""

    __tablename__ = "thematic_universes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    rules_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    issuer_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    created_by: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
