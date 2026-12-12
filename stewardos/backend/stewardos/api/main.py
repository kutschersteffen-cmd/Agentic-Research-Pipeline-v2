"""StewardOS Unified FastAPI Boundary (API-First, Recommendation-Only)."""

from __future__ import annotations

from collections.abc import Generator

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from stewardos.api.auth_dep import get_principal
from stewardos.core.auth import Principal
from stewardos.core.errors import (
    AuthorizationError,
    InvalidStateTransitionError,
    NotFoundError,
    PolicyViolationError,
    StewardOSError,
)
from stewardos.core.types import (
    AudienceScope,
    EngagementStage,
    InteractionType,
    StagedActionStatus,
    StagedActionType,
    VoteDirection,
)
from stewardos.domains.engagement.public import (
    advance_engagement_stage,
    create_engagement,
    evaluate_universe_rules,
    generate_gap_driven_briefing_and_outreach,
    list_engagements,
    list_saved_universes,
    log_engagement_interaction,
    merge_saved_universes,
    save_thematic_universe,
    select_target_companies,
    stage_call_documentation_extraction,
    stage_engagement_prep_briefing,
    stage_outreach_draft,
)
from stewardos.domains.governance.public import (
    get_chunk_evidence_trace,
    list_audit_logs,
    list_staged_actions,
    review_staged_action,
    search_context_chunks,
    stage_action,
)
from stewardos.domains.ontology.public import (
    list_issuers,
    list_value_chain_nodes,
    run_shock_analysis,
)
from stewardos.domains.proxy_beacon.public import (
    PolicyThresholds,
    approve_vote_recommendation,
    backtest_yaml_dsl,
    draft_policy_yaml,
    evaluate_resolution_policy,
    export_proxy_bundle,
    extract_meeting_facts_from_filings,
    generate_agm_research_pack,
    get_peer_benchmark,
    get_policy_catalogue_and_dsl,
    get_sec_lab_samples,
    get_shadow_and_audit_summary,
    ingest_sec_html_into_ballots,
    list_proxy_meetings,
    override_mandate_vote,
    publish_policy_dsl,
    request_recommendation_override,
    run_sec_html_lab,
    run_voteforge_live_check,
    save_voteforge_policy,
    simulate_portfolio_policy,
    simulate_resolution_policy,
    update_mandate_policy_assignment,
)
from stewardos.domains.semantic.public import get_issuer_kpis, get_portfolio_stewardship_summary
from stewardos.runtime.container import Container, build_company_360_dossier, wire


def _map_domain_error(exc: StewardOSError) -> HTTPException:
    if isinstance(exc, NotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, AuthorizationError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, (PolicyViolationError, InvalidStateTransitionError)):
        return HTTPException(status_code=422, detail=str(exc))
    return HTTPException(status_code=400, detail=str(exc))


# --- Request Schemas ---


class ShockAnalysisRequest(BaseModel):
    origin_node_code: str
    max_hops: int = Field(default=3, ge=0, le=5)
    include_unverified: bool = True


class ContextSearchRequest(BaseModel):
    query: str = ""
    issuer_id: str | None = None
    limit: int = Field(default=8, ge=1, le=25)


class OverrideRecommendationRequest(BaseModel):
    proposed_direction: VoteDirection
    rationale: str = Field(min_length=50)
    cited_chunk_ids: list[str] = Field(min_length=1)


class PolicyThresholdsRequest(BaseModel):
    max_director_boards: int = Field(default=4, ge=1, le=10)
    max_ceo_boards: int = Field(default=2, ge=1, le=6)
    min_board_independence_pct: float = Field(default=50.0, ge=0.0, le=100.0)
    min_stalled_days: int = Field(default=180, ge=30, le=730)
    max_ceo_pay_ratio: float = Field(default=2.5, ge=0.5, le=10.0)
    min_prior_sop_pct: float = Field(default=70.0, ge=0.0, le=100.0)
    max_auditor_tenure_years: int = Field(default=20, ge=1, le=100)
    max_non_audit_fee_pct: float = Field(default=50.0, ge=0.0, le=100.0)
    min_transition_plan_score: float = Field(default=50.0, ge=0.0, le=100.0)

    def to_domain(self) -> PolicyThresholds:
        return PolicyThresholds(**self.model_dump(exclude={"fiscal_year"}))


class StageActionRequest(BaseModel):
    action_type: StagedActionType
    issuer_id: str | None = None
    audience_scope: AudienceScope = AudienceScope.PUBLIC_STEWARDSHIP
    payload: dict
    cited_chunk_ids: list[str] = Field(default_factory=list)


class ReviewStagedActionRequest(BaseModel):
    decision: StagedActionStatus
    comment: str = ""


class AdvanceEngagementRequest(BaseModel):
    target_stage: EngagementStage
    note: str = ""


class OutreachDraftRequest(BaseModel):
    issuer_id: str
    interaction_type: InteractionType = InteractionType.OUTREACH_LETTER
    topic: str = Field(min_length=5)
    audience_scope: AudienceScope = AudienceScope.PUBLIC_STEWARDSHIP


class CreateEngagementRequest(BaseModel):
    issuer_id: str
    theme: str = Field(min_length=3)
    objective: str = Field(min_length=10)
    priority_tier: str = Field(default="TIER_1")


class LogInteractionRequest(BaseModel):
    interaction_type: InteractionType = InteractionType.MANAGEMENT_CALL
    counterparties: str = Field(min_length=2)
    summary: str = Field(min_length=10)
    auto_extract_commitments: bool = True


class StageDocExtractionRequest(BaseModel):
    interaction_type: InteractionType = InteractionType.MANAGEMENT_CALL
    counterparties: str = Field(min_length=2)
    raw_notes: str = Field(min_length=10)
    audience_scope: AudienceScope = AudienceScope.PUBLIC_STEWARDSHIP


class PortfolioSimulationRequest(PolicyThresholdsRequest):
    fiscal_year: int | None = None


class UniverseRulesRequest(BaseModel):
    sector: str | None = None
    portfolios: list[str] | None = None
    min_aum_m: float = 0.0
    min_carbon_intensity: float = 0.0
    max_transition_score: float = 100.0
    min_contentious_resolutions: int = 0
    target_financed_emissions_pct: float | None = Field(default=None, ge=1.0, le=100.0)


class SaveUniverseRequest(BaseModel):
    name: str = Field(min_length=3)
    description: str = ""
    rules: UniverseRulesRequest


class MergeUniversesRequest(BaseModel):
    universe_ids: list[str]
    mode: str = "UNION"
    portfolios: list[str] | None = None


class SecHtmlLabRequest(BaseModel):
    raw_html: str = Field(min_length=20)
    meeting_year: int = 2026
    ticker: str | None = None


class VoteForgeCheckRequest(BaseModel):
    indicator: str
    operator: str = ">"
    threshold: float
    vote_rec: str = "AGAINST"


class SaveVoteForgePolicyRequest(BaseModel):
    policy_name: str = Field(min_length=2)
    rules: list[dict] = Field(default_factory=list)


class AssignMandatePolicyRequest(BaseModel):
    mandate_id: str
    policy_name: str


class MandateVoteOverrideRequest(BaseModel):
    mandate_id: str
    direction: str


class DraftYamlRequest(BaseModel):
    instruction: str = Field(min_length=5)


class BacktestYamlRequest(BaseModel):
    yaml_text: str = Field(min_length=10)
    fiscal_year: int | None = None


class PublishPolicyDslRequest(BaseModel):
    version_tag: str = Field(min_length=2)
    yaml_text: str = Field(min_length=10)


def create_app(container: Container | None = None) -> FastAPI:
    ctr = container or wire()
    app = FastAPI(
        title="StewardOS API",
        version="0.1.0",
        description=(
            "API-first neuro-symbolic Investment Stewardship, ProxyBeacon Recommendation, "
            "and Engagement Lifecycle platform (recommendation-only; zero external vote execution)."
        ),
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def get_db() -> Generator[Session, None, None]:
        session = ctr.session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "mode": "RECOMMENDATION_ONLY"}

    # --- Semantic Layer ---

    @app.get("/v1/semantic/portfolio-summary")
    def api_portfolio_summary(db: Session = Depends(get_db)) -> dict:
        return get_portfolio_stewardship_summary(db)

    @app.get("/v1/semantic/issuers/{issuer_id}/kpis")
    def api_issuer_kpis(issuer_id: str, db: Session = Depends(get_db)) -> dict:
        return get_issuer_kpis(db, issuer_id)

    # --- Ontology & Unified Company 360 ---

    @app.get("/v1/ontology/issuers")
    def api_list_issuers(
        scope: str = Query(default="all"),
        portfolio_id: str | None = Query(default=None),
        db: Session = Depends(get_db),
    ) -> list[dict]:
        return list_issuers(db, scope=scope, portfolio_id=portfolio_id)

    @app.get("/v1/ontology/value-chain-nodes")
    def api_list_vc_nodes(db: Session = Depends(get_db)) -> list[dict]:
        return list_value_chain_nodes(db)

    @app.post("/v1/ontology/shock-analysis")
    def api_shock_analysis(req: ShockAnalysisRequest, db: Session = Depends(get_db)) -> dict:
        try:
            return run_shock_analysis(
                db,
                origin_node_code=req.origin_node_code,
                max_hops=req.max_hops,
                include_unverified=req.include_unverified,
            )
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    @app.get("/v1/company360/{issuer_id}")
    def api_company_360(
        issuer_id: str,
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> dict:
        try:
            return build_company_360_dossier(db, principal, issuer_id)
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    # --- Context Layer (Chinese-Wall RLS) ---

    @app.post("/v1/context/search")
    def api_context_search(
        req: ContextSearchRequest,
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> list[dict]:
        return search_context_chunks(
            db, principal=principal, query=req.query, issuer_id=req.issuer_id, limit=req.limit
        )

    @app.get("/v1/context/chunks/{chunk_id}")
    def api_chunk_evidence(
        chunk_id: str,
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> dict:
        try:
            return get_chunk_evidence_trace(db, principal=principal, chunk_id=chunk_id)
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    # --- ProxyBeacon (Recommendation-Only) ---

    @app.get("/v1/proxy/meetings")
    def api_list_meetings(
        issuer_id: str | None = Query(default=None),
        fiscal_year: int | None = Query(default=None),
        db: Session = Depends(get_db),
    ) -> list[dict]:
        return list_proxy_meetings(db, issuer_id=issuer_id, fiscal_year=fiscal_year)

    @app.get("/v1/proxy/issuers/{issuer_id}/peer-benchmark")
    def api_peer_benchmark(issuer_id: str, db: Session = Depends(get_db)) -> dict:
        try:
            return get_peer_benchmark(db, issuer_id)
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    @app.post("/v1/proxy/meetings/{meeting_id}/extract-facts")
    def api_extract_meeting_facts(meeting_id: str, db: Session = Depends(get_db)) -> dict:
        try:
            return extract_meeting_facts_from_filings(db, meeting_id)
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    @app.post("/v1/proxy/meetings/{meeting_id}/research-pack")
    def api_agm_research_pack(
        meeting_id: str,
        stage: bool = Query(default=False),
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> dict:
        try:
            return generate_agm_research_pack(
                db, meeting_id=meeting_id, principal=principal, stage=stage
            )
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    @app.post("/v1/proxy/resolutions/{resolution_id}/simulate")
    def api_simulate_resolution(
        resolution_id: str,
        req: PolicyThresholdsRequest,
        db: Session = Depends(get_db),
    ) -> dict:
        try:
            return simulate_resolution_policy(db, resolution_id, thresholds=req.to_domain())
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    @app.post("/v1/proxy/simulate-portfolio")
    def api_simulate_portfolio(
        req: PortfolioSimulationRequest,
        db: Session = Depends(get_db),
    ) -> dict:
        return simulate_portfolio_policy(
            db, thresholds=req.to_domain(), fiscal_year=req.fiscal_year
        )

    @app.get("/v1/proxy/sec-lab/samples")
    def api_sec_lab_samples() -> dict:
        return get_sec_lab_samples()

    @app.post("/v1/proxy/sec-lab/analyze")
    def api_sec_lab_analyze(req: SecHtmlLabRequest) -> dict:
        return run_sec_html_lab(raw_html=req.raw_html, meeting_year=req.meeting_year)

    @app.post("/v1/proxy/sec-lab/ingest")
    def api_sec_lab_ingest(
        req: SecHtmlLabRequest,
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> dict:
        try:
            principal.require_human("ingest_sec_html_into_ballots")
            return ingest_sec_html_into_ballots(
                db,
                principal=principal,
                raw_html=req.raw_html,
                meeting_year=req.meeting_year,
                ticker=req.ticker,
            )
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    @app.get("/v1/proxy/policy-catalogue")
    def api_policy_catalogue() -> dict:
        return get_policy_catalogue_and_dsl()

    @app.post("/v1/proxy/voteforge/live-check")
    def api_voteforge_check(req: VoteForgeCheckRequest, db: Session = Depends(get_db)) -> dict:
        return run_voteforge_live_check(
            db,
            indicator=req.indicator,
            operator=req.operator,
            threshold=req.threshold,
            vote_rec=req.vote_rec,
        )

    @app.post("/v1/proxy/voteforge/save-policy")
    def api_voteforge_save_policy(
        req: SaveVoteForgePolicyRequest,
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> dict:
        try:
            principal.require_human("save_voteforge_policy")
            return save_voteforge_policy(
                db, principal=principal, policy_name=req.policy_name, rules=req.rules
            )
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    @app.post("/v1/proxy/mandates/assign")
    def api_assign_mandate_policy(
        req: AssignMandatePolicyRequest,
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> dict:
        try:
            principal.require_human("update_mandate_policy_assignment")
            return update_mandate_policy_assignment(
                db, principal=principal, mandate_id=req.mandate_id, policy_name=req.policy_name
            )
        except (StewardOSError, ValueError) as exc:
            if isinstance(exc, StewardOSError):
                raise _map_domain_error(exc) from exc
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/v1/proxy/resolutions/{resolution_id}/mandate-override")
    def api_mandate_override(
        resolution_id: str,
        req: MandateVoteOverrideRequest,
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> dict:
        try:
            principal.require_human("override_mandate_vote")
            return override_mandate_vote(
                db,
                principal=principal,
                resolution_id=resolution_id,
                mandate_id=req.mandate_id,
                direction=req.direction,
            )
        except (StewardOSError, ValueError) as exc:
            if isinstance(exc, StewardOSError):
                raise _map_domain_error(exc) from exc
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/v1/proxy/dsl/draft")
    def api_dsl_draft(req: DraftYamlRequest) -> dict:
        return draft_policy_yaml(req.instruction)

    @app.post("/v1/proxy/dsl/backtest")
    def api_dsl_backtest(req: BacktestYamlRequest, db: Session = Depends(get_db)) -> dict:
        return backtest_yaml_dsl(db, yaml_text=req.yaml_text, fiscal_year=req.fiscal_year)

    @app.post("/v1/proxy/dsl/publish")
    def api_dsl_publish(
        req: PublishPolicyDslRequest,
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> dict:
        try:
            principal.require_human("publish_policy_dsl")
            return publish_policy_dsl(
                db, principal=principal, version_tag=req.version_tag, yaml_text=req.yaml_text
            )
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    @app.get("/v1/proxy/shadow-audit")
    def api_shadow_audit(
        principal: Principal = Depends(get_principal), db: Session = Depends(get_db)
    ) -> dict:
        return get_shadow_and_audit_summary(db, principal=principal)

    @app.get("/v1/proxy/exports/{fmt}")
    def api_proxy_export(
        fmt: str,
        fiscal_year: int | None = Query(default=2026),
        db: Session = Depends(get_db),
    ) -> PlainTextResponse:
        content, media = export_proxy_bundle(db, fmt=fmt, fiscal_year=fiscal_year)
        return PlainTextResponse(content=content, media_type=media)

    @app.post("/v1/proxy/resolutions/{resolution_id}/evaluate")
    def api_eval_resolution(
        resolution_id: str,
        req: PolicyThresholdsRequest | None = None,
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> dict:
        try:
            principal.require_human("evaluate_resolution_policy")
            return evaluate_resolution_policy(
                db,
                resolution_id,
                principal=principal,
                thresholds=req.to_domain() if req else None,
            )
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    @app.post("/v1/kinetic/recommendations/{recommendation_id}/override")
    def api_request_override(
        recommendation_id: str,
        req: OverrideRecommendationRequest,
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> dict:
        try:
            return request_recommendation_override(
                db,
                principal=principal,
                recommendation_id=recommendation_id,
                proposed_direction=req.proposed_direction,
                rationale=req.rationale,
                cited_chunk_ids=req.cited_chunk_ids,
            )
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    @app.post("/v1/kinetic/recommendations/{recommendation_id}/approve")
    def api_approve_recommendation(
        recommendation_id: str,
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> dict:
        try:
            return approve_vote_recommendation(
                db, principal=principal, recommendation_id=recommendation_id
            )
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    # --- Engagement Lifecycle ---

    @app.get("/v1/engagements/target-selection")
    def api_target_selection(
        only_unengaged: bool = Query(default=False),
        sector: str | None = Query(default=None),
        min_score: float = Query(default=0.0, ge=0.0, le=100.0),
        db: Session = Depends(get_db),
    ) -> list[dict]:
        return select_target_companies(
            db, only_unengaged=only_unengaged, sector=sector, min_score=min_score
        )

    @app.get("/v1/engagements")
    def api_list_engagements(
        issuer_id: str | None = Query(default=None), db: Session = Depends(get_db)
    ) -> list[dict]:
        return list_engagements(db, issuer_id=issuer_id)

    @app.post("/v1/engagements/universes/preview")
    def api_preview_universe(req: UniverseRulesRequest, db: Session = Depends(get_db)) -> dict:
        return evaluate_universe_rules(db, req.model_dump())

    @app.get("/v1/engagements/universes")
    def api_list_universes(db: Session = Depends(get_db)) -> list[dict]:
        return list_saved_universes(db)

    @app.post("/v1/engagements/universes")
    def api_save_universe(
        req: SaveUniverseRequest,
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> dict:
        return save_thematic_universe(
            db, principal=principal, name=req.name, description=req.description, rules=req.rules.model_dump()
        )

    @app.post("/v1/engagements/universes/merge")
    def api_merge_universes(req: MergeUniversesRequest, db: Session = Depends(get_db)) -> dict:
        try:
            return merge_saved_universes(
                db, universe_ids=req.universe_ids, mode=req.mode, portfolios=req.portfolios
            )
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    @app.post("/v1/engagements/{issuer_id}/gap-briefing")
    def api_gap_briefing(
        issuer_id: str,
        stage_briefing: bool = Query(default=False),
        stage_outreach: bool = Query(default=False),
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> dict:
        try:
            return generate_gap_driven_briefing_and_outreach(
                db,
                principal=principal,
                issuer_id=issuer_id,
                stage_briefing=stage_briefing,
                stage_outreach=stage_outreach,
            )
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    @app.post("/v1/kinetic/engagements")
    def api_create_engagement(
        req: CreateEngagementRequest,
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> dict:
        try:
            return create_engagement(
                db,
                principal=principal,
                issuer_id=req.issuer_id,
                theme=req.theme,
                objective=req.objective,
                priority_tier=req.priority_tier,
            )
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    @app.post("/v1/kinetic/engagements/{engagement_id}/interactions")
    def api_log_interaction(
        engagement_id: str,
        req: LogInteractionRequest,
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> dict:
        try:
            return log_engagement_interaction(
                db,
                principal=principal,
                engagement_id=engagement_id,
                interaction_type=req.interaction_type,
                counterparties=req.counterparties,
                summary=req.summary,
                auto_extract_commitments=req.auto_extract_commitments,
            )
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    @app.post("/v1/staged-actions/doc-extraction/{engagement_id}")
    def api_stage_doc_extraction(
        engagement_id: str,
        req: StageDocExtractionRequest,
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> dict:
        try:
            return stage_call_documentation_extraction(
                db,
                principal=principal,
                engagement_id=engagement_id,
                interaction_type=req.interaction_type,
                counterparties=req.counterparties,
                raw_notes=req.raw_notes,
                audience_scope=req.audience_scope,
            )
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    @app.post("/v1/kinetic/engagements/{engagement_id}/advance")
    def api_advance_engagement(
        engagement_id: str,
        req: AdvanceEngagementRequest,
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> dict:
        try:
            return advance_engagement_stage(
                db,
                principal=principal,
                engagement_id=engagement_id,
                target_stage=req.target_stage,
                note=req.note,
            )
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    @app.post("/v1/staged-actions/engagement-briefing/{issuer_id}")
    def api_stage_eng_briefing(
        issuer_id: str,
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> dict:
        try:
            return stage_engagement_prep_briefing(db, principal=principal, issuer_id=issuer_id)
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    @app.post("/v1/staged-actions/outreach-draft")
    def api_stage_outreach(
        req: OutreachDraftRequest,
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> dict:
        try:
            return stage_outreach_draft(
                db,
                principal=principal,
                issuer_id=req.issuer_id,
                interaction_type=req.interaction_type,
                topic=req.topic,
                audience_scope=req.audience_scope,
            )
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    # --- Staged Actions & Immutable Audit Spine ---

    @app.get("/v1/staged-actions")
    def api_list_staged(
        status: str | None = Query(default=None),
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> list[dict]:
        return list_staged_actions(db, principal=principal, status=status)

    @app.post("/v1/staged-actions")
    def api_create_staged(
        req: StageActionRequest,
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> dict:
        try:
            return stage_action(
                db,
                principal=principal,
                action_type=req.action_type,
                issuer_id=req.issuer_id,
                audience_scope=req.audience_scope,
                payload=req.payload,
                cited_chunk_ids=req.cited_chunk_ids,
            )
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    @app.post("/v1/kinetic/staged-actions/{action_id}/review")
    def api_review_staged(
        action_id: str,
        req: ReviewStagedActionRequest,
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> dict:
        try:
            return review_staged_action(
                db,
                principal=principal,
                action_id=action_id,
                decision=req.decision,
                comment=req.comment,
            )
        except StewardOSError as exc:
            raise _map_domain_error(exc) from exc

    @app.get("/v1/audit-log")
    def api_audit_log(
        limit: int = Query(default=50, ge=1, le=200),
        principal: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> list[dict]:
        return list_audit_logs(db, principal=principal, limit=limit)

    return app


app = create_app()
