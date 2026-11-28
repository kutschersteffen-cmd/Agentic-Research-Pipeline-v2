"""SQLAlchemy ORM models for the Postgres tables outside the company foundation (that one is
arp/db/models.py, on the same `Base`): portfolios, securities, holdings and security resolutions
(arp/storage/postgres_portfolio_store.py), chunk embeddings (pgvector),
published facts/releases/events (arp/publish/facts.py) and the BI-published rows.

`legacy_companies` is the portfolio store's company table, keyed by universe id; it is not the
registry (`companies`). Tables that predate the registry keep their legacy keys (issuer_key/
issuer_scheme, universe id) and carry the registry company in `company_id` (`company_uuid` where
`company_id` already holds the universe id), set by the live writers and backfilled by schema step
`phase1_rekey` (arp/storage/postgres_schema.py).

Tables earlier versions wrote and no model defines any more (`company_records`,
`legacy_company_facts`, `document_registry`, `index_checkpoints`, `engagement_issues`,
`engagement_commitments`) are never dropped by this code:
`arp db import` reads `document_registry`. docs/INSTALLATION.md gives the manual DROP once
`arp db verify` is clean.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from arp.db.base import Base


def _company_ref(table: str, column: str = "company_id") -> Mapped[uuid.UUID | None]:
    """The registry company (`companies.id`) a legacy-keyed row belongs to. NULL until step
    `phase1_rekey` (or `arp db import`) matches it; the FK is named so that step can add it to an
    existing table."""
    return mapped_column(Uuid, ForeignKey("companies.id", name=f"fk_{table}_{column}"), nullable=True)


class PortfolioModel(Base):
    __tablename__ = "portfolios"

    portfolio_id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    tags: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)


class CompanyModel(Base):
    __tablename__ = "legacy_companies"

    company_id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    ticker: Mapped[str | None] = mapped_column(String, nullable=True)
    website: Mapped[str | None] = mapped_column(String, nullable=True)
    cik: Mapped[str | None] = mapped_column(String, nullable=True)
    country: Mapped[str | None] = mapped_column(String, nullable=True)
    sector: Mapped[str | None] = mapped_column(String, nullable=True)
    isic_code: Mapped[str | None] = mapped_column(String, nullable=True)
    nace_code: Mapped[str | None] = mapped_column(String, nullable=True)
    nace_rev: Mapped[str | None] = mapped_column(String, nullable=True)
    gics_code: Mapped[str | None] = mapped_column(String, nullable=True)


class LinkRuleModel(Base):
    """Value-chain link rules (arp/research/value_chain/links.py), one per subject; parts hold ICIO codes or
    region + sector names, never node ids."""

    __tablename__ = "value_chain_link_rules"

    subject: Mapped[str] = mapped_column(String, primary_key=True)
    kind: Mapped[str] = mapped_column(String)
    parts: Mapped[list] = mapped_column(JSONB)
    set_by: Mapped[str] = mapped_column(String)
    set_at: Mapped[str] = mapped_column(String)


class SecurityModel(Base):
    __tablename__ = "securities"

    security_id: Mapped[str] = mapped_column(String, primary_key=True)
    isin: Mapped[str | None] = mapped_column(String, nullable=True)
    name: Mapped[str] = mapped_column(String)
    asset_class: Mapped[str] = mapped_column(String)
    currency: Mapped[str] = mapped_column(String)
    company_id: Mapped[str | None] = mapped_column(ForeignKey("legacy_companies.company_id"), nullable=True)
    # `company_id` above is the universe id (legacy_companies); this is the registry company.
    company_uuid: Mapped[uuid.UUID | None] = _company_ref("securities", "company_uuid")


class SecurityResolutionModel(Base):
    """No FK to `securities`/`companies` deliberately: entity resolution
    (arp/portfolio/entity_resolution.py) can run against a custodian
    feed's SecurityRef before or independently of that security ever
    being persisted via save_security, matching the file-based
    PortfolioStore's equivalent lack of referential-integrity enforcement
    -- an FK here would reject a legitimate resolution result."""

    __tablename__ = "security_resolutions"

    security_id: Mapped[str] = mapped_column(String, primary_key=True)
    company_id: Mapped[str | None] = mapped_column(String, nullable=True)
    confidence: Mapped[float] = mapped_column(Float)
    method: Mapped[str] = mapped_column(String)
    needs_review: Mapped[bool] = mapped_column(default=False)
    resolved_at: Mapped[str] = mapped_column(String)
    company_uuid: Mapped[uuid.UUID | None] = _company_ref("security_resolutions", "company_uuid")


class HoldingModel(Base):
    """One position: one security, held by one index or portfolio
    (`kind`; `portfolio_id` holds the holder id), as of one date.
    Immutable once written, matching arp/schemas/portfolio.py::Holding's
    own contract -- a correction is a new snapshot (new as_of_date or a
    superseding row), never an UPDATE of an existing one."""

    __tablename__ = "holdings"
    __table_args__ = (
        UniqueConstraint("kind", "portfolio_id", "security_id", "as_of_date", name="uq_holdings_kind_holder_security_date"),
        Index("ix_holdings_as_of_date_portfolio", "as_of_date", "portfolio_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String, default="portfolio", server_default="portfolio")
    # Holds Holding.holder_id (an index or a portfolio), so no FK to portfolios.
    portfolio_id: Mapped[str] = mapped_column(String)
    security_id: Mapped[str] = mapped_column(ForeignKey("securities.security_id"))
    as_of_date: Mapped[str] = mapped_column(String)
    isin: Mapped[str | None] = mapped_column(String, nullable=True)
    issuer_key: Mapped[str | None] = mapped_column(String, nullable=True)
    issuer_scheme: Mapped[str | None] = mapped_column(String, nullable=True)
    source: Mapped[str | None] = mapped_column(String, nullable=True)
    source_ref: Mapped[str | None] = mapped_column(String, nullable=True)
    currency: Mapped[str | None] = mapped_column(String, nullable=True)
    quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    price: Mapped[float | None] = mapped_column(Float, nullable=True)
    market_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    fx_rate_to_eur: Mapped[float | None] = mapped_column(Float, nullable=True)
    market_value_eur: Mapped[float | None] = mapped_column(Float, nullable=True)
    shares: Mapped[float | None] = mapped_column(Float, nullable=True)
    free_float: Mapped[float | None] = mapped_column(Float, nullable=True)
    weight_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    company_id: Mapped[uuid.UUID | None] = _company_ref("holdings")


class ChunkEmbeddingModel(Base):
    """The chunk-embeddings cache (pgvector; arp/storage/postgres_embeddings.py, used by
    DocumentContentStore): keyed by chunk_id + embed_model, computed once and reused by every later
    run/field/activity that selects from this chunk. The vector is untyped, so each embed model's rows
    keep their own dimension (384 for MiniLM, 1024 for e5-large and bge-m3).
    """

    __tablename__ = "chunk_embeddings"

    chunk_id: Mapped[str] = mapped_column(String, primary_key=True)
    embed_model: Mapped[str] = mapped_column(String, primary_key=True)
    embedding = mapped_column(Vector())


class ReleaseModel(Base):
    """One publication of a source document for an issuer in a run (E17).
    `published_by` / `withdrawn_by` are internal user ids and never served."""

    __tablename__ = "releases"
    __table_args__ = (Index("ix_releases_doc", "doc_id"), Index("ix_releases_run", "run_id"))

    release_id: Mapped[str] = mapped_column(String, primary_key=True)
    doc_id: Mapped[str] = mapped_column(String)
    content_key: Mapped[str] = mapped_column(String)
    storage_uri: Mapped[str] = mapped_column(String)
    issuer_key: Mapped[str] = mapped_column(String)
    issuer_scheme: Mapped[str] = mapped_column(String)
    run_id: Mapped[str] = mapped_column(String)
    published_at: Mapped[str] = mapped_column(String)
    published_by: Mapped[str] = mapped_column(String)
    published_by_role: Mapped[str] = mapped_column(String)
    withdrawn_at: Mapped[str | None] = mapped_column(String, nullable=True)
    withdrawal_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    withdrawn_by: Mapped[str | None] = mapped_column(String, nullable=True)
    company_id: Mapped[uuid.UUID | None] = _company_ref("releases")


class PublishedFactModel(Base):
    """Insert-only versioned published fact (E72): a change closes the
    current row (`valid_to`, `superseded_by`) and inserts the next version."""

    __tablename__ = "published_facts"
    __table_args__ = (
        UniqueConstraint(
            "issuer_key", "field_id", "period_end", "basis", "version", name="uq_published_facts_key_version"
        ),
        Index("ix_published_facts_current", "issuer_key", "field_id", "period_end", "basis", "valid_to"),
        Index("ix_published_facts_valid_from", "valid_from"),
        # Not unique: publishing joins one company's chains across issuer keys through it
        # (PublishStore.current), but chains published under two keys before that share version numbers.
        Index("ix_published_facts_company_key", "company_id", "field_id", "period_end", "basis"),
    )

    fact_id: Mapped[str] = mapped_column(String, primary_key=True)
    issuer_key: Mapped[str] = mapped_column(String)
    issuer_scheme: Mapped[str] = mapped_column(String)
    field_id: Mapped[str] = mapped_column(String)
    period_end: Mapped[str] = mapped_column(String)
    basis: Mapped[str] = mapped_column(String, default="")
    value: Mapped[object] = mapped_column(JSONB)
    unit: Mapped[str | None] = mapped_column(String, nullable=True)
    canonical_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    canonical_unit: Mapped[str | None] = mapped_column(String, nullable=True)
    state: Mapped[str] = mapped_column(String)
    citation: Mapped[dict] = mapped_column(JSONB)
    source_run_id: Mapped[str] = mapped_column(String)
    observed_at: Mapped[str] = mapped_column(String)
    item_key: Mapped[str] = mapped_column(String)
    restated: Mapped[bool] = mapped_column(default=False)
    restated_by_doc_id: Mapped[str | None] = mapped_column(String, nullable=True)
    version: Mapped[int] = mapped_column()
    valid_from: Mapped[str] = mapped_column(String)
    valid_to: Mapped[str | None] = mapped_column(String, nullable=True)
    superseded_by: Mapped[str | None] = mapped_column(ForeignKey("published_facts.fact_id"), nullable=True)
    reconfirmed_at: Mapped[str | None] = mapped_column(String, nullable=True)
    release_id: Mapped[str] = mapped_column(ForeignKey("releases.release_id"))
    restored_from: Mapped[str | None] = mapped_column(String, nullable=True)
    company_id: Mapped[uuid.UUID | None] = _company_ref("published_facts")


class FactEventModel(Base):
    """Outbox of fact changes, ordered by the autoincrement `event_id`."""

    __tablename__ = "fact_events"
    __table_args__ = (Index("ix_fact_events_at", "at"),)

    event_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String)
    fact_id: Mapped[str] = mapped_column(String)
    issuer_key: Mapped[str] = mapped_column(String)
    field_id: Mapped[str] = mapped_column(String)
    period_end: Mapped[str] = mapped_column(String)
    basis: Mapped[str] = mapped_column(String)
    release_id: Mapped[str] = mapped_column(String)
    at: Mapped[str] = mapped_column(String)
    company_id: Mapped[uuid.UUID | None] = _company_ref("fact_events")


# Stewardship engagements and the vote ledger. Every table has `source` + `external_id` (unique
# together). `target_date` stays Text: the API and old files hold free-form ISO strings;
# every real timestamp is timestamptz.
STEWARDSHIP_TABLES = (
    "stw_companies",
    "stw_engagements",
    "stw_objectives",
    "stw_activities",
    "stw_commitments",
    "stw_contacts",
    "stw_transitions",
    "stw_events",
    "vote_meetings",
    "vote_items",
    "vote_decisions",
)


def _src() -> Mapped[str]:
    return mapped_column(Text, nullable=False, default="app")


def _ext() -> Mapped[str | None]:
    return mapped_column(Text, nullable=True)


def _ts() -> Mapped[datetime | None]:
    return mapped_column(DateTime(timezone=True), nullable=True)


def _text() -> Mapped[str | None]:
    return mapped_column(Text, nullable=True)


def _fk(table: str, column: str, nullable: bool = False) -> Mapped[str]:
    return mapped_column(Text, ForeignKey(f"{table}.{column}"), nullable=nullable)


# PostgreSQL E'...' treats \v as literal 'v'; use \x0b for vertical tab (plus NBSP \u00a0).
_WS_CHARS = r"E' \t\n\r\f\x0b\u00a0'"


def _btrim(col: str) -> str:
    return f"btrim({col}, {_WS_CHARS})"


def _src_unique(table: str) -> UniqueConstraint:
    return UniqueConstraint("source", "external_id", name=f"uq_{table}_source_external_id")


class StwCompanyModel(Base):
    __tablename__ = "stw_companies"
    __table_args__ = (_src_unique(__tablename__), Index("ix_stw_companies_company_uuid", "company_uuid"))

    company_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    company_uuid: Mapped[uuid.UUID | None] = _company_ref("stw_companies", "company_uuid")
    name: Mapped[str | None] = _text()
    sector: Mapped[str | None] = _text()
    created_at: Mapped[datetime | None] = _ts()
    updated_at: Mapped[datetime | None] = _ts()


class StwEngagementModel(Base):
    __tablename__ = "stw_engagements"
    __table_args__ = (
        _src_unique(__tablename__),
        Index("ix_stw_engagements_company_id", "company_id"),
        Index("ix_stw_engagements_company_uuid", "company_uuid"),
        Index("ix_stw_engagements_voice_eligible", "voice_eligible"),
    )

    engagement_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    company_id: Mapped[str] = _fk("stw_companies", "company_id")
    company_uuid: Mapped[uuid.UUID | None] = _company_ref("stw_engagements", "company_uuid")
    theme: Mapped[str | None] = _text()
    fir_theme: Mapped[str | None] = _text()
    esg_pillars: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    rationale: Mapped[str | None] = _text()
    engager_role: Mapped[str | None] = _text()
    started_at: Mapped[datetime | None] = _ts()
    status: Mapped[str | None] = _text()
    severity: Mapped[str | None] = _text()
    trigger_source: Mapped[str | None] = _text()
    source_detail: Mapped[str | None] = _text()
    milestone_stage: Mapped[str | None] = _text()
    escalation_stage: Mapped[str | None] = _text()
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    planned_meeting_date: Mapped[date | None] = mapped_column(Date, nullable=True)  # spec stewardship-cockpit
    interaction_class: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="Engagement",
        server_default="Engagement",
    )
    voice_eligible: Mapped[bool] = mapped_column(
        Boolean,
        Computed("interaction_class = 'Engagement'", persisted=True),
        nullable=False,
    )
    coverage_tier: Mapped[str | None] = _text()
    selection_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    selection_rule_ref: Mapped[str | None] = _text()
    materiality_tier: Mapped[str | None] = _text()
    collaboration_mode: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="Individual",
        server_default="Individual",
    )
    coalition_name: Mapped[str | None] = _text()
    coalition_role: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="N/A (Individual)",
        server_default="N/A (Individual)",
    )
    max_allowed_influence: Mapped[int] = mapped_column(
        SmallInteger,
        Computed(
            "CASE WHEN coalition_role = 'Passive Signatory' THEN 2 "
            "WHEN coalition_role = 'Active Participant' THEN 4 ELSE 5 END",
            persisted=True,
        ),
        nullable=False,
    )
    lead_engager: Mapped[str | None] = _text()
    pm_owner: Mapped[str | None] = _text()
    case_open_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    case_close_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    case_status: Mapped[str | None] = _text()
    current_escalation_step: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1, server_default="1")
    schema_version: Mapped[str] = mapped_column(Text, nullable=False, default="1.0", server_default="1.0")
    extension_metadata: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=sql_text("'{}'::jsonb"),
    )
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, server_default=func.now())


class StwObjectiveModel(Base):
    __tablename__ = "stw_objectives"
    __table_args__ = (
        _src_unique(__tablename__),
        Index("ix_stw_objectives_engagement_id", "engagement_id"),
        Index("ix_stw_objectives_programme_id", "programme_id"),
        Index("ix_stw_objectives_library_code", "library_code"),
    )

    objective_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    engagement_id: Mapped[str] = _fk("stw_engagements", "engagement_id")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    objective_type: Mapped[str | None] = _text()
    status: Mapped[str | None] = _text()
    result: Mapped[str | None] = _text()
    receptiveness: Mapped[str | None] = _text()
    escalated: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    follows_objective_id: Mapped[str | None] = _fk("stw_objectives", "objective_id", nullable=True)
    started_at: Mapped[datetime | None] = _ts()
    target_date: Mapped[str | None] = _text()
    closed_at: Mapped[datetime | None] = _ts()
    outcome: Mapped[str | None] = _text()
    influence_level: Mapped[str | None] = _text()
    influence_evidence: Mapped[str | None] = _text()
    evidence_url: Mapped[str | None] = _text()
    proof_statement: Mapped[str | None] = _text()
    programme_id: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("stw_programmes.programme_id", name="fk_stw_objectives_programme_id"),
        nullable=True,
    )
    library_code: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("stw_objective_library.library_code", name="fk_stw_objectives_library_code"),
        nullable=True,
    )
    esg_pillar: Mapped[str | None] = _text()
    esg_theme: Mapped[str | None] = _text()
    ambition_level: Mapped[str | None] = _text()
    house_expectation: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    current_milestone: Mapped[str | None] = _text()
    current_performance: Mapped[str | None] = _text()
    milestone_progress_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default="0.00",
    )
    objective_status: Mapped[str | None] = _text()
    extension_metadata: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=sql_text("'{}'::jsonb"),
    )
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, server_default=func.now())


class StwActivityModel(Base):
    __tablename__ = "stw_activities"
    __table_args__ = (
        _src_unique(__tablename__),
        CheckConstraint(
            "e6_interaction_type <> 'advocacy_pressure' OR workflow_status = 'draft' "
            f"OR (approved_by IS NOT NULL AND length({_btrim('approved_by')}) > 0)",
            name="ck_stw_activities_e6_advocacy_gate",
        ),
        CheckConstraint(
            "e6_interaction_type <> 'advocacy_pressure' OR approved_by IS NULL OR logged_by IS NULL "
            f"OR lower({_btrim('approved_by')}) <> lower({_btrim('logged_by')})",
            name="ck_stw_activities_e6_four_eyes",
        ),
        CheckConstraint(
            f"(approved_by IS NULL OR lower({_btrim('approved_by')}) <> 'model') "
            f"AND (logged_by IS NULL OR lower({_btrim('logged_by')}) <> 'model')",
            name="ck_stw_activities_no_model_approver",
        ),
        CheckConstraint(
            f"(logged_by IS NULL OR length({_btrim('logged_by')}) > 0) "
            f"AND (approved_by IS NULL OR length({_btrim('approved_by')}) > 0)",
            name="ck_stw_activities_nonblank_actors",
        ),
        Index("ix_stw_activities_engagement_id", "engagement_id"),
        Index("ix_stw_activities_objective_id", "objective_id"),
        Index("ix_stw_activities_e6_status", "e6_interaction_type", "workflow_status"),
    )

    activity_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    engagement_id: Mapped[str] = _fk("stw_engagements", "engagement_id")
    objective_id: Mapped[str | None] = _fk("stw_objectives", "objective_id", nullable=True)
    occurred_at: Mapped[datetime | None] = _ts()
    type: Mapped[str] = mapped_column(Text, default="other", server_default="other")  # today's CorrespondenceEntry.type
    activity_type: Mapped[str | None] = _text()
    interaction_type: Mapped[str | None] = _text()
    is_initiation: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    summary: Mapped[str | None] = _text()
    doc_ref: Mapped[str | None] = _text()
    logged_by: Mapped[str | None] = _text()
    activity_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    channel: Mapped[str | None] = _text()
    company_counterparty_level: Mapped[str | None] = _text()
    participants: Mapped[str | None] = _text()
    company_receptiveness: Mapped[str | None] = _text()
    e6_interaction_type: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="informational",
        server_default="informational",
    )
    workflow_status: Mapped[str] = mapped_column(Text, nullable=False, default="draft", server_default="draft")
    approved_by: Mapped[str | None] = _text()
    approved_at: Mapped[datetime | None] = _ts()
    document_id: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("documents.doc_id", name="fk_stw_activities_document_id"),
        nullable=True,
    )
    citation_ids: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list, server_default="{}")
    provenance: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=sql_text("'{}'::jsonb"),
    )
    extension_metadata: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=sql_text("'{}'::jsonb"),
    )
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, server_default=func.now())


class StwCommitmentModel(Base):
    __tablename__ = "stw_commitments"
    __table_args__ = (_src_unique(__tablename__), Index("ix_stw_commitments_engagement_id", "engagement_id"))

    commitment_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    engagement_id: Mapped[str] = _fk("stw_engagements", "engagement_id")
    objective_id: Mapped[str | None] = _fk("stw_objectives", "objective_id", nullable=True)
    text: Mapped[str] = mapped_column(Text)
    made_at: Mapped[datetime | None] = _ts()
    target_date: Mapped[str | None] = _text()
    recorded_by: Mapped[str | None] = _text()
    status: Mapped[str] = mapped_column(Text, default="open", server_default="open")
    validated_by: Mapped[str | None] = _text()
    validated_at: Mapped[datetime | None] = _ts()
    evidence: Mapped[str | None] = _text()
    proof_statement: Mapped[str | None] = _text()
    source_activity_id: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("stw_activities.activity_id", ondelete="SET NULL", name="fk_stw_commitments_source_activity_id"),
        nullable=True,
    )
    watchdog_verdict: Mapped[str | None] = _text()
    verified_doc_id: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("documents.doc_id", name="fk_stw_commitments_verified_doc_id"),
        nullable=True,
    )
    verified_xbrl_tag: Mapped[str | None] = _text()
    verified_by: Mapped[str | None] = _text()
    verified_at: Mapped[datetime | None] = _ts()
    extension_metadata: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=sql_text("'{}'::jsonb"),
    )


class StwContactModel(Base):
    __tablename__ = "stw_contacts"
    __table_args__ = (_src_unique(__tablename__), Index("ix_stw_contacts_company_id", "company_id"))

    contact_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    company_id: Mapped[str] = _fk("stw_companies", "company_id")
    name: Mapped[str] = mapped_column(Text)
    role: Mapped[str | None] = _text()
    email: Mapped[str | None] = _text()
    phone: Mapped[str | None] = _text()
    last_contacted_at: Mapped[datetime | None] = _ts()


class StwTransitionModel(Base):
    __tablename__ = "stw_transitions"
    __table_args__ = (_src_unique(__tablename__), Index("ix_stw_transitions_engagement_id", "engagement_id"))

    transition_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    engagement_id: Mapped[str] = _fk("stw_engagements", "engagement_id")
    kind: Mapped[str] = mapped_column(Text)  # milestone | escalation
    stage: Mapped[str | None] = _text()
    changed_at: Mapped[datetime | None] = _ts()
    decided_by: Mapped[str | None] = _text()
    reason: Mapped[str | None] = _text()


class StwEventModel(Base):
    __tablename__ = "stw_events"
    __table_args__ = (_src_unique(__tablename__), Index("ix_stw_events_company_id", "company_id"))

    event_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    company_id: Mapped[str | None] = _text()  # no FK: the log outlives the company row
    event_type: Mapped[str] = mapped_column(Text)
    detail: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    at: Mapped[datetime | None] = _ts()


# Watch list (spec stewardship-commitment-loop). Kept out of STEWARDSHIP_TABLES, whose size a test pins.
WATCH_TABLES = ("stw_watch_topics", "stw_evidence_suggestions")


class StwWatchTopicModel(Base):
    __tablename__ = "stw_watch_topics"
    __table_args__ = (_src_unique(__tablename__), Index("ix_stw_watch_topics_engagement_id", "engagement_id"))

    topic_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    engagement_id: Mapped[str] = _fk("stw_engagements", "engagement_id")
    question: Mapped[str] = mapped_column(Text)
    proof_statement: Mapped[str | None] = _text()
    target_date: Mapped[str | None] = _text()
    status: Mapped[str] = mapped_column(Text, default="open", server_default="open")
    created_by: Mapped[str | None] = _text()
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now())
    closed_by: Mapped[str | None] = _text()
    closed_at: Mapped[datetime | None] = _ts()


class StwEvidenceSuggestionModel(Base):
    __tablename__ = "stw_evidence_suggestions"
    __table_args__ = (
        _src_unique(__tablename__),
        Index("ix_stw_evidence_suggestions_company_id", "company_id"),
        Index(
            "uq_stw_evidence_suggestions_item_doc",
            "item_kind",
            "item_id",
            "doc_id",
            unique=True,
            postgresql_where=sql_text("kind = 'evidence'"),
        ),
        Index(
            "uq_stw_evidence_suggestions_activity_quote",
            "activity_id",
            "quote",
            unique=True,
            postgresql_where=sql_text("kind = 'new_commitment'"),
        ),
    )

    suggestion_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    kind: Mapped[str] = mapped_column(Text)  # evidence | new_commitment
    company_id: Mapped[str] = _fk("stw_companies", "company_id")
    engagement_id: Mapped[str] = _fk("stw_engagements", "engagement_id")
    item_kind: Mapped[str | None] = _text()
    item_id: Mapped[str | None] = _text()
    activity_id: Mapped[str | None] = _fk("stw_activities", "activity_id", nullable=True)
    verdict: Mapped[str | None] = _text()
    text: Mapped[str | None] = _text()
    proof_statement: Mapped[str | None] = _text()
    target_date: Mapped[str | None] = _text()
    doc_id: Mapped[str | None] = _text()
    doc_type: Mapped[str | None] = _text()
    doc_title: Mapped[str | None] = _text()
    quote: Mapped[str] = mapped_column(Text)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str | None] = _text()
    status: Mapped[str] = mapped_column(Text, default="pending", server_default="pending")
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now())
    decided_by: Mapped[str | None] = _text()
    decided_at: Mapped[datetime | None] = _ts()
    reject_reason: Mapped[str | None] = _text()
    created_commitment_id: Mapped[str | None] = _text()


class VoteMeetingModel(Base):
    __tablename__ = "vote_meetings"
    __table_args__ = (
        _src_unique(__tablename__),
        Index("ix_vote_meetings_company_id", "company_id"),
        Index("ix_vote_meetings_company_uuid", "company_uuid"),
    )

    meeting_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    company_id: Mapped[str | None] = _fk("stw_companies", "company_id", nullable=True)
    company_uuid: Mapped[uuid.UUID | None] = _company_ref("vote_meetings", "company_uuid")
    issuer_name: Mapped[str | None] = _text()
    isin: Mapped[str | None] = _text()
    cusip: Mapped[str | None] = _text()
    meeting_date: Mapped[datetime | None] = _ts()
    meeting_type: Mapped[str | None] = _text()
    source_type: Mapped[str | None] = _text()
    source_accession: Mapped[str | None] = _text()
    extension_metadata: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=sql_text("'{}'::jsonb"),
    )


class VoteItemModel(Base):
    __tablename__ = "vote_items"
    __table_args__ = (
        _src_unique(__tablename__),
        Index("ix_vote_items_meeting_id", "meeting_id"),
        Index("ix_vote_items_company_uuid", "company_uuid"),
    )

    item_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    meeting_id: Mapped[str] = _fk("vote_meetings", "meeting_id")
    company_uuid: Mapped[uuid.UUID | None] = _company_ref("vote_items", "company_uuid")
    item_number: Mapped[str | None] = _text()
    description: Mapped[str | None] = _text()
    categories: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    proponent: Mapped[str | None] = _text()
    management_recommendation: Mapped[str | None] = _text()
    extension_metadata: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=sql_text("'{}'::jsonb"),
    )


class VoteDecisionModel(Base):
    __tablename__ = "vote_decisions"
    __table_args__ = (
        _src_unique(__tablename__),
        Index("ix_vote_decisions_item_id", "item_id"),
        Index("ix_vote_decisions_source_accession", "source_accession"),
    )

    decision_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = _src()
    external_id: Mapped[str | None] = _ext()
    item_id: Mapped[str] = _fk("vote_items", "item_id")
    company_uuid: Mapped[uuid.UUID | None] = _company_ref("vote_decisions", "company_uuid")
    vote: Mapped[str] = mapped_column(Text)
    vote_label: Mapped[str | None] = _text()
    against_management: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    shares_voted: Mapped[float | None] = mapped_column(Float, nullable=True)
    rationale: Mapped[str | None] = _text()
    decided_by: Mapped[str | None] = _text()
    decided_at: Mapped[datetime | None] = _ts()
    run_id: Mapped[str | None] = _text()
    portfolio_id: Mapped[str | None] = _text()
    vote_series: Mapped[str | None] = _text()
    policy_recommendation: Mapped[str | None] = _text()
    for_against_management: Mapped[str | None] = _text()
    shares_on_loan: Mapped[float | None] = mapped_column(Float, nullable=True)
    engagement_conflict_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    override_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    source_accession: Mapped[str | None] = _text()
    extension_metadata: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=sql_text("'{}'::jsonb"),
    )


class SignalItemModel(Base):
    """The Theme Radar signal store (arp/emerging_themes/signal_store.py): every item an Emerging Themes
    scan fetched, once per content hash."""

    __tablename__ = "signal_items"

    content_hash: Mapped[str] = mapped_column(String, primary_key=True)
    source: Mapped[str] = mapped_column(String, nullable=False)
    source_type: Mapped[str] = mapped_column(String, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    raw_entity_names: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at_is_estimated: Mapped[bool] = mapped_column(Boolean, nullable=False)
    item_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SignalScanModel(Base):
    """One recorded Emerging Themes scan (light or full), including Radar health metrics."""

    __tablename__ = "signal_scans"

    scan_id: Mapped[str] = mapped_column(String, primary_key=True)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    run_id: Mapped[str | None] = mapped_column(String, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    items_fetched: Mapped[dict[str, int]] = mapped_column(JSONB, nullable=False, default=dict)
    items_new: Mapped[dict[str, int]] = mapped_column(JSONB, nullable=False, default=dict)
    fetch_failures: Mapped[dict[str, int] | None] = mapped_column(
        JSONB, nullable=True, default=dict, server_default=sql_text("'{}'::jsonb")
    )
    lag_hours: Mapped[dict[str, float | None] | None] = mapped_column(
        JSONB, nullable=True, default=dict, server_default=sql_text("'{}'::jsonb")
    )
    unclustered_share: Mapped[float | None] = mapped_column(Float, nullable=True)


# Register all 18 StewardIQ M1A tables on Base.metadata without altering len(STEWARDSHIP_TABLES) == 11.
import arp.db.stewardship_models as _stewardship_models  # noqa: E402

STEWARDIQ_TABLES = _stewardship_models.STEWARDIQ_TABLES
