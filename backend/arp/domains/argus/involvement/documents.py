"""The company's documents: which financial year each reports on, and which of them the search looks through."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from itertools import chain
from uuid import UUID

from sqlalchemy import select

from arp.core.fiscal_year import fiscal_year_of
from arp.db import models as m
from arp.db.session import transaction
from arp.extraction.segment_extraction import REPORTS
from arp.normalise.period import resolve_period
from arp.retrieval.section_search import indexed_documents

_DATE = r"\d{4}-\d{2}-\d{2}"
_PERIOD_END = re.compile(rf"(?:\bperiod |ESEF annual report \()({_DATE})")  # how the SEC and ESEF sources write it in a title
_Y = r"(?<!\d)(?P<year>20\d\d)(?:\s?/\s?(?P<second>(?:20)?\d\d))?(?!\d)"
_YEAR = re.compile(_Y)
_YEAR_ENDED = re.compile(r"\byear ended [^.;]{0,20}?20\d\d", re.I)
# "Annual Report 2024" and "2024 Annual Report"; the kind is needed because "report" and "accounts" are
# verbs too ("Since 2012 we report ...")
_KIND = r"(?:annual|integrated|sustainability|financial|non-financial|combined|management|group|interim|half-year|quarterly|esg|climate)"
_REPORT = rf"(?:(?:{_KIND}\s+(?:and\s+)?)+report|(?:annual|financial)\s+accounts|(?:\w+|integrierter\s+)bericht|form 10-k)\b"
_REPORT_ON = (re.compile(rf"{_REPORT}\s+(?:(?:and|&)\s+accounts\s+)?(?:for\s+)?(?:(?:the\s+)?(?:fiscal|financial|fy)\s+(?:year\s+)?)?{_Y}", re.I),
              re.compile(rf"{_Y}\s+{_REPORT}", re.I))


@dataclass(frozen=True)
class CompanyDocuments:
    rows: dict[str, m.Document]  # the registered ones
    years: dict[str, int | None]
    indexed: dict[str, str]  # the ones the search looks through -> the parser version it reads

    def report(self, year: int) -> m.Document | None:
        """The annual report of `year`, the newest one if there are several."""
        found = [d for d in self.rows.values() if d.doc_type in REPORTS and self.years[d.doc_id] == year]
        return max(found, key=lambda d: (d.doc_id in self.indexed, str(d.published_at or "")), default=None)


def _one_year(text: str, *patterns: re.Pattern) -> int | None:
    """The year of the matches when they agree on one that has begun; a split year (2023/24) is the year it ends in."""
    years = set()
    for found in chain.from_iterable(p.finditer(text) for p in patterns):
        first, second = int(found["year"]), found["second"]
        years.add(first + 1 if second and int(second[-2:]) == (first + 1) % 100 else first)
    begun = {y for y in years if y <= date.today().year}
    return begun.pop() if len(begun) == 1 else None


def document_year(title: str, text: str) -> int | None:
    """The financial year a document reports on: of the period end in its title, else the one year the title names, else the
    period the text says it covers. Any other full date in a title is a filing date, and any other year in the text (a
    foundation, a copyright, a target) says nothing about the period."""
    if end := _PERIOD_END.search(title):
        return fiscal_year_of(end.group(1))
    if (year := _one_year(re.sub(_DATE, "", title), _YEAR)) is not None:
        return year
    text = " ".join(text.split())
    if (stated := _YEAR_ENDED.search(text)) and (end := resolve_period(stated.group(), fiscal_year_end=None).end):
        return fiscal_year_of(end)
    return _one_year(text, *_REPORT_ON)


def company_documents(company_id: UUID) -> CompanyDocuments:
    """All documents of the company, also those a person took out of the library's lists: runs read them too."""
    with transaction() as s:
        rows = {d.doc_id: d for d in s.scalars(select(m.Document).where(m.Document.company_id == company_id))}
        s.expunge_all()
    heads = indexed_documents(str(company_id))
    years = {doc_id: document_year(rows[doc_id].title if doc_id in rows else "", heads[doc_id].head if doc_id in heads else "")
             for doc_id in rows | heads}
    return CompanyDocuments(rows, years, {doc_id: d.parser_version for doc_id, d in heads.items()})
