"""What SEC EDGAR has about a company, asked live: its filings and its figures (spec sec-company-data)."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from arp.api.deps import get_edgar_source, get_xbrl_source
from arp.config import get_settings
from arp.db import company_view as view
from arp.db import models as m
from arp.db.session import require_dsn, transaction
from arp.domains.data_hub import public as data_hub
from arp.ingestion.edgar import EdgarDocumentSource, SecFiling
from arp.ingestion.xbrl import XbrlFactSource
from arp.platform.sec_client import UNREACHABLE, SecRefused

router = APIRouter(prefix="/api/companies/{ref}/sec", tags=["companies"])


class SecFilings(BaseModel):
    cik: str
    truncated: bool  # older filings exist that were not looked through
    stored_on: date | None = None  # set when SEC did not answer and these are the filings ARP keeps, as of that day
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
        kept = data_hub.sec_library.filings(require_dsn(get_settings()), cik)
        if kept is None or not kept.can_answer(form, filed_to):
            raise sec_failure(exc) from None
        matching = [f for f in kept.filings if (not form or f.form in form) and (not item or set(item) & set(f.items.split(",")))
                    and (not filed_from or f.filed_at >= filed_from.isoformat()) and (not filed_to or f.filed_at <= filed_to.isoformat())]
        return SecFilings(cik=cik, truncated=True, filings=matching[:limit], stored_on=kept.as_of)
    return SecFilings(cik=cik, truncated=found.truncated, filings=found.filings)


class SecStoredFiling(SecFiling):
    kind: data_hub.SecFilingKind


class SecStoredFilings(BaseModel):
    cik: str
    as_of: date | None = None  # None: no list is stored
    since: date | None = None
    filings: list[SecStoredFiling] = []
    vote_on_pay: data_hub.SecVoteOnPay | None = None


@router.get("/filings/stored")
def get_sec_filings_stored(cik: Annotated[str, Depends(company_cik)]) -> SecStoredFilings:
    """The filings ARP keeps for the company, newest first, each with its kind, and the shareholders' last vote on executive pay. SEC is
    not asked."""
    kept = data_hub.sec_library.filings(require_dsn(get_settings()), cik)
    if kept is None:
        return SecStoredFilings(cik=cik)
    return SecStoredFilings(cik=cik, as_of=kept.as_of, since=kept.since, vote_on_pay=kept.vote_on_pay, filings=[
        SecStoredFiling(**f.model_dump(), kind=data_hub.sec_library.kind_of(f.form)) for f in kept.filings])


class SecReportSection(BaseModel):
    name: data_hub.SecSectionName
    status: Literal["found", "elsewhere", "not_found"]  # elsewhere: the filing only names the place, and `text` says which
    characters: int
    text: str  # empty unless asked for by name


class SecAnnualReport(BaseModel):
    cik: str
    filing: SecFiling | None  # None: no annual report is stored for the company
    sections: list[SecReportSection]


@router.get("/annual-report")
def get_sec_annual_report(cik: Annotated[str, Depends(company_cik)], section: data_hub.SecSectionName | None = None) -> SecAnnualReport:
    """The narrative sections of the newest stored annual report, in the filing's own words; the text only of the one asked for."""
    kept = data_hub.sec_library.report(require_dsn(get_settings()), cik)
    return SecAnnualReport(cik=cik, filing=kept and kept.filing, sections=[
        SecReportSection(name=s.name, status=s.status, characters=len(s.text), text=s.text if s.name == section else "")
        for s in (kept.sections if kept else [])])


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
