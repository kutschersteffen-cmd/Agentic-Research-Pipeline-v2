"""What an agent reads of a company's SEC filings (spec agent-reads-filings): passages of the newest annual report, and the list of
filings. Both come from what `sec_library` keeps; SEC is not asked."""

from __future__ import annotations

import math
import re
from collections.abc import Iterator
from datetime import date
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

import arp.domains.data_hub.sec_library as sec_library
from arp.config import get_settings
from arp.db import company_view as view
from arp.db import models as m
from arp.db.session import require_dsn, transaction
from arp.domains.data_hub.sec_sections import SectionName
from arp.platform.semantic.query_engine import check_company_ids
from arp.retrieval.evidence import _content_words, _stems

MAX_COMPANIES = 10
_ITEMS = {  # of an 8-K, as SEC numbers them
    "1.01": "new major contract", "1.02": "contract ended", "1.03": "insolvency", "1.05": "cyber incident", "2.01": "acquisition or disposal",
    "2.02": "results", "2.03": "new debt", "2.04": "debt due early", "2.05": "restructuring", "2.06": "impairment", "3.01": "delisting notice",
    "3.02": "unregistered share sale", "4.01": "change of auditor", "4.02": "earlier accounts not reliable", "5.01": "change of control",
    "5.02": "change of directors or officers", "5.03": "change of bylaws", "5.07": "shareholder votes", "7.01": "investor information",
    "8.01": "other events",
}
_PASSAGE = 1200  # characters: two or three paragraphs, so a figure keeps its sentence and its unit
_HEADING = range(25, 300)
_MAX_HEADINGS = 80


class ReadAnnualReportRequest(BaseModel):
    company_ids: list[str] = Field(min_length=1, max_length=MAX_COMPANIES)
    query: str | None = Field(None, max_length=200, description="Words to look for, in English. Without it the headings of `section` come back.")
    section: SectionName | None = Field(None, description="Only this section; needed without a query.")
    limit: int = Field(5, ge=1, le=10, description="Passages per company.")

    @model_validator(mode="after")
    def _asks_for_something(self) -> ReadAnnualReportRequest:
        if not (self.query or self.section):
            raise ValueError("give a query, a section or both")
        return self


class ReportPassage(BaseModel):
    company_id: str
    company_name: str
    section: SectionName
    text: str = Field(description="The filing's own words.")
    form: str
    filed_at: str
    url: str


class ReadAnnualReportResponse(BaseModel):
    rows: list[ReportPassage]
    notes: list[str] = Field(description="Companies or sections ARP holds no text for. That is not a statement about the company.")


class ListFilingsRequest(BaseModel):
    company_ids: list[str] = Field(min_length=1, max_length=MAX_COMPANIES)
    kinds: list[sec_library.Kind] | None = Field(None, description="annual, interim (10-Q, 6-K), event (8-K), proxy, ownership (13D, 13G) or other; null = all.")
    filed_from: date | None = None
    limit: int = Field(10, ge=1, le=50, description="Filings per company, newest first.")


class ListedFiling(BaseModel):
    company_id: str
    company_name: str
    kind: sec_library.Kind
    form: str
    filed_at: str
    period: str | None
    about: str = Field(description="What an 8-K reports, by its items; empty for other forms.")
    url: str


class ListFilingsResponse(BaseModel):
    rows: list[ListedFiling]
    notes: list[str] = Field(description="How current each list is, and the companies ARP holds no list for.")


class _Filer(BaseModel):
    company_id: str
    name: str
    cik: str | None


def _filers(ids: list[str]) -> list[_Filer]:
    check_company_ids(ids)
    with transaction() as s:
        found = dict.fromkeys(cid for ref in ids if (cid := view.resolve_ref(s, ref)))
        return [_Filer(company_id=str(cid), name=s.get(m.Company, cid).name, cik=_cik(s, cid)) for cid in found]


def _cik(session, company_id: UUID) -> str | None:
    return next((i.value for i in view.identifiers_of(session, company_id) if i.scheme == m.IdScheme.CIK and i.valid_to is None), None)


def _passages(text: str) -> Iterator[str]:
    """The text in pieces of whole paragraphs; a long paragraph is a piece of its own."""
    piece = ""
    for paragraph in filter(None, (p.strip() for p in text.split("\n"))):
        if piece and len(piece) + len(paragraph) > _PASSAGE:
            yield piece
            piece = ""
        piece = f"{piece}\n{paragraph}" if piece else paragraph
    if piece:
        yield piece


def _best(passages: list[tuple[SectionName, str]], query: str, limit: int) -> list[tuple[SectionName, str]]:
    """The passages that hold most of the query's words, a word counting more the rarer it is in this report."""
    patterns = [re.compile(r"\b(?:" + "|".join(map(re.escape, {w, *_stems(w)})) + ")", re.IGNORECASE) for w in dict.fromkeys(_content_words(query))]
    said = [[len(p.findall(text)) for p in patterns] for _, text in passages]
    weight = [math.log(1 + len(passages) / (1 + sum(n > 0 for n in column))) for column in zip(*said, strict=True)]
    scores = [sum(w * n / (n + 1) for w, n in zip(weight, row, strict=True)) for row in said]  # a second mention counts less than the first
    ranked = sorted((i for i, score in enumerate(scores) if score), key=lambda i: (-scores[i], i))
    return [passages[i] for i in ranked[:limit]]


def _headings(text: str) -> str:
    """The section's short lines: in the risk factors each names one risk."""
    lines = [line.strip() for line in text.split("\n") if len(line.strip()) in _HEADING]
    return "\n".join(lines[:_MAX_HEADINGS])


def read_annual_report(req: ReadAnnualReportRequest) -> ReadAnnualReportResponse:
    rows, notes = [], []
    for filer in _filers(req.company_ids):
        kept = sec_library.report(require_dsn(get_settings()), filer.cik) if filer.cik else None
        if kept is None:
            notes.append(f"{filer.name}: ARP holds no annual report text")
            continue
        sections = [s for s in kept.sections if s.status == "found" and req.section in (None, s.name)]
        if not sections:
            notes.append(f"{filer.name}: ARP holds no text of this section")
        if req.query:
            found = _best([(s.name, p) for s in sections for p in _passages(s.text)], req.query, req.limit)
            if sections and not found:
                notes.append(f"{filer.name}: no passage holds these words")
        else:
            found = [(s.name, _headings(s.text)) for s in sections]
        rows += [ReportPassage(company_id=filer.company_id, company_name=filer.name, section=name, text=text, form=kept.filing.form,
                               filed_at=kept.filing.filed_at, url=kept.filing.url) for name, text in found]
    return ReadAnnualReportResponse(rows=rows, notes=notes)


def _about(items: str) -> str:
    """"2.02,9.01" as "results": exhibits only say that a file is attached."""
    return ", ".join(_ITEMS.get(i, f"item {i}") for i in items.split(",") if i and i != "9.01")


def list_filings(req: ListFilingsRequest) -> ListFilingsResponse:
    rows, notes = [], []
    for filer in _filers(req.company_ids):
        kept = sec_library.filings(require_dsn(get_settings()), filer.cik) if filer.cik else None
        if kept is None:
            notes.append(f"{filer.name}: ARP holds no list of filings")
            continue
        notes.append(f"{filer.name}: filings since {kept.since}, as SEC listed them on {kept.as_of}")
        found = [f for f in kept.filings if (not req.kinds or sec_library.kind_of(f.form) in req.kinds)
                 and (req.filed_from is None or f.filed_at >= req.filed_from.isoformat())]
        rows += [ListedFiling(company_id=filer.company_id, company_name=filer.name, kind=sec_library.kind_of(f.form), form=f.form,
                              filed_at=f.filed_at, period=f.report_date, about=_about(f.items), url=f.url) for f in found[:req.limit]]
    return ListFilingsResponse(rows=rows, notes=notes)
