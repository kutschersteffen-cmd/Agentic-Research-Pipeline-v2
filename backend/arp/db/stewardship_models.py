"""StewardIQ M1A SQLAlchemy ORM models (18 new tables in ``STEWARDIQ_TABLES``).

Kept separate from ``STEWARDSHIP_TABLES`` in ``postgres_models.py`` (whose exact
length of 11 is pinned by ``test_stewardship_tables.py``) while sharing the same
``Base`` declarative registry so ``create_all``, ``schema_report``,
``arp.db.companies.merge``, and ``reset_postgres_tables`` discover all 18 tables.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

# Declared before importing ``Base`` so circular imports from ``postgres_models.py``
# never encounter a partially initialized module.
STEWARDIQ_TABLES: tuple[str, ...] = (
    "stw_programmes",
    "stw_case_programmes",
    "stw_objective_library",
    "stw_programme_expectations",
    "stw_programme_assessments",
    "stw_sector_material_risks",
    "stw_evidence_assessments",
    "stw_validation_events",
    "stw_escalation_changes",
    "stw_objective_vote_links",
    "stw_selection_reviews",
    "stw_programme_lifecycle_events",
    "stw_tier_assignments",
    "stw_policy_versions",
    "stw_notes",
    "stw_triggers",
    "stw_client_exceptions",
    "stw_report_runs",
)

from arp.db.base import Base  # noqa: E402

_EMPTY_JSONB = sql_text("'{}'::jsonb")
_EMPTY_JSONB_LIST = sql_text("'[]'::jsonb")
# PostgreSQL E'...' treats \v as literal 'v'; use \x0b for vertical tab (plus NBSP \u00a0).
_WS_CHARS = r"E' \t\n\r\f\x0b\u00a0'"


def _btrim(col: str) -> str:
    return f"btrim({col}, {_WS_CHARS})"


def _jsonb_dict() -> Mapped[dict]:
    return mapped_column(JSONB, nullable=False, default=dict, server_default=_EMPTY_JSONB)


def _jsonb_list() -> Mapped[list]:
    return mapped_column(JSONB, nullable=False, default=list, server_default=_EMPTY_JSONB_LIST)


def _text_array() -> Mapped[list[str]]:
    return mapped_column(ARRAY(Text), nullable=False, default=list, server_default="{}")


def _now_ts() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


def _opt_ts() -> Mapped[datetime | None]:
    return mapped_column(DateTime(timezone=True), nullable=True)


def _company_fk(table: str, *, nullable: bool = True) -> Mapped[uuid.UUID | None]:
    return mapped_column(
        Uuid,
        ForeignKey("companies.id", name=f"fk_{table}_company_uuid"),
        nullable=nullable,
    )


def _src_unique(table: str) -> UniqueConstraint:
    return UniqueConstraint("source", "external_id", name=f"uq_{table}_source_external_id")


class StwProgrammeModel(Base):
    """Row-extensible stewardship programmes (6 built-ins seeded idempotently)."""

    __tablename__ = "stw_programmes"
    __table_args__ = (
        CheckConstraint(
            f"created_by IS NULL OR length({_btrim('created_by')}) > 0",
            name="ck_stw_programmes_nonblank_actor",
        ),
    )

    programme_id: Mapped[str] = mapped_column(Text, primary_key=True)
    label: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    fir_theme: Mapped[str | None] = mapped_column(Text, nullable=True)
    built_in: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    created_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _now_ts()
    extension_metadata: Mapped[dict] = _jsonb_dict()


class StwCaseProgrammeModel(Base):
    """Many-to-many assignment between stewardship engagements and programmes."""

    __tablename__ = "stw_case_programmes"
    __table_args__ = (
        CheckConstraint(
            f"assigned_by IS NULL OR length({_btrim('assigned_by')}) > 0",
            name="ck_stw_case_programmes_nonblank_actor",
        ),
        Index("ix_stw_case_programmes_programme_id", "programme_id"),
    )

    engagement_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("stw_engagements.engagement_id", ondelete="CASCADE", name="fk_stw_case_programmes_engagement_id"),
        primary_key=True,
    )
    programme_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("stw_programmes.programme_id", name="fk_stw_case_programmes_programme_id"),
        primary_key=True,
    )
    assigned_at: Mapped[datetime] = _now_ts()
    assigned_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    extension_metadata: Mapped[dict] = _jsonb_dict()


class StwObjectiveLibraryModel(Base):
    """Versioned house objective taxonomy referenced by objectives and expectations."""

    __tablename__ = "stw_objective_library"
    __table_args__ = (
        CheckConstraint(
            "esg_pillar IN ('Environmental', 'Social', 'Governance', 'Cross-Cutting / Strategy')",
            name="ck_stw_obj_lib_esg_pillar",
        ),
        CheckConstraint(
            "default_ambition IN ('Transparency', 'Operational', 'Strategic')",
            name="ck_stw_obj_lib_ambition",
        ),
    )

    library_code: Mapped[str] = mapped_column(Text, primary_key=True)
    esg_pillar: Mapped[str] = mapped_column(Text, nullable=False)
    esg_theme: Mapped[str] = mapped_column(Text, nullable=False)
    default_ambition: Mapped[str] = mapped_column(Text, nullable=False)
    default_expectation: Mapped[str] = mapped_column(Text, nullable=False)
    linked_field_ids: Mapped[list[str]] = _text_array()
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    extension_metadata: Mapped[dict] = _jsonb_dict()


class StwProgrammeExpectationModel(Base):
    """Preset programme expectations linked to canonical fields and extraction schemas."""

    __tablename__ = "stw_programme_expectations"
    __table_args__ = (
        CheckConstraint(
            "ambition_level IN ('Transparency', 'Operational', 'Strategic')",
            name="ck_stw_prog_exp_ambition",
        ),
        Index("ix_stw_programme_expectations_programme_id", "programme_id"),
        Index("ix_stw_programme_expectations_field_id", "linked_field_id"),
    )

    expectation_id: Mapped[str] = mapped_column(Text, primary_key=True)
    programme_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("stw_programmes.programme_id", name="fk_stw_programme_expectations_programme_id"),
        nullable=False,
    )
    library_code: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("stw_objective_library.library_code", name="fk_stw_programme_expectations_library_code"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    expectation_rule: Mapped[str] = mapped_column(Text, nullable=False)
    ambition_level: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="Operational",
        server_default="Operational",
    )
    # Logical reference to data_schemas(schema_id, version) which has a composite PK.
    extraction_schema_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    extraction_schema_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    linked_field_id: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("fields.field_id", name="fk_stw_programme_expectations_linked_field_id"),
        nullable=True,
    )
    display_order: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1, server_default="1")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    extension_metadata: Mapped[dict] = _jsonb_dict()


class StwProgrammeAssessmentModel(Base):
    """Append-only multi-source expectation assessments keyed by company and expectation."""

    __tablename__ = "stw_programme_assessments"
    __table_args__ = (
        CheckConstraint(
            "status IN ('Met', 'Partial', 'Gap', 'Broken', 'No Data')",
            name="ck_stw_prog_assess_status",
        ),
        CheckConstraint(
            "source_kind IN ('EXTRACTION', 'XBRL', 'PROVIDER', 'MANUAL')",
            name="ck_stw_prog_assess_source_kind",
        ),
        CheckConstraint(
            f"lower({_btrim('assessed_by')}) <> 'model'",
            name="ck_stw_prog_assess_no_model",
        ),
        CheckConstraint(
            f"length({_btrim('assessed_by')}) > 0",
            name="ck_stw_prog_assess_nonblank_actor",
        ),
        Index("ix_stw_programme_assessments_company_exp", "company_uuid", "expectation_id", "assessed_at"),
        Index("ix_stw_programme_assessments_expectation_id", "expectation_id"),
    )

    assessment_id: Mapped[str] = mapped_column(Text, primary_key=True)
    company_uuid: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("companies.id", name="fk_stw_programme_assessments_company_uuid"),
        nullable=False,
    )
    expectation_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("stw_programme_expectations.expectation_id", name="fk_stw_programme_assessments_expectation_id"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(Text, nullable=False)
    source_kind: Mapped[str] = mapped_column(Text, nullable=False, default="EXTRACTION", server_default="EXTRACTION")
    observed_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    assessment_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    extraction_run_id: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("runs.run_id", name="fk_stw_programme_assessments_run_id"),
        nullable=True,
    )
    source_document_id: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("documents.doc_id", name="fk_stw_programme_assessments_doc_id"),
        nullable=True,
    )
    citation_ids: Mapped[list[str]] = _text_array()
    assessed_at: Mapped[datetime] = _now_ts()
    assessed_by: Mapped[str] = mapped_column(Text, nullable=False)
    extension_metadata: Mapped[dict] = _jsonb_dict()


class StwSectorMaterialRiskModel(Base):
    """Sector-level material ESG risks linked conceptually to ``barrier_facts.code`` (R8 polarity)."""

    __tablename__ = "stw_sector_material_risks"
    __table_args__ = (
        CheckConstraint(
            "risk_pillar IN ('Transition', 'Physical / Nature', 'Supply Chain', 'Governance', 'AI / Cyber', 'Norms / Social')",
            name="ck_stw_sector_risk_pillar",
        ),
        CheckConstraint(
            "materiality_level IN ('Critical', 'High', 'Medium')",
            name="ck_stw_sector_risk_materiality",
        ),
        Index("ix_stw_sector_material_risks_sector", "sector_code", "risk_pillar"),
    )

    sector_risk_id: Mapped[str] = mapped_column(Text, primary_key=True)
    sector_code: Mapped[str] = mapped_column(Text, nullable=False)
    risk_pillar: Mapped[str] = mapped_column(Text, nullable=False)
    risk_title: Mapped[str] = mapped_column(Text, nullable=False)
    materiality_level: Mapped[str] = mapped_column(Text, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    linked_barrier_sector: Mapped[str | None] = mapped_column(Text, nullable=True)
    policy_version: Mapped[str] = mapped_column(Text, nullable=False, default="v1", server_default="v1")
    extension_metadata: Mapped[dict] = _jsonb_dict()


class StwEvidenceAssessmentModel(Base):
    """Append-only FIR VOICE 3-Part Evidence Triad with L3+ Four-Eyes and role-cap trigger."""

    __tablename__ = "stw_evidence_assessments"
    __table_args__ = (
        CheckConstraint("influence_level BETWEEN 1 AND 5", name="ck_stw_evidence_influence_level"),
        CheckConstraint(
            "validation_status IN ('Not Required', 'Pending Review', 'Approved', 'Revision Requested')",
            name="ck_stw_evidence_validation_status",
        ),
        CheckConstraint(
            "influence_level < 3 OR validation_status <> 'Not Required'",
            name="ck_stw_evidence_l3_validation_req",
        ),
        CheckConstraint(
            f"influence_level < 3 OR length({_btrim('external_confounders')}) > 0",
            name="ck_stw_evidence_l3_confounders",
        ),
        CheckConstraint(
            "influence_level < 3 OR validation_status <> 'Approved' "
            f"OR (validator_name IS NOT NULL AND length({_btrim('validator_name')}) > 0)",
            name="ck_stw_evidence_l3_approved_validator",
        ),
        CheckConstraint(
            f"validator_name IS NULL OR (length({_btrim('validator_name')}) > 0 "
            f"AND lower({_btrim('validator_name')}) <> lower({_btrim('assessed_by')}))",
            name="ck_stw_evidence_four_eyes",
        ),
        CheckConstraint(
            f"lower({_btrim('assessed_by')}) <> 'model' "
            f"AND (validator_name IS NULL OR lower({_btrim('validator_name')}) <> 'model')",
            name="ck_stw_evidence_no_model",
        ),
        CheckConstraint(
            f"length({_btrim('assessed_by')}) > 0 "
            f"AND (validator_name IS NULL OR length({_btrim('validator_name')}) > 0)",
            name="ck_stw_evidence_nonblank_actors",
        ),
        Index("ix_stw_evidence_assessments_objective_latest", "objective_id", "assessment_date", "created_at"),
        Index("ix_stw_evidence_assessments_engagement_id", "engagement_id"),
    )

    assessment_id: Mapped[str] = mapped_column(Text, primary_key=True)
    objective_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("stw_objectives.objective_id", ondelete="CASCADE", name="fk_stw_evidence_assessments_objective_id"),
        nullable=False,
    )
    engagement_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("stw_engagements.engagement_id", ondelete="CASCADE", name="fk_stw_evidence_assessments_engagement_id"),
        nullable=False,
    )
    assessment_date: Mapped[date] = mapped_column(Date, nullable=False)
    assessed_by: Mapped[str] = mapped_column(Text, nullable=False)
    investor_described_outputs: Mapped[str] = mapped_column(Text, nullable=False)
    company_acknowledgment: Mapped[str | None] = mapped_column(Text, nullable=True)
    verifiable_outcomes: Mapped[str] = mapped_column(Text, nullable=False)
    external_confounders: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    supporting_artifact_ref: Mapped[str] = mapped_column(Text, nullable=False)
    grounded_document_id: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("documents.doc_id", name="fk_stw_evidence_assessments_doc_id"),
        nullable=True,
    )
    influence_level: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    influence_rationale: Mapped[str] = mapped_column(Text, nullable=False)
    validation_required: Mapped[bool] = mapped_column(
        Boolean,
        Computed("influence_level >= 3", persisted=True),
        nullable=False,
    )
    validation_status: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="Pending Review",
        server_default="Pending Review",
    )
    validator_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    validation_date: Mapped[datetime | None] = _opt_ts()
    validator_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    extension_metadata: Mapped[dict] = _jsonb_dict()
    created_at: Mapped[datetime] = _now_ts()


class StwValidationEventModel(Base):
    """Immutable transition audit log for FIR VOICE L3+ validation workflow."""

    __tablename__ = "stw_validation_events"
    __table_args__ = (
        CheckConstraint(f"lower({_btrim('actor')}) <> 'model'", name="ck_stw_validation_events_no_model"),
        CheckConstraint(f"length({_btrim('actor')}) > 0", name="ck_stw_validation_events_nonblank_actor"),
        Index("ix_stw_validation_events_assessment_id", "assessment_id", "occurred_at"),
    )

    event_id: Mapped[str] = mapped_column(Text, primary_key=True)
    assessment_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("stw_evidence_assessments.assessment_id", ondelete="CASCADE", name="fk_stw_validation_events_assessment_id"),
        nullable=False,
    )
    from_status: Mapped[str] = mapped_column(Text, nullable=False)
    to_status: Mapped[str] = mapped_column(Text, nullable=False)
    actor: Mapped[str] = mapped_column(Text, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    occurred_at: Mapped[datetime] = _now_ts()


class StwEscalationChangeModel(Base):
    """Append-only 6-step escalation ladder history for stewardship engagements."""

    __tablename__ = "stw_escalation_changes"
    __table_args__ = (
        UniqueConstraint("engagement_id", "seq", name="uq_stw_escalation_changes_engagement_seq"),
        CheckConstraint("from_step BETWEEN 0 AND 6", name="ck_stw_escalation_changes_from_step"),
        CheckConstraint("to_step BETWEEN 1 AND 6", name="ck_stw_escalation_changes_to_step"),
        CheckConstraint(f"lower({_btrim('decided_by')}) <> 'model'", name="ck_stw_escalation_changes_no_model"),
        CheckConstraint(f"length({_btrim('decided_by')}) > 0", name="ck_stw_escalation_changes_nonblank_actor"),
        Index("ix_stw_escalation_changes_engagement_id", "engagement_id"),
    )

    escalation_id: Mapped[str] = mapped_column(Text, primary_key=True)
    engagement_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("stw_engagements.engagement_id", ondelete="CASCADE", name="fk_stw_escalation_changes_engagement_id"),
        nullable=False,
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    from_step: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    to_step: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    escalation_label: Mapped[str] = mapped_column(Text, nullable=False)
    trigger_event_ids: Mapped[list[str]] = _text_array()
    policy_evaluation_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by: Mapped[str] = mapped_column(Text, nullable=False)
    decided_at: Mapped[datetime] = _now_ts()
    rationale_note: Mapped[str] = mapped_column(Text, nullable=False)
    extension_metadata: Mapped[dict] = _jsonb_dict()


class StwObjectiveVoteLinkModel(Base):
    """Many-to-many bridge between engagement objectives and SEC N-PX ``vote_items``."""

    __tablename__ = "stw_objective_vote_links"
    __table_args__ = (
        CheckConstraint(
            "link_type IN ('escalation_lever', 'alignment_check', 'conditional_warning', 'historical_context')",
            name="ck_stw_obj_vote_link_type",
        ),
        Index("ix_stw_objective_vote_links_vote_item_id", "vote_item_id"),
    )

    objective_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("stw_objectives.objective_id", ondelete="CASCADE", name="fk_stw_obj_vote_links_objective_id"),
        primary_key=True,
    )
    vote_item_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("vote_items.item_id", ondelete="CASCADE", name="fk_stw_obj_vote_links_item_id"),
        primary_key=True,
    )
    link_type: Mapped[str] = mapped_column(Text, nullable=False)
    link_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _now_ts()


class StwSelectionReviewModel(Base):
    """Selection Workbench review dossiers and migrated worklist selection logs."""

    __tablename__ = "stw_selection_reviews"
    __table_args__ = (
        _src_unique("stw_selection_reviews"),
        CheckConstraint("company_uuid IS NOT NULL OR legacy_issuer_id IS NOT NULL", name="ck_stw_selection_reviews_company_ref"),
        CheckConstraint(
            "review_type IN ('initial_inclusion', 'periodic_continuation', 'ad_hoc_trigger', 'termination_review')",
            name="ck_stw_selection_reviews_review_type",
        ),
        CheckConstraint("interaction_class IN ('Engagement', 'Dialogue')", name="ck_stw_selection_reviews_interaction"),
        CheckConstraint(
            "coalition_role IN ('N/A (Individual)', 'Lead Engager', 'Co-Lead', 'Active Participant', 'Passive Signatory')",
            name="ck_stw_selection_reviews_coalition",
        ),
        CheckConstraint(
            "review_status IN ('Draft', 'Staged', 'Pending_Four_Eyes', 'Ratified', 'Rejected')",
            name="ck_stw_selection_reviews_status",
        ),
        CheckConstraint(
            "NOT four_eyes_required OR ratified_by IS NULL "
            f"OR (length({_btrim('ratified_by')}) > 0 AND lower({_btrim('ratified_by')}) <> lower({_btrim('analyst_id')}))",
            name="ck_stw_selection_reviews_four_eyes",
        ),
        CheckConstraint(
            f"lower({_btrim('analyst_id')}) <> 'model' "
            f"AND (ratified_by IS NULL OR lower({_btrim('ratified_by')}) <> 'model')",
            name="ck_stw_selection_reviews_no_model",
        ),
        CheckConstraint(
            f"length({_btrim('analyst_id')}) > 0 "
            f"AND (ratified_by IS NULL OR length({_btrim('ratified_by')}) > 0)",
            name="ck_stw_selection_reviews_nonblank_actors",
        ),
        Index("ix_stw_selection_reviews_company_uuid", "company_uuid"),
        Index("ix_stw_selection_reviews_cycle_scope", "cycle", "scope"),
        Index("ix_stw_selection_reviews_status", "review_status"),
    )

    review_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = mapped_column(Text, nullable=False, default="app", server_default="app")
    external_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    company_uuid: Mapped[uuid.UUID | None] = _company_fk("stw_selection_reviews", nullable=True)
    legacy_issuer_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    cycle: Mapped[str | None] = mapped_column(Text, nullable=True)
    scope: Mapped[str] = mapped_column(Text, nullable=False, default="house", server_default="house")
    review_type: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="initial_inclusion",
        server_default="initial_inclusion",
    )
    exposure_eur_snapshot: Mapped[Decimal] = mapped_column(
        Numeric(18, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default="0.00",
    )
    policy_version: Mapped[str] = mapped_column(Text, nullable=False, default="v0", server_default="v0")
    weights_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gorules_recommendation: Mapped[dict] = _jsonb_dict()
    proposed_tier: Mapped[str] = mapped_column(Text, nullable=False, default="monitor", server_default="monitor")
    interaction_class: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="Engagement",
        server_default="Engagement",
    )
    coalition_role: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="N/A (Individual)",
        server_default="N/A (Individual)",
    )
    capacity_impact_json: Mapped[dict] = _jsonb_dict()
    overlay_conflict_flags: Mapped[list] = _jsonb_list()
    rationale_memo: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    analyst_id: Mapped[str] = mapped_column(Text, nullable=False)
    four_eyes_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    ratified_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    ratified_at: Mapped[datetime | None] = _opt_ts()
    review_status: Mapped[str] = mapped_column(Text, nullable=False, default="Draft", server_default="Draft")
    created_at: Mapped[datetime] = _now_ts()
    extension_metadata: Mapped[dict] = _jsonb_dict()


class StwProgrammeLifecycleEventModel(Base):
    """Append-only programme inclusion/continuation/termination events (zero survivorship bias)."""

    __tablename__ = "stw_programme_lifecycle_events"
    __table_args__ = (
        _src_unique("stw_programme_lifecycle_events"),
        CheckConstraint("company_uuid IS NOT NULL OR legacy_issuer_id IS NOT NULL", name="ck_stw_lifecycle_company_ref"),
        CheckConstraint(
            "action IN ('INCLUDE', 'CONTINUE', 'TERMINATE', 'DECLINE_MONITOR', 'PROPOSE', 'REMOVE')",
            name="ck_stw_lifecycle_action",
        ),
        CheckConstraint(
            "exit_reason_code IS NULL OR exit_reason_code IN ("
            "'objectives_met', 'below_threshold_divested', 'unresponsive_exhausted', "
            "'exclusion_referral', 'consolidated')",
            name="ck_stw_lifecycle_exit_reason_code",
        ),
        CheckConstraint(
            "action <> 'TERMINATE' OR exit_reason_code IS NOT NULL",
            name="ck_stw_lifecycle_terminate_exit_code",
        ),
        CheckConstraint(
            f"validator_id IS NULL OR (length({_btrim('validator_id')}) > 0 "
            f"AND lower({_btrim('validator_id')}) <> lower({_btrim('actor_id')}))",
            name="ck_stw_lifecycle_four_eyes",
        ),
        CheckConstraint(
            f"lower({_btrim('actor_id')}) <> 'model' "
            f"AND (validator_id IS NULL OR lower({_btrim('validator_id')}) <> 'model')",
            name="ck_stw_lifecycle_no_model",
        ),
        CheckConstraint(
            f"length({_btrim('actor_id')}) > 0 "
            f"AND (validator_id IS NULL OR length({_btrim('validator_id')}) > 0)",
            name="ck_stw_lifecycle_nonblank_actors",
        ),
        Index("ix_stw_lifecycle_company_prog", "company_uuid", "programme_id", "effective_at"),
        Index("ix_stw_lifecycle_review_id", "review_id"),
    )

    lifecycle_event_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = mapped_column(Text, nullable=False, default="app", server_default="app")
    external_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_id: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("stw_selection_reviews.review_id", ondelete="RESTRICT", name="fk_stw_lifecycle_review_id"),
        nullable=True,
    )
    company_uuid: Mapped[uuid.UUID | None] = _company_fk("stw_programme_lifecycle_events", nullable=True)
    legacy_issuer_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    company_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    programme_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("stw_programmes.programme_id", name="fk_stw_lifecycle_programme_id"),
        nullable=False,
    )
    action: Mapped[str] = mapped_column(Text, nullable=False)
    exit_reason_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    non_selection_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    promoted_expectation_ids: Mapped[list[str]] = _text_array()
    citation_ids: Mapped[list[str]] = _text_array()
    actor_id: Mapped[str] = mapped_column(Text, nullable=False)
    validator_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    effective_at: Mapped[datetime] = _now_ts()
    extension_metadata: Mapped[dict] = _jsonb_dict()


class StwTierAssignmentModel(Base):
    """Append-only coverage tier assignments and bilateral picks/withdrawals."""

    __tablename__ = "stw_tier_assignments"
    __table_args__ = (
        _src_unique("stw_tier_assignments"),
        CheckConstraint(
            "record_kind IN ('assignment', 'bilateral_pick', 'bilateral_withdraw')",
            name="ck_stw_tier_assignments_kind",
        ),
        CheckConstraint(
            "tier IS NULL OR tier IN ("
            "'bilateral', 'letter', 'monitor', 'thematic_collaborative', "
            "'priority_bilateral', 'scaled_baseline', 'systemic')",
            name="ck_stw_tier_assignments_tier",
        ),
        CheckConstraint(
            f"lower({_btrim('decided_by')}) <> 'model' "
            f"AND (validator_by IS NULL OR lower({_btrim('validator_by')}) <> 'model')",
            name="ck_stw_tier_assignments_no_model",
        ),
        CheckConstraint(
            f"length({_btrim('decided_by')}) > 0 "
            f"AND (validator_by IS NULL OR length({_btrim('validator_by')}) > 0)",
            name="ck_stw_tier_assignments_nonblank_actors",
        ),
        Index("ix_stw_tier_assignments_company_uuid", "company_uuid", "assigned_at"),
        Index("ix_stw_tier_assignments_issuer_kind", "legacy_issuer_id", "record_kind", "assigned_at"),
    )

    assignment_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = mapped_column(Text, nullable=False, default="app", server_default="app")
    external_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    company_uuid: Mapped[uuid.UUID | None] = _company_fk("stw_tier_assignments", nullable=True)
    legacy_issuer_id: Mapped[str] = mapped_column(Text, nullable=False)
    company_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    record_kind: Mapped[str] = mapped_column(Text, nullable=False, default="assignment", server_default="assignment")
    tier: Mapped[str | None] = mapped_column(Text, nullable=True)
    rule: Mapped[str | None] = mapped_column(Text, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    inputs_json: Mapped[dict] = _jsonb_dict()
    decided_by: Mapped[str] = mapped_column(Text, nullable=False)
    validator_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    assigned_at: Mapped[datetime] = _now_ts()
    extension_metadata: Mapped[dict] = _jsonb_dict()


class StwPolicyVersionModel(Base):
    """Versioned GoRules and stewardship policies with Four-Eyes activation gate."""

    __tablename__ = "stw_policy_versions"
    __table_args__ = (
        UniqueConstraint("scope", "policy_id", "version", name="uq_stw_policy_versions_scope_policy_ver"),
        _src_unique("stw_policy_versions"),
        CheckConstraint(
            "scope = 'house' OR scope LIKE 'client:%' OR scope LIKE 'theme:%'",
            name="ck_stw_policy_versions_scope",
        ),
        CheckConstraint("version >= 0", name="ck_stw_policy_versions_version"),
        CheckConstraint(
            f"activated_by IS NULL OR (length({_btrim('activated_by')}) > 0 "
            f"AND (lower({_btrim('activated_by')}) <> lower({_btrim('saved_by')}) "
            "OR (scope LIKE 'theme:%' AND COALESCE(activation_path, '') = 'owner_edit')))",
            name="ck_stw_policy_versions_four_eyes",
        ),
        CheckConstraint(
            f"lower({_btrim('saved_by')}) <> 'model' "
            f"AND (activated_by IS NULL OR lower({_btrim('activated_by')}) <> 'model')",
            name="ck_stw_policy_versions_no_model",
        ),
        CheckConstraint(
            f"length({_btrim('saved_by')}) > 0 "
            f"AND (activated_by IS NULL OR length({_btrim('activated_by')}) > 0)",
            name="ck_stw_policy_versions_nonblank_actors",
        ),
        Index("ix_stw_policy_versions_lookup", "scope", "policy_id", "is_active"),
    )

    policy_version_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = mapped_column(Text, nullable=False, default="app", server_default="app")
    external_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    scope: Mapped[str] = mapped_column(Text, nullable=False, default="house", server_default="house")
    policy_id: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[dict] = mapped_column(JSONB, nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    rules_format: Mapped[str | None] = mapped_column(Text, nullable=True)
    activation_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    saved_by: Mapped[str] = mapped_column(Text, nullable=False)
    saved_at: Mapped[datetime] = _now_ts()
    activated_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    activated_at: Mapped[datetime | None] = _opt_ts()
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    activation_history: Mapped[list] = _jsonb_list()
    extension_metadata: Mapped[dict] = _jsonb_dict()


class StwNoteModel(Base):
    """Append-only stewardship analyst notes replacing ``notes/notes.jsonl``."""

    __tablename__ = "stw_notes"
    __table_args__ = (
        _src_unique("stw_notes"),
        CheckConstraint(f"length({_btrim('text')}) BETWEEN 1 AND 2000", name="ck_stw_notes_text_len"),
        CheckConstraint(f"lower({_btrim('author_id')}) <> 'model'", name="ck_stw_notes_no_model"),
        CheckConstraint(f"length({_btrim('author_id')}) > 0", name="ck_stw_notes_nonblank_actor"),
        Index("ix_stw_notes_company_uuid", "company_uuid", "created_at"),
        Index("ix_stw_notes_legacy_company", "legacy_company_id", "created_at"),
    )

    note_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = mapped_column(Text, nullable=False, default="app", server_default="app")
    external_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    company_uuid: Mapped[uuid.UUID | None] = _company_fk("stw_notes", nullable=True)
    legacy_company_id: Mapped[str] = mapped_column(Text, nullable=False)
    engagement_id: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("stw_engagements.engagement_id", ondelete="SET NULL", name="fk_stw_notes_engagement_id"),
        nullable=True,
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    author_id: Mapped[str] = mapped_column(Text, nullable=False)
    scope: Mapped[str] = mapped_column(Text, nullable=False, default="house", server_default="house")
    created_at: Mapped[datetime] = _now_ts()
    extension_metadata: Mapped[dict] = _jsonb_dict()


class StwTriggerModel(Base):
    """Monitoring and escalation triggers replacing ``triggers/events.jsonl``."""

    __tablename__ = "stw_triggers"
    __table_args__ = (
        _src_unique("stw_triggers"),
        CheckConstraint("severity IN ('low', 'medium', 'high')", name="ck_stw_triggers_severity"),
        CheckConstraint("status IN ('open', 'acknowledged', 'resolved')", name="ck_stw_triggers_status"),
        CheckConstraint(f"decided_by IS NULL OR lower({_btrim('decided_by')}) <> 'model'", name="ck_stw_triggers_no_model"),
        CheckConstraint(
            f"decided_by IS NULL OR length({_btrim('decided_by')}) > 0",
            name="ck_stw_triggers_nonblank_actor",
        ),
        Index("ix_stw_triggers_company_uuid", "company_uuid"),
        Index("ix_stw_triggers_status", "status", "severity"),
        Index("ix_stw_triggers_issuer_rule", "legacy_issuer_id", "rule"),
    )

    trigger_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = mapped_column(Text, nullable=False, default="stewardship", server_default="stewardship")
    external_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    company_uuid: Mapped[uuid.UUID | None] = _company_fk("stw_triggers", nullable=True)
    legacy_issuer_id: Mapped[str | None] = mapped_column(Text, nullable=True, default="", server_default="")
    company_name: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    sector: Mapped[str | None] = mapped_column(Text, nullable=True)
    trigger_type: Mapped[str | None] = mapped_column(Text, nullable=True, default="sla_stall", server_default="sla_stall")
    theme: Mapped[str | None] = mapped_column(Text, nullable=True, default="climate", server_default="climate")
    severity: Mapped[str] = mapped_column(Text, nullable=False)
    rule: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    status: Mapped[str] = mapped_column(Text, nullable=False, default="open", server_default="open")
    first_seen_month: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    last_seen_month: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_new: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    decided_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime | None] = _opt_ts()
    raw_payload: Mapped[dict] = _jsonb_dict()
    event_history: Mapped[list] = _jsonb_list()
    created_at: Mapped[datetime] = _now_ts()
    updated_at: Mapped[datetime] = _now_ts()
    extension_metadata: Mapped[dict] = _jsonb_dict()


class StwClientExceptionModel(Base):
    """Rule R6 Client Overlay exceptions stored without duplicating House Truth."""

    __tablename__ = "stw_client_exceptions"
    __table_args__ = (
        _src_unique("stw_client_exceptions"),
        CheckConstraint(
            "exception_type IN ("
            "'escalation_override', 'voting_override', 'exclusion_list', "
            "'programme_override', 'threshold_override', 'reporting_overlay')",
            name="ck_stw_client_exceptions_type",
        ),
        CheckConstraint(
            "kind IS NULL OR kind IN ("
            "'tier_higher', 'tier_lower', 'escalation_higher', "
            "'vote_expectation_differs', 'vote_inconsistent')",
            name="ck_stw_client_exceptions_kind",
        ),
        CheckConstraint(
            "status IN ('open', 'acknowledged', 'resolved', 'dismissed', 'pending', 'active', 'expired')",
            name="ck_stw_client_exceptions_status",
        ),
        CheckConstraint(
            "decision IN ('pending', 'adopt', 'decline', 'active', 'expired')",
            name="ck_stw_client_exceptions_decision",
        ),
        CheckConstraint(
            f"decided_by IS NULL OR lower({_btrim('decided_by')}) <> 'model'",
            name="ck_stw_client_exceptions_no_model",
        ),
        CheckConstraint(
            f"decided_by IS NULL OR length({_btrim('decided_by')}) > 0",
            name="ck_stw_client_exceptions_nonblank_actor",
        ),
        Index("ix_stw_client_exceptions_client_company", "client_id", "company_uuid"),
        Index("ix_stw_client_exceptions_engagement", "engagement_id"),
    )

    exception_id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = mapped_column(Text, nullable=False, default="app", server_default="app")
    external_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    client_id: Mapped[str] = mapped_column(Text, nullable=False)
    client_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    portfolio_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    company_uuid: Mapped[uuid.UUID | None] = _company_fk("stw_client_exceptions", nullable=True)
    legacy_company_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    engagement_id: Mapped[str | None] = mapped_column(
        Text,
        ForeignKey("stw_engagements.engagement_id", ondelete="SET NULL", name="fk_stw_client_exceptions_engagement_id"),
        nullable=True,
    )
    domain: Mapped[str | None] = mapped_column(Text, nullable=True)
    subject_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    evaluation_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    house_evaluation_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    kind: Mapped[str | None] = mapped_column(Text, nullable=True)
    detail: Mapped[dict] = _jsonb_dict()
    status: Mapped[str] = mapped_column(Text, nullable=False, default="open", server_default="open")
    exception_type: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="escalation_override",
        server_default="escalation_override",
    )
    theme: Mapped[str | None] = mapped_column(Text, nullable=True)
    house_step: Mapped[str | None] = mapped_column(Text, nullable=True)
    client_step: Mapped[str | None] = mapped_column(Text, nullable=True)
    decision: Mapped[str] = mapped_column(Text, nullable=False, default="pending", server_default="pending")
    rule_payload: Mapped[dict] = _jsonb_dict()
    note: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    decided_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime | None] = _opt_ts()
    created_at: Mapped[datetime] = _now_ts()
    extension_metadata: Mapped[dict] = _jsonb_dict()


class StwReportRunModel(Base):
    """Compliance-stamped Layer A / Layer B / client reporting runs with E8 gate."""

    __tablename__ = "stw_report_runs"
    __table_args__ = (
        CheckConstraint(
            "report_layer IN ('layer_a_external', 'layer_a_internal_audit', 'layer_b_narrative', "
            "'client_packet', 'regulatory_packet')",
            name="ck_stw_report_runs_layer",
        ),
        CheckConstraint("audience IN ('external', 'internal_audit')", name="ck_stw_report_runs_audience"),
        CheckConstraint(
            "e8_style_status IN ('not_applicable', 'clean', 'flagged', 'cleared')",
            name="ck_stw_report_runs_e8_status",
        ),
        CheckConstraint("export_format IN ('json', 'csv', 'md', 'pdf', 'pptx')", name="ck_stw_report_runs_format"),
        CheckConstraint("ratified_by IS NULL OR e8_style_status <> 'flagged'", name="ck_stw_report_runs_e8_gate"),
        CheckConstraint(
            f"lower({_btrim('generated_by')}) <> 'model' "
            f"AND (ratified_by IS NULL OR lower({_btrim('ratified_by')}) <> 'model') "
            f"AND (approved_by IS NULL OR lower({_btrim('approved_by')}) <> 'model') "
            f"AND (e8_cleared_by IS NULL OR lower({_btrim('e8_cleared_by')}) <> 'model')",
            name="ck_stw_report_runs_no_model",
        ),
        CheckConstraint(
            f"length({_btrim('generated_by')}) > 0 "
            f"AND (ratified_by IS NULL OR length({_btrim('ratified_by')}) > 0) "
            f"AND (approved_by IS NULL OR length({_btrim('approved_by')}) > 0) "
            f"AND (e8_cleared_by IS NULL OR length({_btrim('e8_cleared_by')}) > 0)",
            name="ck_stw_report_runs_nonblank_actors",
        ),
        Index("ix_stw_report_runs_client_created", "client_id", "created_at"),
        Index("ix_stw_report_runs_layer", "report_layer", "created_at"),
    )

    report_run_id: Mapped[str] = mapped_column(
        Text,
        primary_key=True,
        server_default=sql_text("'rep_' || substr(md5(random()::text || clock_timestamp()::text), 1, 12)"),
    )
    report_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    client_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    portfolio_ids: Mapped[list[str]] = _text_array()
    period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    period_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    as_of: Mapped[date | None] = mapped_column(Date, nullable=True)
    as_of_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    policy_versions: Mapped[dict] = _jsonb_dict()
    status: Mapped[str] = mapped_column(Text, nullable=False, default="draft", server_default="draft")
    report_layer: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="layer_a_external",
        server_default="layer_a_external",
    )
    framework: Mapped[str | None] = mapped_column(Text, nullable=True)
    audience: Mapped[str] = mapped_column(Text, nullable=False, default="external", server_default="external")
    anonymised: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    toggles_json: Mapped[dict] = _jsonb_dict()
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    masked_l3_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    e8_style_status: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="not_applicable",
        server_default="not_applicable",
    )
    e8_style_flags: Mapped[list] = _jsonb_list()
    e8_cleared_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    e8_cleared_at: Mapped[datetime | None] = _opt_ts()
    e8_clearance_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    export_format: Mapped[str] = mapped_column(Text, nullable=False, default="json", server_default="json")
    artifact_uri: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_sha256: Mapped[str | None] = mapped_column(Text, nullable=True)
    generated_by: Mapped[str] = mapped_column(Text, nullable=False, default="system", server_default="system")
    approved_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    ratified_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    ratified_at: Mapped[datetime | None] = _opt_ts()
    created_at: Mapped[datetime] = _now_ts()
    extension_metadata: Mapped[dict] = _jsonb_dict()


__all__ = [
    "STEWARDIQ_TABLES",
    "StwProgrammeModel",
    "StwCaseProgrammeModel",
    "StwObjectiveLibraryModel",
    "StwProgrammeExpectationModel",
    "StwProgrammeAssessmentModel",
    "StwSectorMaterialRiskModel",
    "StwEvidenceAssessmentModel",
    "StwValidationEventModel",
    "StwEscalationChangeModel",
    "StwObjectiveVoteLinkModel",
    "StwSelectionReviewModel",
    "StwProgrammeLifecycleEventModel",
    "StwTierAssignmentModel",
    "StwPolicyVersionModel",
    "StwNoteModel",
    "StwTriggerModel",
    "StwClientExceptionModel",
    "StwReportRunModel",
]
