"""The stored document index: cuts documents into sections and chunks once and keeps them in Postgres.

Owns writing `document_sections`, `document_chunks` and the MiniLM vectors, and reading a document's sections back.
The cut itself is `arp/retrieval/sections.py`; searching the index is slice 3 (`find_evidence`).
Spec: central-evidence-pipeline, slice 2.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from uuid import UUID

import numpy as np
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from arp.config import Settings
from arp.db.companies import lookup
from arp.db.company_view import resolve_ref
from arp.db.index_state import current_parser, mark_current
from arp.db.models import Document, IdScheme
from arp.db.postgres_models import (
    ChunkEmbeddingModel,
    DocumentChunkModel,
    DocumentIndexStateModel,
    DocumentSectionModel,
    SectionHitModel,
)
from arp.db.session import require_dsn, transaction
from arp.ingestion.outline import page_at, page_starts, text_page_breaks
from arp.ingestion.pdf_router import chart_pages_of
from arp.retrieval import embeddings
from arp.retrieval.sections import (
    CHUNKER_VERSION,
    VECTOR_REUSE_FROM,
    Chunk,
    Section,
    chunks_of,
    embedded_string,
    footnotes_for_chunk,
    sections_of,
)
from arp.schemas.common import DocType, SourceDocument
from arp.storage.document_store import DocumentContentStore
from arp.storage.parsed_content_cache import ParsedContent
from arp.storage.postgres_embeddings import PgVectorEmbeddingsStore

logger = logging.getLogger(__name__)

EMBED_MODEL = "minilm"  # the key `chunk_embeddings.embed_model` uses for the registry's MiniLM
_EMBED_BATCH = 64


@dataclass
class IndexCounts:
    documents: int = 0  # newly indexed
    sections: int = 0
    chunks: int = 0
    unchanged: int = 0
    unreadable: int = 0
    vectors_reused: int = 0  # new chunks that took a stored vector instead of embedding
    vectors_embedded: int = 0

    def add(self, other: IndexCounts) -> None:
        for name in ("documents", "sections", "chunks", "unchanged", "unreadable", "vectors_reused", "vectors_embedded"):
            setattr(self, name, getattr(self, name) + getattr(other, name))

    def summary(self) -> str:
        return (f"indexed {self.documents} documents, {self.sections} sections, {self.chunks} chunks "
                f"({self.unchanged} unchanged, {self.unreadable} unreadable)")


def index_documents(documents: list[SourceDocument], settings: Settings, *, embed: bool) -> IndexCounts:
    """Indexes the given documents by `doc_id`, registry rows or not. A document that already has chunks for its
    parser and chunker version is skipped. Every insert is `ON CONFLICT DO NOTHING`, so concurrent calls are safe."""
    dsn, counts = require_dsn(settings), IndexCounts()
    for doc in documents:
        if not doc.full_text.strip():
            counts.unreadable += 1
            continue
        if "\x00" in doc.full_text:  # Postgres text cannot hold NUL (a run's freshly parsed PDF can have it); a space keeps every offset
            doc = doc.model_copy(update={"full_text": doc.full_text.replace("\x00", " ")})
        with _doc_lock(doc.doc_id):  # a run's fields ask for the same documents at once: the first indexes, the rest wait
            if _is_indexed(dsn, doc):
                if embed:
                    _embed_missing(dsn, doc)  # indexed earlier with --no-embed
                with transaction(dsn) as session:  # returning to an older parser label makes it current again, without a re-cut
                    mark_current(session, doc.doc_id, _identity(doc)[1])
                counts.unchanged += 1
            else:
                counts.add(_index_one(dsn, doc, embed))
    return counts


@cache
def _doc_lock(doc_id: str) -> threading.Lock:
    return threading.Lock()


def _identity(doc: SourceDocument) -> tuple[str, str]:
    """(content_key, parser_version); a document without them is keyed by its text's hash and `none`."""
    return doc.content_key or hashlib.sha256(doc.full_text.encode("utf-8")).hexdigest(), doc.parser_version or "none"


def _is_indexed(dsn: str, doc: SourceDocument) -> bool:
    _, version = _identity(doc)
    with transaction(dsn) as session:
        return session.scalar(select(select(DocumentChunkModel.chunk_id).where(
            DocumentChunkModel.doc_id == doc.doc_id, DocumentChunkModel.parser_version == version,
            DocumentChunkModel.chunker_version == CHUNKER_VERSION).exists())) is True


def indexed_content_keys(settings: Settings, doc_ids: list[str]) -> dict[tuple[str, str], str]:
    """(doc_id, parser_version) -> content_key for the given documents that have chunks of the current chunker version."""
    if not doc_ids:
        return {}
    stmt = select(DocumentChunkModel.doc_id, DocumentChunkModel.parser_version, DocumentChunkModel.content_key).where(
        DocumentChunkModel.doc_id.in_(doc_ids), DocumentChunkModel.chunker_version == CHUNKER_VERSION).distinct()
    with transaction(require_dsn(settings)) as session:
        return {(doc_id, version): key for doc_id, version, key in session.execute(stmt).all()}


def _index_one(dsn: str, doc: SourceDocument, embed: bool) -> IndexCounts:
    key, version = _identity(doc)
    sections = sections_of(doc)
    chunks = chunks_of(doc, sections)
    # before any write: a model failure leaves nothing half-indexed
    vectors, reused = _vectors(dsn, doc, chunks, sections) if embed else ([], 0)
    section_ids = _section_ids(dsn, key, version)
    section_rows = [{
        "section_id": section_ids.get(s.ordinal) or _section_id(key, version, s.ordinal), "content_key": key, "parser_version": version,
        "chunker_version": CHUNKER_VERSION, "ordinal": s.ordinal, "heading": s.heading, "heading_path": s.heading_path, "role": s.role, "level": s.level,
        "kind": s.kind, "char_start": s.char_start, "char_end": s.char_end, "page_start": s.page_start,
        "page_end": s.page_end} for s in sections]
    chunk_rows = [{
        "chunk_id": _chunk_id(doc.doc_id, version, c), "doc_id": doc.doc_id, "company_id": doc.company_id,
        "doc_type": doc.doc_type.value, "content_key": key, "parser_version": version,
        "chunker_version": CHUNKER_VERSION, "section_id": section_ids.get(c.section_ordinal) or _section_id(key, version, c.section_ordinal),
        "char_start": c.char_start, "char_end": c.char_end, "page": c.page, "token_count": c.token_count,
        "text": c.text} for c in chunks]
    with transaction(dsn) as session:
        new_sections = _insert(session, DocumentSectionModel, section_rows, "section_id")
        new_chunks = _insert(session, DocumentChunkModel, chunk_rows, "chunk_id")
        mark_current(session, doc.doc_id, version)
    if vectors:
        PgVectorEmbeddingsStore(dsn).store_embeddings(
            {_chunk_id(doc.doc_id, version, c): v for c, v in zip(chunks, vectors, strict=True)}, EMBED_MODEL)
    return IndexCounts(documents=1, sections=new_sections, chunks=new_chunks,
                       vectors_reused=reused, vectors_embedded=len(vectors) - reused)


def _embed_missing(dsn: str, doc: SourceDocument) -> None:
    """Stores the vectors of the document's chunks that have none: a `lean` search ranks by vector too."""
    _, version = _identity(doc)
    c, s, e = DocumentChunkModel, DocumentSectionModel, ChunkEmbeddingModel
    stmt = (select(c.chunk_id, s.heading_path, c.text, c.char_start, s.kind).join(s, s.section_id == c.section_id)
            .outerjoin(e, (e.chunk_id == c.chunk_id) & (e.embed_model == EMBED_MODEL))
            .where(c.doc_id == doc.doc_id, c.parser_version == version, c.chunker_version == CHUNKER_VERSION, e.chunk_id.is_(None)))
    with transaction(dsn) as session:
        missing = session.execute(stmt).all()
    if missing:
        texts = [
            embedded_string(path, text, footnotes_for_chunk(doc, text, start, is_table=(kind == "table")))
            for _, path, text, start, kind in missing
        ]
        vectors = [v for i in range(0, len(texts), _EMBED_BATCH) for v in embeddings.embed_texts(texts[i:i + _EMBED_BATCH])]
        PgVectorEmbeddingsStore(dsn).store_embeddings({cid: v for (cid, *_), v in zip(missing, vectors, strict=True)}, EMBED_MODEL)


def _section_id(content_key: str, parser_version: str, ordinal: int) -> str:
    return f"sec_{content_key}_{parser_version}_{CHUNKER_VERSION}_{ordinal}"


def _section_ids(dsn: str, content_key: str, parser_version: str) -> dict[int, str]:
    """The ids of the sections this text already has under the current chunker, by ordinal: a section from before the
    chunker was part of its id keeps its old id, and a second document with the same bytes shares it."""
    s = DocumentSectionModel
    with transaction(dsn) as session:
        return dict(session.execute(select(s.ordinal, s.section_id).where(
            s.content_key == content_key, s.parser_version == parser_version, s.chunker_version == CHUNKER_VERSION)).all())


def _chunk_id(doc_id: str, parser_version: str, chunk: Chunk) -> str:
    return f"chk_{doc_id}_{parser_version}_{CHUNKER_VERSION}_{chunk.char_start}_{chunk.char_end}"


def _insert(session: Session, model, rows: list[dict], key: str) -> int:
    """Inserts the rows nobody wrote before; returns how many that were."""
    if not rows:
        return 0
    return len(session.execute(insert(model).on_conflict_do_nothing().returning(getattr(model, key)), rows).all())


def _vectors(dsn: str, doc: SourceDocument, chunks: list[Chunk], sections: list[Section]) -> tuple[list[np.ndarray], int]:
    """One vector per chunk, and how many were reused. Each comes from the first source that has it (spec
    evidence-speed, slice 2): a stored vector under the chunk's own id, else the vector of a chunk of an earlier
    chunker (`VECTOR_REUSE_FROM`) with the same offsets, text and heading path when this chunk has no footnotes
    (so its embedded string is unchanged), else the model."""
    _, version = _identity(doc)
    footnotes = [footnotes_for_chunk(doc, c.text, c.char_start, is_table=(sections[c.section_ordinal].kind == "table")) for c in chunks]
    ids = [_chunk_id(doc.doc_id, version, c) for c in chunks]
    own = PgVectorEmbeddingsStore(dsn).lookup_embeddings(ids, EMBED_MODEL)
    earlier = _earlier_vectors(dsn, doc.doc_id, version) if not all(footnotes) else {}
    found: list[np.ndarray | None] = []
    for c, cid, fn in zip(chunks, ids, footnotes, strict=True):
        vector = own.get(cid)
        if vector is None and not fn:
            vector = earlier.get((c.char_start, c.char_end, c.text, tuple(sections[c.section_ordinal].heading_path)))
        found.append(vector)
    missing = [i for i, v in enumerate(found) if v is None]
    texts = [embedded_string(sections[chunks[i].section_ordinal].heading_path, chunks[i].text, footnotes[i]) for i in missing]
    fresh = [v for i in range(0, len(texts), _EMBED_BATCH) for v in embeddings.embed_texts(texts[i:i + _EMBED_BATCH])]
    for i, vector in zip(missing, fresh, strict=True):
        found[i] = vector
    return [v for v in found if v is not None], len(chunks) - len(missing)


def _earlier_vectors(dsn: str, doc_id: str, version: str) -> dict[tuple[int, int, str, tuple], np.ndarray]:
    """The MiniLM vectors of the document's chunks cut by a chunker in `VECTOR_REUSE_FROM`, by (char_start, char_end, text, heading_path).
    The heading path is kept in the key because a re-cut outline can give the same span another section."""
    c, s, e = DocumentChunkModel, DocumentSectionModel, ChunkEmbeddingModel
    stmt = (select(c.char_start, c.char_end, c.text, s.heading_path, e.embedding)
            .join(s, s.section_id == c.section_id).join(e, (e.chunk_id == c.chunk_id) & (e.embed_model == EMBED_MODEL))
            .where(c.doc_id == doc_id, c.parser_version == version, c.chunker_version.in_(VECTOR_REUSE_FROM)))
    with transaction(dsn) as session:
        return {(a, b, text, tuple(path)): np.asarray(vector, dtype=np.float32) for a, b, text, path, vector in session.execute(stmt).all()}


# --- the `documents` registry (arp documents index) -----------------------------------------------------------


def index_registry(settings: Settings, store: DocumentContentStore, *, companies: list[UUID] | None, embed: bool,
                   stale: bool = False) -> IndexCounts:
    """Indexes every registered document (of these companies, or all; with `stale`, only those indexed under an
    older chunker). One document is held in memory at a time."""
    return index_rows(settings, store, _registry_rows(require_dsn(settings), companies, stale=stale), embed=embed)


def index_rows(settings: Settings, store: DocumentContentStore, rows: Iterable[Document], *, embed: bool) -> IndexCounts:
    """Indexes the given registry rows, one document in memory at a time."""
    counts = IndexCounts()
    for row in rows:
        doc = _load(row, store)
        if doc is None:
            counts.unreadable += 1
        else:
            counts.add(index_documents([doc], settings, embed=embed))
    return counts


def drop_document(session: Session, doc_id: str) -> None:
    """Takes a document out of the index: its chunks with their vectors, and the sections no other document shares."""
    c, s, e = DocumentChunkModel, DocumentSectionModel, ChunkEmbeddingModel
    keys = session.scalars(select(c.content_key).where(c.doc_id == doc_id).distinct()).all()
    session.execute(delete(e).where(e.chunk_id.in_(select(c.chunk_id).where(c.doc_id == doc_id))))
    session.execute(delete(c).where(c.doc_id == doc_id))
    session.execute(delete(s).where(s.content_key.in_(keys), ~select(c.chunk_id).where(c.section_id == s.section_id).exists()))
    session.execute(delete(DocumentIndexStateModel).where(DocumentIndexStateModel.doc_id == doc_id))


def resolve_company(settings: Settings, ref: str) -> UUID | None:
    """A registry company from its UUID (a merged-away one gives the company it went into), universe id (which may hold
    a colon, `ARP:<uuid>`), `SCHEME:value` or ticker."""
    with transaction(require_dsn(settings)) as session:
        found = (resolve_ref(session, ref) or lookup(session, IdScheme.UNIVERSE, ref)
                 or lookup(session, IdScheme.TICKER, ref))
    if found is None:
        try:
            return UUID(ref)  # a UUID the registry does not know is still handed on, as before
        except ValueError:
            return None
    return found


def stale_rows(settings: Settings) -> list[Document]:
    """Registry documents that have chunks but none of the current chunker, or chunks of several parser versions and no
    index state yet (indexing such a document reads its latest parse and writes the state)."""
    return list(_registry_rows(require_dsn(settings), None, stale=True))


def _registry_rows(dsn: str, companies: list[UUID] | None, *, stale: bool = False) -> Iterator[Document]:
    c = DocumentChunkModel
    with transaction(dsn) as session:
        query = select(Document).order_by(Document.doc_id)
        if companies is not None:
            query = query.where(Document.company_id.in_(companies))
        if stale:
            no_current = Document.doc_id.not_in(select(c.doc_id).where(c.chunker_version == CHUNKER_VERSION))
            several = Document.doc_id.in_(select(c.doc_id).group_by(c.doc_id).having(func.count(c.parser_version.distinct()) > 1))
            no_state = Document.doc_id.not_in(select(DocumentIndexStateModel.doc_id))
            query = query.where(Document.doc_id.in_(select(c.doc_id)), no_current | (several & no_state))
        rows = session.scalars(query).all()
        session.expunge_all()
    yield from rows


def read_document(row: Document, store: DocumentContentStore, parser_version: str | None = None) -> SourceDocument | None:
    """The registered document with its text as this parser read it, else its newest reading; None when there is none."""
    if parser_version is None:
        return _load(row, store)
    parsed = store.lookup(row.content_key, parser_version)
    return _source(row, parser_version, parsed) if parsed else None


def _load(row: Document, store: DocumentContentStore) -> SourceDocument | None:
    """The document's parsed text from the content store, parsing its local file first when the cache has none.
    shortcut: a web-sourced document nobody parsed yet counts as unreadable; fetching it is `arp documents warm`."""
    from arp.ingestion.local_files import earlier_reading

    cached = store.latest(row.content_key) or _parse_local(row, store)
    if cached is None:
        return None
    version, parsed = cached
    if kept := earlier_reading(store, row.content_key, version):
        version, parsed = kept.parser_version, kept  # the reading the runs use (local_files.stored_reading)
    return _source(row, version, parsed)


def _source(row: Document, version: str, parsed: ParsedContent) -> SourceDocument:
    # An HTML filing has no pages: numbered text pages stand in, so a hit still says roughly where in the report it sits.
    page_breaks = parsed.page_breaks or (text_page_breaks(parsed.full_text) if is_html(row) else [])
    full_text = parsed.full_text.replace("\x00", " ")  # Postgres text cannot hold NUL; a space keeps every offset
    return SourceDocument(
        doc_id=row.doc_id, company_id=str(row.company_id), doc_type=DocType(row.doc_type), title=row.title,
        local_path=row.local_path, full_text=full_text, content_key=row.content_key, parser_version=version,
        page_breaks=page_breaks, table_spans=parsed.table_spans, chart_pages=chart_pages_of(parsed.parse_report))


def is_html(row: Document) -> bool:
    return (row.local_path or row.source_url or "").lower().split("?")[0].endswith((".htm", ".html", ".xhtml"))


def repage_row(settings: Settings, store: DocumentContentStore, row: Document) -> int:
    """Brings the page numbers of an already indexed HTML document up to its text pages (it was indexed when every
    chunk said page 1); returns how many chunks changed. Writes nothing for a document with real pages."""
    c, s = DocumentChunkModel, DocumentSectionModel
    dsn = require_dsn(settings)
    if not is_html(row):
        return 0
    with transaction(dsn) as session:
        if (session.scalar(select(func.max(c.page)).where(c.doc_id == row.doc_id)) or 1) > 1:
            return 0  # numbered already
    doc = _load(row, store)
    if doc is None:
        return 0
    starts, key, version = page_starts(doc), *_identity(doc)
    with transaction(dsn) as session:
        chunks = [{"chunk_id": cid, "page": page_at(starts, at)} for cid, at, page in session.execute(
            select(c.chunk_id, c.char_start, c.page).where(c.doc_id == doc.doc_id, c.parser_version == version)).all()
            if page != page_at(starts, at)]
        sections = [{"section_id": sid, "page_start": page_at(starts, a), "page_end": page_at(starts, max(a, b - 1))}
                    for sid, a, b in session.execute(select(s.section_id, s.char_start, s.char_end).where(
                        s.content_key == key, s.parser_version == version)).all()]
        if chunks:  # an empty list would run a bare UPDATE
            session.execute(update(c), chunks)
            session.execute(update(s), sections)
    return len(chunks)


def _parse_local(row: Document, store: DocumentContentStore):
    from arp.ingestion.local_files import parse_file_with_report, parser_version

    path = Path(row.local_path) if row.local_path else None
    if path is None or not path.is_file():
        return None
    try:
        text, page_breaks, table_spans, report = parse_file_with_report(path)
    except Exception:  # noqa: BLE001 - a file no parser reads is "unreadable", whatever the parser raised
        logger.warning("Cannot parse %s for the document index", path, exc_info=True)
        return None
    version = parser_version()  # read after the parse: a failed docling run falls back to pypdf and changes it
    parsed = store.store(
        row.content_key, key_kind="file_bytes", parser_version=version, source_suffix=path.suffix.lower(),
        byte_size=path.stat().st_size, text=text, page_breaks=page_breaks, table_spans=table_spans, parse_report=report)
    return version, parsed


# --- reading a document's sections back --------------------------------------------------------------------------


def sections_of_document(session: Session, doc_id: str) -> list[dict]:
    """The sections the document's chunks sit in, in ordinal order, with the document's chunk and hit counts.
    Only the document's current parser version (`document_index_state`); a document without a state row lists them all."""
    chunks = (select(DocumentChunkModel.section_id, func.count().label("n"))
              .where(DocumentChunkModel.doc_id == doc_id, current_parser()).group_by(DocumentChunkModel.section_id).subquery())
    hits = (select(SectionHitModel.section_id, func.count().label("n"))
            .where(SectionHitModel.doc_id == doc_id).group_by(SectionHitModel.section_id).subquery())
    s = DocumentSectionModel
    rows = session.execute(
        select(s, chunks.c.n, func.coalesce(hits.c.n, 0))
        .join(chunks, chunks.c.section_id == s.section_id).outerjoin(hits, hits.c.section_id == s.section_id)
        .order_by(s.parser_version, s.ordinal)).all()
    return [{
        "section_id": sec.section_id, "role": sec.role, "heading_path": sec.heading_path, "page_start": sec.page_start,
        "page_end": sec.page_end, "char_start": sec.char_start, "char_end": sec.char_end, "chunk_count": n,
        "confirmed_hits": confirmed} for sec, n, confirmed in rows]
