"""The newest valuation figures of a company that ARP knows by name, from its 10-K facts at the SEC."""

from __future__ import annotations

from datetime import date
from typing import NamedTuple

from sqlalchemy import select

from arp.core.errors import ClientInputError
from arp.db.models import CompanyIdentifier
from arp.db.session import transaction
from arp.domains.data_hub.filing_figures import FilingFigures, filing_figures
from arp.domains.data_hub.semantic.resolver import PostgresEntityResolver
from arp.ingestion.edgar import EdgarDocumentSource
from arp.ingestion.xbrl import XbrlFactSource
from arp.schemas.common import CompanyRef, DocType

_YEARS_BACK = 2


class NoFigures(ClientInputError):
    status_code = 422


async def newest_filing_figures(dsn: str, facts: XbrlFactSource, company: str, today: date) -> FilingFigures:
    """The last reported fiscal year whose figures are complete enough to value the company; NoFigures says what is in the way."""
    facts_json = await facts.fetch_company_facts(_sec_number(dsn, company))
    if not facts_json:
        raise NoFigures(f"The SEC has no figures for {company}.")
    newest = None
    for fiscal_year in range(today.year + 1, today.year - _YEARS_BACK - 1, -1):  # a year that ends in January 2027 is fiscal year 2027
        found = filing_figures(facts_json, fiscal_year)
        if found.figures is not None:
            return found
        if newest is None and "revenue" not in found.missing:
            newest = found
    detail = f"its report for {newest.fiscal_year} does not state {', '.join(newest.missing)}" if newest else "there is no annual report"
    raise NoFigures(f"No figures for {company}: {detail}.")


class AnnualReport(NamedTuple):
    title: str
    url: str
    text: str


async def newest_annual_report(dsn: str, filings: EdgarDocumentSource, company: str) -> AnnualReport | None:
    """The text of the newest annual report at the SEC; None when it has none. Raises NoFigures for a company ARP cannot place there,
    and httpx.HTTPError when a report is listed but does not load."""
    number = _sec_number(dsn, company)
    found = await filings.fetch(CompanyRef(company_id=f"cik-{number}", name=company, cik=number), [DocType.ANNUAL_REPORT_10K], strict=True)
    return next((AnnualReport(d.title, d.source_url, d.full_text) for d in found if d.source_url), None)


def _sec_number(dsn: str, company: str) -> str:
    hits = PostgresEntityResolver(dsn).search(company, "company", 5)
    exact = [hit for hit in hits if hit.exact]
    if len(exact) != 1:
        close = f" Similar names: {', '.join(h.name for h in hits)}." if hits else ""
        raise NoFigures(f"ARP knows {'no company' if not exact else 'several companies'} named {company}.{close}")
    with transaction(dsn) as session:
        number = session.scalar(select(CompanyIdentifier.value).where(
            CompanyIdentifier.company_id == exact[0].id, CompanyIdentifier.scheme == "CIK", CompanyIdentifier.valid_to.is_(None)))
    if number is None:
        raise NoFigures(f"{company} has no SEC number in ARP.")
    return number
