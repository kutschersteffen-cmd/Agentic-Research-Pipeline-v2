"""The Portfolios workspace (spec portfolios-workspace): positions with facts, figures per portfolio, name and labels of
a portfolio, saved documents and file exports. `authorize` (arp/api/main.py) lets viewers read and analysts write; every
figure also needs the grant `holdings_reader`."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response

from arp.api.auth import require_holdings_reader
from arp.api.deps import settings_dep
from arp.api.routers.stewardship_voting_dashboards import export_file
from arp.config import Settings
from arp.db.session import require_dsn
from arp.domains.data_hub.public import portfolio_documents, portfolio_facts, portfolio_labels, portfolio_summary
from arp.schemas.portfolio import Portfolio

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])
DocumentId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


@router.get("/positions", response_model=portfolio_facts.PortfolioPositions, dependencies=[Depends(require_holdings_reader)])
def positions(portfolio_id: str, settings: Settings = Depends(settings_dep)) -> portfolio_facts.PortfolioPositions:
    """One row per held company with its facts, for one portfolio or for `all`."""
    return portfolio_facts.portfolio_positions(require_dsn(settings), portfolio_id)


@router.get("/summary", response_model=list[portfolio_summary.PortfolioSummary], dependencies=[Depends(require_holdings_reader)])
def summary(settings: Settings = Depends(settings_dep)) -> list[portfolio_summary.PortfolioSummary]:
    return portfolio_summary.portfolio_summaries(require_dsn(settings))


@router.get(
    "/emissions-history", response_model=list[portfolio_summary.EmissionsHistory], dependencies=[Depends(require_holdings_reader)]
)
def emissions_history(portfolio_id: str, settings: Settings = Depends(settings_dep)) -> list[portfolio_summary.EmissionsHistory]:
    """Financed emissions (Scope 1 + 2) per month: one series, or one per portfolio for `all`."""
    return portfolio_summary.emissions_history(require_dsn(settings), portfolio_id)


@router.patch("/portfolios/{portfolio_id}", response_model=Portfolio)
def patch_portfolio(
    portfolio_id: str, patch: portfolio_labels.PortfolioPatch, settings: Settings = Depends(settings_dep)
) -> Portfolio:
    return portfolio_labels.patch_portfolio(require_dsn(settings), portfolio_id, patch)


@router.get("/workspace/{kind}", response_model=list[portfolio_documents.Document])
def list_documents(kind: portfolio_documents.Kind, settings: Settings = Depends(settings_dep)) -> list[dict]:
    return portfolio_documents.saved_documents(require_dsn(settings), kind)


@router.put("/workspace/{kind}/{document_id}", response_model=portfolio_documents.Document)
def put_document(
    kind: portfolio_documents.Kind, document_id: DocumentId, body: portfolio_documents.DocumentIn,
    settings: Settings = Depends(settings_dep),
) -> dict:  # fmt: skip
    try:
        return portfolio_documents.save_document(require_dsn(settings), kind, document_id, body)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.delete("/workspace/{kind}/{document_id}", status_code=204)
def delete_document(kind: portfolio_documents.Kind, document_id: DocumentId, settings: Settings = Depends(settings_dep)) -> Response:
    if not portfolio_documents.delete_document(require_dsn(settings), kind, document_id):
        raise HTTPException(404, "No such document")
    return Response(status_code=204)


@router.post("/export/{fmt}", dependencies=[Depends(require_holdings_reader)])
async def export(fmt: Literal["xlsx", "pptx", "pdf"], request: Request) -> Response:
    """Widgets as a file; the body and its limits are those of the voting dashboards."""
    return await export_file(fmt, request)
