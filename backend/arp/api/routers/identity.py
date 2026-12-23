from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from arp.api.auth import Principal, current_user
from arp.api.deps import Limit, Offset, get_edgar_source, get_run_store, settings_dep
from arp.api.run_scheduling import schedule_job
from arp.api.saved_universe import load_saved_universe
from arp.config import Settings
from arp.db.runs import RunStore
from arp.discovery.identity_pipeline import create_identity_run, enriched_universe
from arp.discovery.site_finder import WebSearchClient
from arp.ingestion.edgar import EdgarDocumentSource
from arp.llm.factory import batch_settings
from arp.runtime.schedulers import get_web_search_client
from arp.schemas.common import CompanyRef

router = APIRouter(prefix="/api/identity", tags=["identity"])


class IdentityRunRequest(BaseModel):
    batch: bool = Field(default=False, description="Run through the Message Batches API: 50% cheaper, slower.")
    companies: list[CompanyRef] | None = None
    universe_path: str | None = None


@router.post("/runs")
def start_identity_run(
    req: IdentityRunRequest,
    settings: Settings = Depends(settings_dep),
    run_store: RunStore = Depends(get_run_store),
    edgar: EdgarDocumentSource = Depends(get_edgar_source),
    search_client: WebSearchClient = Depends(get_web_search_client),
    principal: Principal = Depends(current_user),
) -> dict:
    """Resolves real-world identity (website/CIK) for a list of company
    names -- a separate enrichment run from document discovery. See
    arp/discovery/identity_pipeline.py's docstring for why this is kept
    separate: the LLM cost of resolving a company is paid once, ever, not
    once per discovery run. Feed the result of GET .../enriched-universe
    into the *existing* POST /api/discovery/runs as an ordinary universe.
    """
    settings = batch_settings(settings, req.batch)
    companies = req.companies or (load_saved_universe(req.universe_path, settings) if req.universe_path else None)
    if not companies:
        raise HTTPException(400, "Provide either `companies` or `universe_path`.")

    def _create() -> str:
        return create_identity_run(companies, run_store)

    run_id = schedule_job("identity_run", create_fn=_create, settings=settings, run_store=run_store, started_by=principal)
    return {"run_id": run_id, "company_count": len(companies)}


@router.get("/runs/{run_id}/results")
def get_identity_results(
    run_id: str, offset: Offset = 0, limit: Limit = 200, run_store: RunStore = Depends(get_run_store)
) -> dict:
    total, rows = run_store.read_results_page(run_id, offset, limit)
    return {"total": total, "results": rows}


@router.get("/runs/{run_id}/enriched-universe")
def get_enriched_universe(run_id: str, run_store: RunStore = Depends(get_run_store)) -> dict:
    """The point of this run type: a normal company universe (website/cik
    filled in), merging resolved-and-clean companies with anything a human
    approved/edited in the review queue. Feed straight into
    POST /api/discovery/runs as `companies`."""
    manifest = run_store.load_manifest(run_id)
    if manifest is None or manifest.run_type != "identity":
        raise HTTPException(404, "Run not found")
    companies = enriched_universe(run_store, run_id)
    return {"companies": [c.model_dump(mode="json") for c in companies]}
