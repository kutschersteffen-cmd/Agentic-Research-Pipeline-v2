"""Theme Lab workspace persistence & authoritative source discovery API (Slice 2: AC-1, AC-21, AC-27)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError

from arp.api.auth import Principal, current_user, require_holdings_reader, require_role
from arp.api.deps import get_llm_client, get_portfolio_store, get_run_store, get_taxonomy_store, settings_dep
from arp.config import Settings
from arp.db.observations import applies_facts
from arp.db.runs import RunStore
from arp.db.session import require_dsn
from arp.domains.rd_lab import public as rd_lab
from arp.domains.rd_lab.public import (
    CascadeCompany,
    ForkDraftRequest,
    GovernanceError,
    OverrideRequest,
    PortfolioConcentrationRequest,
    PortfolioConcentrationResult,
    PortfolioHolding,
    PreFilterCascadeRequest,
    PreFilterCascadeResult,
    PreFlightRequest,
    PreFlightSummary,
    RatifyWorkspaceRequest,
    RedactedExportRequest,
    RedactedExportResult,
    StewardshipCohortRequest,
    StewardshipCohortResult,
    SubmitReviewRequest,
    ThemeCompanyExposure,
    ThemeWorkspace,
    ThemeWorkspaceStore,
    ThemeWorkspaceUpdate,
    UniverseSourcesResponse,
    UnknownUniverseSource,
    WorkspaceConflictError,
    back_to_draft,
    build_redacted_export,
    build_stewardship_cohort,
    collect_universe_sources,
    compute_portfolio_concentration,
    evaluate_prefilter_cascade,
    evaluate_preflight,
    fork_draft,
    ratify_workspace,
    record_override,
    snapshot_repo_for,
    submit_for_review,
    universe_source_companies,
)
from arp.portfolio import aggregation
from arp.research.company_exposure import load_run_exposure
from arp.research.taxonomy_sources.discovery import discover_authority_sources, rank_authority_sources
from arp.runtime.schedulers import get_web_search_client
from arp.schemas.common import JobStatus, RunManifest
from arp.schemas.issuer import issuer_key
from arp.schemas.taxonomy_sources import SourceCandidate
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore, portfolio_directories
from arp.storage.taxonomy_store import TaxonomyStore

router = APIRouter(prefix="/api/rd-lab", tags=["rd-lab"])


def get_workspace_store(settings: Settings = Depends(settings_dep)) -> ThemeWorkspaceStore:
    return ThemeWorkspaceStore.from_dsn(require_dsn(settings))


def get_snapshot_repo(settings: Settings = Depends(settings_dep)):
    return snapshot_repo_for(require_dsn(settings))


class AuthorityDiscoverRequest(BaseModel):
    theme_name: str = Field(min_length=1, max_length=200)
    max_candidates: int = Field(default=10, ge=1, le=25)
    rank: bool = False


class AuthorityDiscoverResponse(BaseModel):
    candidates: list[SourceCandidate]
    ranked: bool = False


@router.get("/universe-sources", response_model=UniverseSourcesResponse)
def list_universe_sources(
    settings: Settings = Depends(settings_dep),
    portfolio_store: PostgresPortfolioStore = Depends(get_portfolio_store),
) -> UniverseSourcesResponse:
    return collect_universe_sources(
        portfolio_store.list_holders(),
        portfolio_store.list_portfolios(),
        settings.runs_dir / "_universes",
    )


@router.get("/universe-sources/{source_id}/companies", response_model=list[CascadeCompany])
def list_universe_source_companies(
    source_id: str,
    settings: Settings = Depends(settings_dep),
    portfolio_store: PostgresPortfolioStore = Depends(get_portfolio_store),
) -> list[CascadeCompany]:
    """The companies of one source from `/universe-sources`: the list `prefilter-cascade` and `preflight` take."""
    try:
        return universe_source_companies(portfolio_store, settings.runs_dir / "_universes", source_id)
    except UnknownUniverseSource as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None


@router.get("/workspaces/{taxonomy_id}", response_model=ThemeWorkspace)
def get_workspace(
    taxonomy_id: str,
    store: ThemeWorkspaceStore = Depends(get_workspace_store),
) -> ThemeWorkspace:
    return store.get(taxonomy_id)


@router.put("/workspaces/{taxonomy_id}", response_model=ThemeWorkspace)
def put_workspace(
    taxonomy_id: str,
    body: ThemeWorkspaceUpdate,
    user: Principal = Depends(current_user),
    store: ThemeWorkspaceStore = Depends(get_workspace_store),
    taxonomies: TaxonomyStore = Depends(get_taxonomy_store),
) -> ThemeWorkspace:
    # The audit log, the MNPI documents, the review stamps, the lifecycle state and the version belong to the
    # governance routes: a draft save keeps what is stored instead of taking them from the body, so one save
    # cannot skip the four-eyes sign-off. A ratified workspace is frozen until it is forked. The version is the
    # higher of the stored one (a fork raises it) and the theme's latest version. A save of an in-review workspace
    # sends it back to draft: it has to be submitted again, so the approver ratifies what was submitted.
    stored = store.get(taxonomy_id)
    if stored.lifecycle_state == "ratified":
        raise HTTPException(
            status_code=409,
            detail=f"Workspace {taxonomy_id} v{stored.taxonomy_version} is ratified; fork a new draft before editing.",
        )
    kept = {
        k: getattr(stored, k)
        for k in ("override_log", "mnpi_doc_ids", "submitted_by", "ratified_by", "ratified_at", "lifecycle_state", "submitted_ratings")
    }
    kept.update(back_to_draft(stored))
    theme = taxonomies.get(taxonomy_id)
    kept["taxonomy_version"] = max(stored.taxonomy_version, theme.version if theme else 1)
    try:
        return store.save(taxonomy_id, body.model_copy(update=kept), updated_by=user.user_id)
    except WorkspaceConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None


@router.post("/workspaces/{taxonomy_id}/preflight", response_model=PreFlightSummary)
def preflight_workspace(
    taxonomy_id: str,
    body: PreFlightRequest,
    store: ThemeWorkspaceStore = Depends(get_workspace_store),
) -> PreFlightSummary:
    workspace = store.get(taxonomy_id)
    return evaluate_preflight(workspace, body)


@router.post("/workspaces/{taxonomy_id}/prefilter-cascade", response_model=PreFilterCascadeResult)
def prefilter_cascade_workspace(
    taxonomy_id: str,
    body: PreFilterCascadeRequest,
    store: ThemeWorkspaceStore = Depends(get_workspace_store),
) -> PreFilterCascadeResult:
    workspace = store.get(taxonomy_id)
    try:
        return evaluate_prefilter_cascade(workspace, body)
    except ValidationError:
        raise HTTPException(
            status_code=422,
            detail="A stored data rule has an old shape: open the theme in Theme Lab, Save draft, then run the pre-filter again.",
        ) from None


@router.post("/workspaces/{taxonomy_id}/override", response_model=ThemeWorkspace)
def override_workspace(
    taxonomy_id: str,
    body: OverrideRequest,
    user: Principal = Depends(require_role("analyst")),
    store: ThemeWorkspaceStore = Depends(get_workspace_store),
) -> ThemeWorkspace:
    try:
        return record_override(store, taxonomy_id, body, actor=user.user_id)
    except WorkspaceConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except GovernanceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None


@router.post("/workspaces/{taxonomy_id}/submit", response_model=ThemeWorkspace)
def submit_workspace(
    taxonomy_id: str,
    body: SubmitReviewRequest,
    user: Principal = Depends(current_user),
    store: ThemeWorkspaceStore = Depends(get_workspace_store),
) -> ThemeWorkspace:
    if ":v" in taxonomy_id:  # the Theme Builder's ratings of one version: its own submit stores the list that gets approved
        raise HTTPException(status_code=409, detail="Submit these ratings in Theme Lab, step Results.")
    try:
        return submit_for_review(store, taxonomy_id, body, actor=user.user_id)
    except WorkspaceConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except GovernanceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None


@router.post("/workspaces/{taxonomy_id}/ratify", response_model=ThemeWorkspace)
def ratify_workspace_endpoint(
    taxonomy_id: str,
    body: RatifyWorkspaceRequest,
    user: Principal = Depends(require_role("approver")),
    store: ThemeWorkspaceStore = Depends(get_workspace_store),
    snapshots=Depends(get_snapshot_repo),
) -> ThemeWorkspace:
    try:
        return ratify_workspace(store, snapshots, taxonomy_id, body, approver_id=user.user_id, approves_own=user.approves_own)
    except WorkspaceConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except GovernanceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None


@router.post("/workspaces/{taxonomy_id}/fork", response_model=ThemeWorkspace)
def fork_workspace_endpoint(
    taxonomy_id: str,
    body: ForkDraftRequest,
    user: Principal = Depends(current_user),
    store: ThemeWorkspaceStore = Depends(get_workspace_store),
) -> ThemeWorkspace:
    try:
        return fork_draft(store, taxonomy_id, body, actor=user.user_id)
    except WorkspaceConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except GovernanceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None


@router.post("/workspaces/{taxonomy_id}/export", response_model=RedactedExportResult)
def export_workspace_endpoint(
    taxonomy_id: str,
    body: RedactedExportRequest,
    store: ThemeWorkspaceStore = Depends(get_workspace_store),
) -> RedactedExportResult:
    return build_redacted_export(store.get(taxonomy_id), body)


@router.post("/workspaces/{taxonomy_id}/stewardship-cohort", response_model=StewardshipCohortResult)
def stewardship_cohort_endpoint(
    taxonomy_id: str,
    body: StewardshipCohortRequest,
    store: ThemeWorkspaceStore = Depends(get_workspace_store),
) -> StewardshipCohortResult:
    return build_stewardship_cohort(store.get(taxonomy_id), body)


@router.post("/portfolio-concentration", response_model=PortfolioConcentrationResult)
def portfolio_concentration_endpoint(
    body: PortfolioConcentrationRequest,
) -> PortfolioConcentrationResult:
    return compute_portfolio_concentration(body)


class PortfolioThemeInputs(BaseModel):
    """A portfolio's held companies (weights of its newest snapshot) and what the newest finished theme runs say about them."""

    portfolio_name: str
    as_of: str
    holdings: list[PortfolioHolding]
    exposures: list[ThemeCompanyExposure]


@router.get("/portfolio-concentration/{portfolio_id}", response_model=PortfolioThemeInputs, dependencies=[Depends(require_holdings_reader)])
def portfolio_theme_inputs(
    portfolio_id: str,
    portfolios: PostgresPortfolioStore = Depends(get_portfolio_store),
    taxonomies: TaxonomyStore = Depends(get_taxonomy_store),
    run_store: RunStore = Depends(get_run_store),
    settings: Settings = Depends(settings_dep),
) -> PortfolioThemeInputs:
    portfolio = portfolios.get_portfolio(portfolio_id)
    if portfolio is None:
        raise HTTPException(404, f"Unknown portfolio_id: {portfolio_id}")
    dates = portfolios.list_snapshot_dates(portfolio_id)
    held = portfolios.load_holdings_as_of(dates[-1], [portfolio_id]) if dates else []
    if not held:
        raise HTTPException(404, "No holdings for that portfolio.")
    securities, companies = portfolio_directories(portfolios)
    grouped = aggregation.aggregate(
        held, securities, companies, group_by="company_id", metric="market_value_sum", as_of=dates[-1], portfolio_filter=[portfolio_id]
    ).rows
    total = sum(r.market_value_eur or 0 for r in grouped) or 1.0
    holdings = [
        PortfolioHolding(
            company_id=r.group_value, name=companies[r.group_value].name if r.group_value in companies else "Not matched to a company",
            weight_pct=round(100 * (r.market_value_eur or 0) / total, 4),
        )
        for r in grouped
    ]
    names_held = {h.company_id for h in holdings}
    key_of = {issuer_key(companies[h.company_id])[0]: h.company_id for h in holdings if h.company_id in companies}
    names = {t.taxonomy_id: t.name for t in taxonomies.list_all()}
    newest: dict[str, RunManifest] = {}
    for run in run_store.list_runs("theme"):  # newest first: the first finished run of a taxonomy is its newest
        if run.status in (JobStatus.COMPLETED, JobStatus.PARTIALLY_COMPLETED) and applies_facts(run.params):  # a trial run does not stand for a theme
            newest.setdefault(str(run.params.get("taxonomy_id")), run)
    exposures = []
    for taxonomy_id, run in newest.items():
        _, rows = load_run_exposure(settings, run_store, run.run_id)
        refs = {c.company_id: c for c in run_store.load_companies(run.run_id) or []}
        for row in rows:
            ref = refs.get(row["company_id"])  # the same company id, else the same issuer (LEI or registry id)
            held_id = row["company_id"] if row["company_id"] in names_held else key_of.get(issuer_key(ref)[0]) if ref else None
            if held_id is not None and row["tier"] != "out":
                exposures.append(ThemeCompanyExposure(
                    theme_id=taxonomy_id, theme_name=names.get(taxonomy_id, taxonomy_id), company_id=held_id,
                    exposure_pct=None if row["share"] is None else round(100 * row["share"], 4),
                    status="verified" if row["share"] is not None else "not_disclosed",
                ))
    return PortfolioThemeInputs(portfolio_name=portfolio.name, as_of=dates[-1], holdings=holdings, exposures=exposures)


@router.post("/authority-sources/discover", response_model=AuthorityDiscoverResponse)
async def discover_sources(
    body: AuthorityDiscoverRequest,
    search_client=Depends(get_web_search_client),
) -> AuthorityDiscoverResponse:
    candidates = await discover_authority_sources(
        body.theme_name.strip(),
        search_client,
        max_candidates=body.max_candidates,
    )
    ranked = False
    if body.rank and candidates:
        llm = get_llm_client()
        candidates, _usage = await rank_authority_sources(body.theme_name.strip(), candidates, llm)
        ranked = True
    return AuthorityDiscoverResponse(candidates=candidates, ranked=ranked)


__all__ = [
    "AuthorityDiscoverRequest",
    "AuthorityDiscoverResponse",
    "get_snapshot_repo",
    "get_workspace_store",
    "rd_lab",
    "router",
]
