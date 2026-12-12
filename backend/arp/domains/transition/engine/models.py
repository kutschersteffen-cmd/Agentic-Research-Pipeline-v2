"""Topic-agnostic domain models for plans, 4-pillar barriers, feasibility, and barrier overlay scoring.

Pure Pydantic v2 schemas: zero LLM calls, zero DB coupling, living strictly inside
`arp.domains.transition.engine`.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field


class Controllability(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class BarrierPillar(StrEnum):
    REGULATION = "regulation"
    TECHNOLOGY = "technology"
    DEMAND = "demand"
    ECONOMICS = "economics"


class ConfidenceTier(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class GovernanceStatus(StrEnum):
    BUNDLED = "bundled"
    PROPOSED = "proposed"
    RATIFIED = "ratified"
    REJECTED = "rejected"


BarrierRating = Literal["H", "M", "L", "not_rated", "conflict"]
FindingSeverity = Literal["INFO", "WARNING", "CRITICAL"]


class EvidenceRef(BaseModel):
    """Verifiable provenance attached to an extracted claim or fact."""

    document_id: str = Field(min_length=1)
    page_number: int = Field(ge=1)
    verbatim_quote: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)
    source_tier: Literal["primary", "secondary", "analyst"] = "primary"
    verified_at: date | None = None
    locator: str | None = None
    url: str | None = None


class EntityProfile(BaseModel):
    """Subject entity being assessed under a given Topic Pack."""

    entity_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    sector: str = Field(min_length=1)
    reporting_year: int = Field(ge=2015, le=2050)
    consolidation_boundary: str = Field(min_length=1)
    operating_regions: list[str] = Field(default_factory=list)
    region_weights: dict[str, float] = Field(default_factory=dict)
    methodology_notes: dict[str, str] = Field(default_factory=dict)
    baseline_metrics: dict[str, float] = Field(default_factory=dict)
    baseline_unit: str = "tCO2e"


class QuantifiedTarget(BaseModel):
    """A quantified reduction, restoration, diversification, or intensity target."""

    target_id: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    sub_categories: list[str] = Field(default_factory=list)
    base_year: int = Field(ge=1990, le=2050)
    target_year: int = Field(ge=2020, le=2100)
    improvement_pct: float = Field(ge=0.0, le=100.0)
    uses_external_credits: bool = False
    third_party_validated: bool = False
    validation_body: str | None = None
    evidence: EvidenceRef


class ActionLever(BaseModel):
    """A concrete transition/mitigation/resilience action disclosed by the entity."""

    lever_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    action_type: str = Field(min_length=1)
    linked_target_id: str = Field(min_length=1)
    status: Literal["implemented", "piloting", "planned", "unverified"] = "planned"
    expected_impact: float | None = Field(default=None, ge=0.0)
    impact_unit: str | None = None
    start_year: int = Field(ge=2000, le=2100)
    end_year: int = Field(ge=2000, le=2100)
    regions: list[str] = Field(default_factory=list)
    criterion_code: str | None = None
    evidence: EvidenceRef


class ResourceAllocation(BaseModel):
    """Aligned (transition/positive) vs. misaligned (legacy/harmful) capital or operational spend."""

    allocation_id: str = Field(min_length=1)
    linked_lever_id: str | None = None
    spend_type: Literal["CapEx", "OpEx", "R&D"] = "CapEx"
    amount: float = Field(ge=0.0)
    currency: str = "EUR"
    period_start: int = Field(ge=2015, le=2060)
    period_end: int = Field(ge=2015, le=2060)
    taxonomy_aligned: bool | None = None
    is_misaligned: bool = False
    evidence: EvidenceRef


class LegacyExposure(BaseModel):
    """Locked-in emissions, high-risk land/ecosystem footprint, or concentrated legacy contracts."""

    exposure_id: str = Field(min_length=1)
    asset_type: str = Field(min_length=1)
    remaining_lifetime_years: int = Field(ge=0)
    projected_locked_in_impact: float = Field(ge=0.0)
    impact_unit: str = "tCO2e"
    phase_out_plan_disclosed: bool = False
    evidence: EvidenceRef


class GovernanceProfile(BaseModel):
    """Board accountability, formal approval, and executive incentive alignment."""

    board_oversight: bool = False
    plan_approved_by_board: bool = False
    exec_remuneration_linked_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    review_cadence: str | None = None
    accountable_executive: str | None = None
    evidence: EvidenceRef


class DependencyAssumption(BaseModel):
    """External assumption the plan relies on; optionally linked to a Barrier metric for fact checking."""

    dependency_id: str = Field(min_length=1)
    pillar: BarrierPillar
    description: str = Field(min_length=1)
    controllability: Controllability
    affected_impact_share_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    mitigation_if_delayed: str | None = None
    metric_key: str | None = None
    assumed_value: float | None = None
    unit: str | None = None
    region: str | None = None
    evidence: EvidenceRef


class StakeholderEngagement(BaseModel):
    """Value-chain, supplier, customer, community, or policy engagement action."""

    engagement_id: str = Field(min_length=1)
    stakeholder_group: str = Field(min_length=1)
    coverage_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    escalation_mechanism: str | None = None
    evidence: EvidenceRef


class HistoricalProgress(BaseModel):
    """Reported historical performance for trajectory-drift and restatement checks."""

    year: int = Field(ge=2000, le=2060)
    actual_primary_metric: float | None = Field(default=None, ge=0.0)
    actual_value_chain_metric: float | None = Field(default=None, ge=0.0)
    base_year_recalculated: bool = False
    recalculation_reason: str | None = None
    evidence: EvidenceRef


class ExternalCreditOrOffset(BaseModel):
    """Carbon credits/removals, biodiversity credits, or mineral book-and-claim certificates."""

    credit_id: str = Field(min_length=1)
    credit_type: Literal["removal_or_restoration", "offset"] = "offset"
    volume: float = Field(ge=0.0)
    unit: str = "tCO2e"
    permanence_years: int | None = Field(default=None, ge=0)
    certification_standard: str | None = None
    used_for_gross_target: bool = False
    evidence: EvidenceRef


class AssessmentPlan(BaseModel):
    """Complete structured transition/sustainability plan for any Topic Pack."""

    topic_id: str = Field(min_length=1)
    entity: EntityProfile
    targets: list[QuantifiedTarget] = Field(default_factory=list)
    levers: list[ActionLever] = Field(default_factory=list)
    resources: list[ResourceAllocation] = Field(default_factory=list)
    legacy_exposures: list[LegacyExposure] = Field(default_factory=list)
    governance: GovernanceProfile | None = None
    dependencies: list[DependencyAssumption] = Field(default_factory=list)
    engagements: list[StakeholderEngagement] = Field(default_factory=list)
    historical_progress: list[HistoricalProgress] = Field(default_factory=list)
    external_credits: list[ExternalCreditOrOffset] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Topic Pack & Scoring Configuration Models
# ---------------------------------------------------------------------------


class SemanticMetricDef(BaseModel):
    key: str
    canonical_name: str
    definition: str
    exclusions: list[str] = Field(default_factory=list)
    common_synonyms: list[str] = Field(default_factory=list)
    framework_mappings: dict[str, str] = Field(default_factory=dict)


class SectorRequirementRule(BaseModel):
    rule_id: str
    sector: str
    required_scope: str
    required_sub_category: str
    severity: FindingSeverity = "CRITICAL"
    message: str


class ScoringWeights(BaseModel):
    ambition: float = Field(default=25.0, ge=0.0, le=100.0)
    levers: float = Field(default=25.0, ge=0.0, le=100.0)
    resources: float = Field(default=20.0, ge=0.0, le=100.0)
    governance: float = Field(default=15.0, ge=0.0, le=100.0)
    delivery: float = Field(default=15.0, ge=0.0, le=100.0)
    ambition_near_term_share: float = Field(default=0.65, ge=0.0, le=1.0)
    ambition_validated_share: float = Field(default=0.15, ge=0.0, le=1.0)
    ambition_value_chain_share: float = Field(default=0.20, ge=0.0, le=1.0)
    levers_coverage_share: float = Field(default=0.80, ge=0.0, le=1.0)
    levers_implemented_share: float = Field(default=0.20, ge=0.0, le=1.0)
    resources_aligned_share: float = Field(default=0.85, ge=0.0, le=1.0)
    resources_taxonomy_bonus: float = Field(default=0.15, ge=0.0, le=1.0)
    governance_oversight_share: float = Field(default=0.30, ge=0.0, le=1.0)
    governance_approval_share: float = Field(default=0.30, ge=0.0, le=1.0)
    governance_remuneration_share: float = Field(default=0.40, ge=0.0, le=1.0)


class ScoringThresholds(BaseModel):
    near_term_min_years: int = Field(default=5, ge=1, le=20)
    near_term_max_years: int = Field(default=10, ge=1, le=30)
    min_abatement_coverage_ratio: float = Field(default=0.60, ge=0.0, le=1.0)
    max_unmitigated_low_ctrl_dep_pct: float = Field(default=30.0, ge=0.0, le=100.0)
    min_exec_remuneration_pct: float = Field(default=5.0, ge=0.0, le=100.0)
    drift_check_max_years_left: int = Field(default=5, ge=1, le=20)
    advanced_min_score: float = Field(default=75.0, ge=0.0, le=100.0)
    intermediate_min_score: float = Field(default=45.0, ge=0.0, le=100.0)
    staleness_days: int = Field(default=548, ge=30, le=3650)
    critical_misaligned_sectors: list[str] = Field(default_factory=list)
    enable_gate_near_term_basic: bool = True
    enable_gate_critical_cap: bool = True
    enable_gate_governance_cap: bool = True


class FeasibilityScoringConfig(BaseModel):
    rating_score_h: float = Field(default=100.0, ge=0.0, le=100.0)
    rating_score_m: float = Field(default=55.0, ge=0.0, le=100.0)
    rating_score_l: float = Field(default=20.0, ge=0.0, le=100.0)
    pillar_weights: dict[BarrierPillar, float] = Field(
        default_factory=lambda: {
            BarrierPillar.REGULATION: 25.0,
            BarrierPillar.TECHNOLOGY: 25.0,
            BarrierPillar.DEMAND: 25.0,
            BarrierPillar.ECONOMICS: 25.0,
        }
    )
    binding_pillar_weight: float = Field(default=0.35, ge=0.0, le=0.80)
    readiness_implemented: float = Field(default=1.00, ge=0.1, le=1.0)
    readiness_piloting_funded: float = Field(default=0.80, ge=0.1, le=1.0)
    readiness_piloting_unfunded: float = Field(default=0.65, ge=0.1, le=1.0)
    readiness_planned_funded: float = Field(default=0.75, ge=0.1, le=1.0)
    readiness_planned_unfunded: float = Field(default=0.50, ge=0.1, le=1.0)
    readiness_unverified: float = Field(default=0.40, ge=0.1, le=1.0)
    high_feasibility_min: float = Field(default=70.0, ge=0.0, le=100.0)
    moderate_feasibility_min: float = Field(default=45.0, ge=0.0, le=100.0)
    binding_pillar_cutoff: float = Field(default=75.0, ge=0.0, le=100.0)
    assumption_tolerance_pct: float = Field(default=15.0, ge=0.0, le=50.0)
    region_materiality_threshold: float = Field(default=0.05, ge=0.0, le=0.50)


class BarrierOverlayCapConfig(BaseModel):
    """Deterministic Barrier Overlay Cap limiting post-penalty scores under barrier headwinds."""

    enabled: bool = True
    severe_cap: float = Field(default=55.0, ge=0.0, le=100.0)
    moderate_cap: float = Field(default=70.0, ge=0.0, le=100.0)
    low_cap: float = Field(default=100.0, ge=0.0, le=100.0)
    severe_l_count_threshold: int = Field(default=3, ge=1, le=20)
    moderate_l_count_threshold: int = Field(default=1, ge=1, le=20)
    severe_low_exposure_pct: float = Field(default=50.0, ge=0.0, le=100.0)


class ScoringConfig(BaseModel):
    """Complete user-editable scoring definition for a Transition Intel project."""

    weights: ScoringWeights = Field(default_factory=ScoringWeights)
    thresholds: ScoringThresholds = Field(default_factory=ScoringThresholds)
    feasibility: FeasibilityScoringConfig = Field(default_factory=FeasibilityScoringConfig)
    critical_flag_penalty: float = Field(default=10.0, ge=0.0, le=50.0)
    warning_flag_penalty: float = Field(default=3.0, ge=0.0, le=25.0)
    max_flag_penalty: float = Field(default=20.0, ge=0.0, le=100.0)
    barrier_overlay_cap: BarrierOverlayCapConfig = Field(default_factory=BarrierOverlayCapConfig)


class BarrierFactSpec(BaseModel):
    id: str
    label: str
    type: Literal["number", "boolean", "string", "date"] = "number"
    unit: str | None = None
    formula: Literal["ratio", "ratio_pct", "difference"] | None = None
    inputs: list[str] = Field(default_factory=list)


class BarrierParamSpec(BaseModel):
    id: str
    label: str
    value: Any = None
    status: Literal["closed", "open"] = "closed"
    source: str | None = None
    by_region: dict[str, Any] = Field(default_factory=dict)


class BarrierIndicatorSpec(BaseModel):
    code: str
    sector: str
    pillar: BarrierPillar
    name: str
    question: str
    metric_description: str
    unit: str | None = None
    regions: list[str]
    action_types: list[str] = Field(default_factory=list)
    assumption_metric_keys: list[str] = Field(default_factory=list)
    facts: list[BarrierFactSpec] = Field(default_factory=list)
    params: list[BarrierParamSpec] = Field(default_factory=list)
    levels: dict[Literal["H", "M"], dict[str, Any]]
    rubric_summary: dict[Literal["H", "M", "L"], str] = Field(default_factory=dict)


class BarrierFactValue(BaseModel):
    id: str
    indicator_code: str
    region: str
    fact_id: str
    value: float | bool | str
    unit: str | None = None
    document: str
    page: int | None = None
    locator: str | None = None
    quote: str
    confidence: ConfidenceTier = ConfidenceTier.HIGH
    source_tier: Literal["primary", "secondary", "analyst"] = "primary"
    verified_at: date
    url: str | None = None
    counted: bool = True


class ActionTaxonomyItem(BaseModel):
    id: str
    sector: str
    label: str
    description: str


class TopicPack(BaseModel):
    """Declarative configuration enabling Climate, Nature, and Critical Minerals on one core engine."""

    topic_id: str
    name: str
    short_label: str
    description: str
    frameworks: list[str]
    primary_scope: str
    split_primary_scopes: list[str] = Field(default_factory=list)
    value_chain_scope: str
    primary_unit: str
    aligned_spend_label: str
    misaligned_spend_label: str
    sectors: list[str]
    regions: list[str]
    fx_to_eur: dict[str, float] = Field(
        default_factory=lambda: {"EUR": 1.0, "USD": 0.92, "GBP": 1.17, "CHF": 1.05, "CNY": 0.13}
    )
    weights: ScoringWeights = Field(default_factory=ScoringWeights)
    thresholds: ScoringThresholds = Field(default_factory=ScoringThresholds)
    feasibility_scoring: FeasibilityScoringConfig = Field(default_factory=FeasibilityScoringConfig)
    synonyms: dict[str, list[str]] = Field(default_factory=dict)
    semantic_registry: dict[str, SemanticMetricDef]
    sector_requirements: list[SectorRequirementRule] = Field(default_factory=list)
    action_taxonomy: list[ActionTaxonomyItem] = Field(default_factory=list)
    barrier_indicators: list[BarrierIndicatorSpec] = Field(default_factory=list)
    initial_barrier_facts: list[BarrierFactValue] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Assessment Output Models
# ---------------------------------------------------------------------------


class AssessmentFinding(BaseModel):
    rule_id: str
    severity: FindingSeverity
    dimension: str
    message: str


class DimensionScore(BaseModel):
    dimension: str
    score: float
    max_score: float
    rationale: str


class PlanAssessmentResult(BaseModel):
    topic_id: str
    entity_id: str
    entity_name: str
    sector: str
    raw_score: float
    maturity_tier: Literal["Basic", "Intermediate", "Advanced"]
    capped_by_gating: bool
    dimension_scores: list[DimensionScore]
    findings: list[AssessmentFinding] = Field(default_factory=list)
    metrics_summary: dict[str, Any] = Field(default_factory=dict)


class ConditionEvaluation(BaseModel):
    fact_id: str
    label: str
    outcome: Literal["pass", "fail", "unknown", "mixed"]
    detail: str


class LevelEvaluation(BaseModel):
    level: Literal["H", "M"]
    outcome: Literal["pass", "fail", "unknown", "mixed"]
    conditions: list[ConditionEvaluation] = Field(default_factory=list)


class BarrierCellResult(BaseModel):
    indicator_code: str
    indicator_name: str
    sector: str
    pillar: BarrierPillar
    region: str
    rating: BarrierRating
    confidence: ConfidenceTier
    verified_at: date | None = None
    age_days: int | None = None
    is_stale: bool = False
    status: GovernanceStatus = GovernanceStatus.BUNDLED
    proposed_rating: BarrierRating | None = None
    proposed_rationale: str | None = None
    proposed_by: str | None = None
    ratified_by: str | None = None
    ratified_at: datetime | None = None
    audit_count: int = 0
    missing_facts: list[str] = Field(default_factory=list)
    open_params: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    levels: dict[str, LevelEvaluation] = Field(default_factory=dict)
    cited_facts: list[BarrierFactValue] = Field(default_factory=list)


class LeverBarrierLink(BaseModel):
    indicator_code: str
    indicator_name: str
    pillar: BarrierPillar
    region: str
    rating: BarrierRating
    confidence: ConfidenceTier
    is_stale: bool
    summary: str


class LeverFeasibilityResult(BaseModel):
    lever_id: str
    lever_name: str
    action_type: str
    status: str
    expected_impact: float | None = None
    impact_share_pct: float = 0.0
    regions_evaluated: list[str] = Field(default_factory=list)
    pillar_scores: dict[BarrierPillar, float | None] = Field(default_factory=dict)
    pillar_ratings: dict[BarrierPillar, BarrierRating] = Field(default_factory=dict)
    binding_pillar: BarrierPillar | None = None
    barrier_environment_score: float | None = None
    readiness_multiplier: float = 1.0
    effective_feasibility_score: float | None = None
    feasibility_band: Literal["High", "Moderate", "Constrained", "Low", "Unmapped"] = "Unmapped"
    matched_barriers: list[LeverBarrierLink] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class AssumptionRealityGap(BaseModel):
    dependency_id: str
    pillar: BarrierPillar
    region: str
    metric_key: str
    assumed_value: float
    assumed_unit: str | None = None
    verified_value: float | None = None
    verified_unit: str | None = None
    indicator_code: str | None = None
    gap_value: float | None = None
    assessment: Literal["aligned", "optimistic_gap", "conservative", "unverified"]
    explanation: str


class IntegratedAssessmentResult(BaseModel):
    """Unified output combining Plan Credibility + 4-Pillar Barrier Feasibility + Conclusion."""

    topic_id: str
    topic_name: str
    entity_id: str
    entity_name: str
    sector: str
    operating_regions: list[str]
    plan_assessment: PlanAssessmentResult
    pillar_feasibility_scores: dict[BarrierPillar, float | None]
    pillar_feasibility_ratings: dict[BarrierPillar, BarrierRating]
    overall_feasibility_score: float | None = None
    feasibility_tier: Literal["High", "Moderate", "Low", "Unmapped"]
    binding_pillar: BarrierPillar | None = None
    impact_exposed_to_low_barriers_pct: float = 0.0
    lever_assessments: list[LeverFeasibilityResult] = Field(default_factory=list)
    assumption_gaps: list[AssumptionRealityGap] = Field(default_factory=list)
    conclusion_label: str
    conclusion_summary: str
    recommended_actions: list[str] = Field(default_factory=list)


class OverallScoreSummary(BaseModel):
    """Final waterfall score summary with deterministic Barrier Overlay Cap and rating band."""

    raw_score: float
    flag_penalty: float
    post_penalty_score: float
    barrier_cap: float | None
    final_score: float
    capped_by_barriers: bool
    barrier_cap_reason: str
    letter_rating: str
    stewardiq_grade: str
    maturity_tier: Literal["Basic", "Intermediate", "Advanced"]
    feasibility_score: float | None
    feasibility_tier: Literal["High", "Moderate", "Low", "Unmapped"]
    binding_pillar: str | None
    conclusion_label: str
    conclusion_summary: str
    recommended_actions: list[str] = Field(default_factory=list)
    provisional: bool = False
    scoring_mode: Literal["plan_credibility", "walk_talk_fallback"] = "plan_credibility"
    critical_count: int = 0
    warning_count: int = 0
    l_barrier_count: int = 0
    m_barrier_count: int = 0
    h_barrier_count: int = 0
    low_barrier_exposure_pct: float = 0.0
