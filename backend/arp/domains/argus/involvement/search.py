"""The word search for one activity through a company's documents, and whether it saw everything."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from uuid import UUID

from sqlalchemy import String, column, select, values

from arp.domains.argus.involvement.documents import CompanyDocuments
from arp.domains.argus.involvement.model import Passage, SearchRecord, TextSource
from arp.domains.argus.involvement.rules import Activity
from arp.retrieval.section_search import MAX_LIMIT, SearchSectionsRequest, SectionHit, count_sections, search_sections

MAX_PASSAGES = 50


def _without(doc_ids: Iterable[str]):
    """The ids as the subquery `search_sections` leaves out."""
    rows = [(d,) for d in doc_ids]
    return select(values(column("doc_id", String), name="left_out").data(rows).c.doc_id) if rows else None


def _search(company_id: UUID, words: list[str], documents: CompanyDocuments, wanted: Callable[[str], bool]) -> tuple[list[SectionHit], bool]:
    """The passages with one of `words` in the documents `wanted` names, best first, and whether these are all there are."""
    if not any(wanted(d) for d in documents.indexed):
        return [], True
    left_out = _without(d for d in documents.years if not wanted(d))
    found: dict[str, SectionHit] = {}
    complete = True
    for word in words:
        req = SearchSectionsRequest(query=f'"{word}"', company_ids=[str(company_id)], limit=MAX_LIMIT)
        hits = search_sections(req, without_docs=left_out).hits
        complete = complete and (len(hits) < MAX_LIMIT or count_sections(req, left_out) <= MAX_LIMIT)
        found |= {h.chunk_id: h for h in hits}
    return sorted(found.values(), key=lambda h: (-h.rank, h.chunk_id)), complete


def search(company_id: UUID, activity: Activity, documents: CompanyDocuments, year: int) -> SearchRecord:
    """Documents of the verdict year, later or of an unknown year first, older ones for the places left. Complete when every
    passage of the first group was read and the year's annual report was among them."""
    def older(doc_id: str) -> bool:
        doc_year = documents.years[doc_id]
        return doc_year is not None and doc_year < year

    recent, saw_all = _search(company_id, activity.search_words, documents, lambda d: not older(d))
    hits = recent[:MAX_PASSAGES]
    if len(hits) < MAX_PASSAGES:
        hits += _search(company_id, activity.search_words, documents, older)[0][: MAX_PASSAGES - len(hits)]
    report = documents.report(year)
    return SearchRecord(
        activity=activity.id, words=activity.search_words, documents=len(documents.indexed),
        passages=[Passage(chunk_id=h.chunk_id, text=h.text, source=TextSource(doc_id=h.doc_id, doc_year=documents.years[h.doc_id], page=h.page)) for h in hits],
        search_complete=saw_all and len(recent) <= MAX_PASSAGES and report is not None and report.doc_id in documents.indexed)
