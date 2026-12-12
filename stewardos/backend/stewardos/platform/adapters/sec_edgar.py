"""SEC EDGAR public submissions adapter for live DEF 14A / 10-K / 8-K metadata."""

from __future__ import annotations

from dataclasses import dataclass

import httpx

from stewardos.platform.config import settings

EDGAR_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik10}.json"


@dataclass(frozen=True)
class EdgarFilingMeta:
    cik: str
    form_type: str
    accession_number: str
    filing_date: str
    primary_document: str
    source_url: str


def fetch_recent_sec_filings(
    cik: str,
    form_types: set[str] | None = None,
    limit: int = 10,
    timeout_s: float = 15.0,
) -> list[EdgarFilingMeta]:
    """Fetch recent SEC filings for a CIK via the official public EDGAR JSON API."""
    wanted = form_types or {"DEF 14A", "10-K", "8-K"}
    cik10 = cik.strip().zfill(10)
    url = EDGAR_SUBMISSIONS_URL.format(cik10=cik10)
    headers = {"User-Agent": settings.sec_user_agent, "Accept-Encoding": "gzip, deflate"}

    with httpx.Client(timeout=timeout_s) as client:
        resp = client.get(url, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    recent = data.get("filings", {}).get("recent", {})
    forms = recent.get("form", [])
    accessions = recent.get("accessionNumber", [])
    dates = recent.get("filingDate", [])
    docs = recent.get("primaryDocument", [])

    out: list[EdgarFilingMeta] = []
    cik_int = str(int(cik10))
    for form, acc, fdate, doc in zip(forms, accessions, dates, docs, strict=False):
        if form not in wanted:
            continue
        acc_nodash = acc.replace("-", "")
        doc_url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{doc}"
        out.append(
            EdgarFilingMeta(
                cik=cik10,
                form_type=form,
                accession_number=acc,
                filing_date=fdate,
                primary_document=doc,
                source_url=doc_url,
            )
        )
        if len(out) >= limit:
            break
    return out
