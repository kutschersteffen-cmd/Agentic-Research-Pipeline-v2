"""One document or one value of the Data Library: its text page by page, the values that quote it, and what uses it."""

from __future__ import annotations

from html import unescape
from pathlib import Path
from urllib.parse import quote as url_quote
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from arp.core.safe_path import file_inside
from arp.db import models as m
from arp.db.company_view import _primary_citations
from arp.db.index_state import current_parser
from arp.db.postgres_models import DocumentChunkModel as Chunk
from arp.db.strata_dataset import shown_source
from arp.domains.data_hub.library.collections import RUN_KINDS, LibraryUse
from arp.domains.data_hub.library.hidden import hidden_ids
from arp.domains.data_hub.library.search import LibraryDocument, LibraryValue, document_rows, names_of, value_rows
from arp.ingestion.outline import text_page_breaks
from arp.retrieval.index import is_html
from arp.retrieval.sections import CHUNKER_VERSION
from arp.storage.document_store import DocumentContentStore

MAX_MATCHES = 200
SNIPPET_CHARS = 80  # on each side of a match


class LibraryDocumentPage(LibraryDocument):
    pages: int | None
    read: bool  # ARP read the document: its text is stored
    hidden: bool
    file_url: str | None  # the original file, when it is stored here
    source_url: str | None
    value_rows: list[LibraryValue]
    used_by: list[LibraryUse]


class LibraryTextPage(BaseModel):
    page: int
    pages: int
    text: str


class LibraryMatch(BaseModel):
    page: int
    text: str


class LibraryMatches(BaseModel):
    matches: list[LibraryMatch]


class ReviewLink(BaseModel):
    run_id: str
    item_key: str


class LibraryValuePage(LibraryValue):
    quote: str | None
    source: str | None  # the data provider or the kind of input, for a value that quotes no document
    withdrawn: bool  # it no longer counts, and no other value took its place
    current_fact_id: int | None  # the value that replaced this one
    review: ReviewLink | None
    used_by: list[LibraryUse]


def page_texts(session: Session, store: DocumentContentStore, row: m.Document) -> list[str]:
    """The stored text of each page, numbered as the passages and quotes number them; [] when ARP has not read it. The PDF reader
    stores a few signs as `&amp;`, which a person reads as they stand in the document."""
    cached = store.latest(row.content_key)
    if cached is None:
        return [unescape(p) for p in _indexed_pages(session, row.doc_id)]
    text, starts = cached[1].full_text, cached[1].page_breaks
    starts = starts or (text_page_breaks(text) if is_html(row) else [0])
    starts = [0, *(s for s in starts if s > 0)]
    return [unescape(text[a:b]).strip() for a, b in zip(starts, [*starts[1:], len(text)], strict=True)]


def _indexed_pages(session: Session, doc_id: str) -> list[str]:
    """The pages put together from the search index, for a document whose parsed text is no longer stored."""
    chunks = session.execute(select(Chunk.page, Chunk.char_start, Chunk.char_end, Chunk.text).where(
        Chunk.doc_id == doc_id, Chunk.chunker_version == CHUNKER_VERSION, current_parser(Chunk)).order_by(Chunk.char_start)).all()
    pages, reached = [""] * max((c.page for c in chunks), default=0), 0
    for page, start, end, text in chunks:
        if end > reached:  # chunks overlap: only what the ones before did not hold
            pages[page - 1] += ("\n" if start >= reached else "") + text[max(reached - start, 0):]
            reached = end
    return [p.strip() for p in pages]


def _file_url(row: m.Document, documents_dir: Path) -> str | None:
    path = file_inside(row.local_path, documents_dir) if row.local_path else None
    if path is None:
        return None
    parts = path.relative_to(documents_dir.resolve()).parts  # <company key>/<kind>/<file name>
    return f"/api/documents/{'/'.join(url_quote(p, safe='') for p in parts)}/raw" if len(parts) == 3 else None


def _runs_reading(session: Session, doc_id: str) -> list[LibraryUse]:
    """The runs that took a value from the document, newest first."""
    c, o, r = m.ValueCitation, m.FieldObservation, m.Run
    ids = select(o.run_id).join(c, c.observation_id == o.id).where(c.doc_id == doc_id, o.run_id.is_not(None))
    return [_run_use(run) for run in session.scalars(select(r).where(r.run_id.in_(ids)).order_by(r.created_at.desc()))]


def _run_use(run: m.Run) -> LibraryUse:
    params = run.params or {}
    name = params.get("theme_name") or params.get("schema_name") or RUN_KINDS.get(run.run_type, run.run_type.replace("_", " "))
    return LibraryUse(kind="run", id=run.run_id, label=f"{name}, {run.created_at:%-d %b %Y}")


def _company_use(company_id: UUID, name: str) -> LibraryUse:
    return LibraryUse(kind="company", id=str(company_id), label=name)


def document_page(session: Session, row: m.Document, store: DocumentContentStore, documents_dir: Path) -> LibraryDocumentPage:
    pages = page_texts(session, store, row)
    f, o, c = m.CompanyFact, m.FieldObservation, m.ValueCitation
    quoting = select(c.observation_id).where(c.doc_id == row.doc_id)
    facts = session.execute(select(f, o).join(o, o.id == f.observation_id).where(f.valid_to.is_(None), o.id.in_(quoting))
                            .order_by(f.field_id, f.period_end.desc().nulls_last(), f.basis)).all()
    pages_here = dict(session.execute(select(c.observation_id, func.min(c.page)).where(  # a value may quote other documents too
        c.doc_id == row.doc_id, c.observation_id.in_([obs.id for _, obs in facts])).group_by(c.observation_id)).all())
    base = document_rows(session, [row])[0]
    return LibraryDocumentPage(
        **base.model_dump(), pages=len(pages) or None, read=any(pages), file_url=_file_url(row, documents_dir), source_url=row.source_url,
        hidden=session.scalar(select(m.Document.doc_id).where(m.Document.doc_id == row.doc_id, m.Document.doc_id.in_(hidden_ids()))) is not None,
        value_rows=[v.model_copy(update={"page": pages_here[obs.id], "doc_id": row.doc_id, "document": row.title})
                    for v, (_, obs) in zip(value_rows(session, [(fact, obs) for fact, obs in facts]), facts, strict=True)],
        used_by=[*_runs_reading(session, row.doc_id), _company_use(row.company_id, base.company)])


def find_in(pages: list[str], q: str) -> list[LibraryMatch]:
    """Each place that holds `q` (case and line breaks do not matter), with the text around it."""
    needle, out = " ".join(q.split()).lower(), []
    for number, page in enumerate(pages, 1):
        text = " ".join(page.split())
        at = text.lower().find(needle) if needle else -1
        while at >= 0 and len(out) < MAX_MATCHES:
            out.append(LibraryMatch(page=number, text=text[max(at - SNIPPET_CHARS, 0):at + len(needle) + SNIPPET_CHARS].strip()))
            at = text.lower().find(needle, at + len(needle))
    return out


def _review(session: Session, observation_id: int) -> ReviewLink | None:
    i, link = m.ReviewItem, m.ReviewItemObservation
    found = session.execute(select(i.run_id, i.item_key).join(link, link.review_item_id == i.id)
                            .where(link.observation_id == observation_id).order_by(i.id.desc()).limit(1)).first()
    return ReviewLink(run_id=found.run_id, item_key=found.item_key) if found else None


def _source(session: Session, obs: m.FieldObservation) -> str | None:
    if obs.source_id is None:
        return None
    source = session.get(m.DataSource, obs.source_id)
    return shown_source(source.slug, source.name) if source else None


def value_page(session: Session, fact_id: int) -> LibraryValuePage | None:
    fact = session.get(m.CompanyFact, fact_id)
    if fact is None:
        return None
    obs, f = session.get(m.FieldObservation, fact.observation_id), m.CompanyFact
    cite = _primary_citations(session, [obs.id]).get(obs.id)
    current = None if fact.valid_to is None else session.scalar(select(f.id).where(
        f.company_id == fact.company_id, f.field_id == fact.field_id, f.basis == fact.basis,
        f.period_end.is_not_distinct_from(fact.period_end), f.valid_to.is_(None)))
    run = session.get(m.Run, obs.run_id) if obs.run_id else None
    company = names_of(session, [fact.company_id])[fact.company_id]
    return LibraryValuePage(
        **value_rows(session, [(fact, obs)])[0].model_dump(), quote=unescape(cite[0].quote) if cite and cite[0].quote else None, source=_source(session, obs),
        current_fact_id=current, withdrawn=fact.valid_to is not None and current is None, review=_review(session, obs.id),
        used_by=[*([_run_use(run)] if run else []), _company_use(fact.company_id, company)])
