from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from arp.api.auth import Principal, require_role
from arp.api.deps import get_document_content_store, get_run_store, settings_dep
from arp.config import Settings
from arp.db import company_view as view
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.domains.argus import company_gaps
from arp.llm.factory import build_llm_client, build_verifier_llm_client
from arp.storage.document_store import DocumentContentStore

router = APIRouter(prefix="/api/companies/{ref}/gaps", tags=["companies"])


def _company_id(ref: str) -> UUID:
    with transaction() as s:
        company_id = view.resolve_ref(s, ref)
    if company_id is None:
        raise HTTPException(404, "Company not found")
    return company_id


class ExtractRequest(BaseModel):
    gaps: list[company_gaps.GapId] = Field(min_length=1)


class ExtractStarted(BaseModel):
    runs: dict[company_gaps.GapId, str]


@router.get("")
def get_company_gaps(ref: str, settings: Settings = Depends(settings_dep)) -> company_gaps.CompanyGaps:
    """The values an extraction could fill, with the state of each, and the report it would read."""
    return company_gaps.read(_company_id(ref), settings)


@router.post("/extract", status_code=202)
def extract_company_gaps(
    ref: str, req: ExtractRequest, settings: Settings = Depends(settings_dep), run_store: RunStore = Depends(get_run_store),
    content_store: DocumentContentStore = Depends(get_document_content_store), principal: Principal = Depends(require_role("analyst")),
) -> ExtractStarted:
    """Starts one run per gap (the company profile and revenue by segment share one) on the company's newest annual report. All values it finds wait for review."""
    company_id = _company_id(ref)
    try:
        with company_gaps.one_at_a_time(company_id, settings):
            extraction = company_gaps.prepare(company_id, list(dict.fromkeys(req.gaps)), settings)
            build_llm_client(settings), build_verifier_llm_client(settings)  # a missing key answers 503 before any run exists
            return ExtractStarted(runs=company_gaps.start(extraction, settings, run_store, content_store, (principal.user_id, principal.name)))
    except company_gaps.GapConflict as exc:
        raise HTTPException(409, str(exc)) from exc
