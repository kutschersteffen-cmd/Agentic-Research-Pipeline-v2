"""Theme Lab universe sources and authoritative source discovery API."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from arp.api.deps import get_llm_client, get_portfolio_store, settings_dep
from arp.config import Settings
from arp.domains.rd_lab import public as rd_lab
from arp.domains.rd_lab.public import (
    CascadeCompany,
    UniverseSourcesResponse,
    UnknownUniverseSource,
    collect_universe_sources,
    universe_source_companies,
)
from arp.research.taxonomy_sources.discovery import discover_authority_sources, rank_authority_sources
from arp.runtime.schedulers import get_web_search_client
from arp.schemas.taxonomy_sources import SourceCandidate
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore

router = APIRouter(prefix="/api/rd-lab", tags=["rd-lab"])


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
    """The companies of one source from `/universe-sources`."""
    try:
        return universe_source_companies(portfolio_store, settings.runs_dir / "_universes", source_id)
    except UnknownUniverseSource as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None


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
    "rd_lab",
    "router",
]
