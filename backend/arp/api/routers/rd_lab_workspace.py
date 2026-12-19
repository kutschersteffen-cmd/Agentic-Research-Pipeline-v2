"""Theme Lab workspace persistence & authoritative source discovery API (Slice 2: AC-1, AC-21, AC-27)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from arp.api.auth import Principal, current_user
from arp.api.deps import get_llm_client, get_portfolio_store, settings_dep
from arp.config import Settings
from arp.db.session import require_dsn
from arp.domains.rd_lab import public as rd_lab
from arp.domains.rd_lab.public import (
    PreFilterCascadeRequest,
    PreFilterCascadeResult,
    PreFlightRequest,
    PreFlightSummary,
    ThemeWorkspace,
    ThemeWorkspaceStore,
    ThemeWorkspaceUpdate,
    UniverseSourcesResponse,
    WorkspaceConflictError,
    collect_universe_sources,
    evaluate_prefilter_cascade,
    evaluate_preflight,
)
from arp.research.taxonomy_sources.discovery import discover_authority_sources, rank_authority_sources
from arp.runtime.schedulers import get_web_search_client
from arp.schemas.taxonomy_sources import SourceCandidate
from arp.storage.portfolio_store import PortfolioStore

router = APIRouter(prefix="/api/rd-lab", tags=["rd-lab"])


def get_workspace_store(settings: Settings = Depends(settings_dep)) -> ThemeWorkspaceStore:
    return ThemeWorkspaceStore.from_dsn(require_dsn(settings))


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
    portfolio_store: PortfolioStore = Depends(get_portfolio_store),
) -> UniverseSourcesResponse:
    return collect_universe_sources(
        portfolio_store.list_holders(),
        portfolio_store.list_portfolios(),
        settings.runs_dir / "_universes",
    )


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
) -> ThemeWorkspace:
    try:
        return store.save(taxonomy_id, body, updated_by=user.user_id)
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
    return evaluate_prefilter_cascade(workspace, body)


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


__all__ = ["AuthorityDiscoverRequest", "AuthorityDiscoverResponse", "get_workspace_store", "rd_lab", "router"]
