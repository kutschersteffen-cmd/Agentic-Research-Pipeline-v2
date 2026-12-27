"""What SEC EDGAR has about a company, asked live: its filings and its figures (spec sec-company-data)."""

from __future__ import annotations

from datetime import date
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from arp.api.deps import get_edgar_source, get_xbrl_source
from arp.db import company_view as view
from arp.db import models as m
from arp.db.session import transaction
from arp.domains.data_hub import public as data_hub
from arp.ingestion.edgar import EdgarDocumentSource, SecFiling
from arp.ingestion.xbrl import XbrlFactSource
from arp.platform.sec_client import UNREACHABLE, SecRefused

router = APIRouter(prefix="/api/companies/{ref}/sec", tags=["companies"])


class SecFilings(BaseModel):
    cik: str
    truncated: bool  # older filings exist that were not looked through
    filings: list[SecFiling]


class SecFigures(BaseModel):
    cik: str
    figures: list[data_hub.SecFigure]


def company_cik(ref: str) -> str:
    with transaction() as s:
        company_id = view.resolve_ref(s, ref)
        if company_id is None:
            raise HTTPException(404, "Company not found")
        cik = next((i.value for i in view.identifiers_of(s, company_id) if i.scheme == m.IdScheme.CIK and i.valid_to is None), None)
        name = s.get(m.Company, company_id).name
    if cik is None:
        raise HTTPException(422, f"No SEC number (CIK) for {name}")
    return cik


def sec_failure(exc: httpx.HTTPError) -> HTTPException:
    return HTTPException(502, str(exc)) if isinstance(exc, SecRefused) else HTTPException(503, UNREACHABLE)


@router.get("/filings")
async def get_sec_filings(
    cik: Annotated[str, Depends(company_cik)], source: Annotated[EdgarDocumentSource, Depends(get_edgar_source)],
    form: Annotated[list[str], Query()] = [],  # noqa: B006 - FastAPI copies the default
    item: Annotated[list[str], Query()] = [],  # noqa: B006
    filed_from: date | None = None, filed_to: date | None = None, limit: int = Query(50, ge=1, le=200),
) -> SecFilings:
    """The company's filings, newest first, by form (exactly as SEC names it), day of filing and 8-K item."""
    try:
        found = await source.search_filings(
            cik, tuple(form), filed_from=filed_from and filed_from.isoformat(), filed_to=filed_to and filed_to.isoformat(),
            items=tuple(item), limit=limit)
    except httpx.HTTPError as exc:
        raise sec_failure(exc) from None
    return SecFilings(cik=cik, truncated=found.truncated, filings=found.filings)


@router.get("/figures")
async def get_sec_figures(
    cik: Annotated[str, Depends(company_cik)], source: Annotated[XbrlFactSource, Depends(get_xbrl_source)],
    metric: Annotated[list[data_hub.SecMetric], Query()] = [],  # noqa: B006 - FastAPI copies the default
    year: Annotated[list[int], Query()] = [],  # noqa: B006
    period: data_hub.SecPeriod = "annual",
) -> SecFigures:
    """The company's key figures from its reports, in the reported currency, newest period first; an empty one says why."""
    try:
        facts = await source.fetch_company_facts(cik)
    except httpx.HTTPError as exc:
        raise sec_failure(exc) from None
    return SecFigures(cik=cik, figures=data_hub.sec_figures(facts, metric or data_hub.SEC_METRICS, years=year or None, period=period) if facts else [])
