"""The company's documents: which financial year each reports on, and which of them the search looks through."""

from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select

from arp.core.fiscal_year import fiscal_year_of
from arp.db import models as m
from arp.db.doc_identity import reporting_year
from arp.db.session import transaction
from arp.extraction.segment_extraction import REPORTS
from arp.retrieval.section_search import indexed_documents

_DATE = r"\d{4}-\d{2}-\d{2}"
_PERIOD_END = re.compile(rf"(?:\bperiod |ESEF annual report \()({_DATE})")  # how the SEC and ESEF sources write it in a title


@dataclass(frozen=True)
class CompanyDocuments:
    rows: dict[str, m.Document]  # the registered ones
    years: dict[str, int | None]
    indexed: frozenset[str]  # the ones the search looks through

    def report(self, year: int) -> m.Document | None:
        """The annual report of `year`, the newest one if there are several."""
        found = [d for d in self.rows.values() if d.doc_type in REPORTS and self.years[d.doc_id] == year]
        return max(found, key=lambda d: (d.doc_id in self.indexed, str(d.published_at or "")), default=None)


def document_year(title: str, text: str) -> int | None:
    """The financial year a document reports on: of the period end in its title, else the year it names. Any other full date
    in a title is a filing date, which says nothing about the year."""
    if end := _PERIOD_END.search(title):
        return fiscal_year_of(end.group(1))
    return reporting_year(re.sub(_DATE, "", title), text)


def company_documents(company_id: UUID) -> CompanyDocuments:
    """All documents of the company, also those a person took out of the library's lists: runs read them too."""
    with transaction() as s:
        rows = {d.doc_id: d for d in s.scalars(select(m.Document).where(m.Document.company_id == company_id))}
        s.expunge_all()
    heads = indexed_documents(str(company_id))
    years = {doc_id: document_year(rows[doc_id].title if doc_id in rows else "", heads.get(doc_id, "")) for doc_id in rows | heads}
    return CompanyDocuments(rows, years, frozenset(heads))
