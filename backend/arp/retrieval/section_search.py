"""Full-text search over the stored document chunks (spec agent-strata-reads, D1): the `search_sections` read.

No model call, over `document_chunks.tsv`, newest chunker version, and a document's current parser version only.
A query in web-search syntax goes to `websearch_to_tsquery`. A plain query is one clause per content word (its UK/US
spellings and stems), ANDed; when no chunk holds every word, the chunks that hold the rarest words come back (spec
desk-retrieval-quality)."""

from __future__ import annotations

import math
from typing import Literal, NamedTuple

from pydantic import BaseModel, Field
from sqlalchemy import Numeric, Select, case, cast, func, literal, select
from sqlalchemy.dialects.postgresql import REGCONFIG, aggregate_order_by
from sqlalchemy.orm import Session

from arp.config import get_settings
from arp.db.companies import company_for, lookup
from arp.db.index_state import current_parser
from arp.db.postgres_models import DocumentChunkModel as Chunk
from arp.db.postgres_models import DocumentSectionModel as Section
from arp.db.session import transaction
from arp.platform.semantic.query_engine import check_company_ids, split_company_id
from arp.retrieval.evidence import _content_words, _word_terms
from arp.retrieval.financial_tokens import uk_us_variants
from arp.retrieval.sections import CHAT_ONLY_PREFIX, CHUNKER_VERSION
from arp.schemas.common import DocType

MAX_COMPANIES = 50
MAX_LIMIT = 50


class SearchSectionsRequest(BaseModel):
    query: str = Field(min_length=1, max_length=200, description="Plain words (all must match, else the rarest ones do) or web-search syntax: quotes, OR, -word.")
    company_ids: list[str] | None = Field(None, max_length=MAX_COMPANIES,
                                          description="Company UUIDs or typed ids (ISIN:...); null or [] = all.")
    doc_types: list[DocType] | None = Field(None, description="Only these document types; null or [] = all.")
    limit: int = Field(10, ge=1, le=MAX_LIMIT)


class SectionHit(BaseModel):
    chunk_id: str
    doc_id: str
    company_id: str
    doc_type: str
    section_id: str
    heading: str
    heading_path: list[str]
    page: int
    text: str = Field(description="The chunk, not the whole section.")
    rank: float = Field(description="`ts_rank_cd` of the chunk. Hits come best first; with `match` `any` the order follows word rarity first, so `rank` need not fall.")


class SearchSectionsResponse(BaseModel):
    hits: list[SectionHit]
    unmapped_ids: list[str] = Field(description="Requested company ids that name no company; they match nothing.")
    match: Literal["all", "any", "syntax"] = Field(
        description="`all`: every word is in each hit. `any`: no chunk held every word, so the hits hold some of them. "
                    "`syntax`: the query used web-search syntax.")


def _canonical(s: Session, raw: str) -> str | None:
    scheme, value = split_company_id(raw)
    found = company_for(s, issuer_key=value, issuer_scheme="INTERNAL") if scheme is None else lookup(s, scheme, value)
    return None if found is None else str(found)


def _plain_words(query: str) -> list[str] | None:
    """The distinct content words of a query without web-search syntax (`"`, `or`, `-word`); None for any other query."""
    if '"' in query or any(t.lower() == "or" or t.startswith("-") for t in query.split()):
        return None
    return list(dict.fromkeys(_content_words(query))) or None


def _clause(word: str) -> str:
    """One word as a tsquery: its UK/US spellings, and `<stem>:*` for each stem of each spelling."""
    return "(" + " | ".join(sorted({t for spelling in uk_us_variants(word) for t in _word_terms(spelling)})) + ")"


def _tsquery(text: str):
    return func.to_tsquery(cast("simple", REGCONFIG), text)


def _syntax_query(text: str):
    return func.websearch_to_tsquery(cast("simple", REGCONFIG), text)


def _rows(s: Session, where: list, query, limit: int, score=None):
    rank = func.round(cast(func.ts_rank_cd(Chunk.tsv, query), Numeric), 6)
    stmt = (select(Chunk, Section.heading, Section.heading_path, rank.label("rank"))
            .join(Section, Section.section_id == Chunk.section_id)
            .where(*where, Chunk.tsv.op("@@")(query)))
    order = [rank.desc(), Chunk.chunk_id] if score is None else [score.desc(), rank.desc(), Chunk.chunk_id]
    return s.execute(stmt.order_by(*order).limit(limit)).all()


def _rarity_score(s: Session, where: list, clauses: list):
    """Sum, over the clauses a chunk matches, of ln(N / n): N chunks the read may return, n of them matching the clause."""
    counts = s.execute(select(func.count(), *(func.count().filter(Chunk.tsv.op("@@")(c)) for c in clauses))
                       .select_from(Chunk).join(Section, Section.section_id == Chunk.section_id).where(*where)).one()
    total = counts[0]
    return sum((case((Chunk.tsv.op("@@")(c), round(math.log(total / n), 6)), else_=0)
                for c, n in zip(clauses, counts[1:], strict=True) if n), literal(0))


def _current() -> list:
    """The chunks a search may return: newest chunker, a document's current parser, no chat-only upload."""
    return [Chunk.chunker_version == CHUNKER_VERSION, current_parser(Chunk), ~Chunk.company_id.startswith(CHAT_ONLY_PREFIX, autoescape=True)]


def _scope(s: Session, req: SearchSectionsRequest, without_docs: Select | None) -> tuple[list | None, list[str]]:
    """The conditions of the request without its words, and the company ids that name no company. No conditions when none of
    the requested companies exists."""
    where, unmapped = _current(), []
    if req.company_ids:
        resolved = {raw: _canonical(s, raw) for raw in req.company_ids}
        unmapped = [raw for raw, cid in resolved.items() if cid is None]
        company_filter = [cid for cid in resolved.values() if cid is not None]
        if not company_filter:
            return None, unmapped
        where.append(Chunk.company_id.in_(company_filter))
    if without_docs is not None:
        where.append(Chunk.doc_id.not_in(without_docs))
    if req.doc_types:
        where.append(Chunk.doc_type.in_([str(t) for t in req.doc_types]))
    return where, unmapped


def count_sections(req: SearchSectionsRequest, without_docs: Select | None = None) -> int:
    """How many chunks hold the request's words, whatever its `limit`: every word of a plain query, or the web-search syntax."""
    check_company_ids(req.company_ids or [])
    words = _plain_words(req.query)
    query = _syntax_query(req.query) if words is None else _tsquery(" & ".join(_clause(w) for w in words))
    with transaction(get_settings().postgres_dsn) as s:
        where, _ = _scope(s, req, without_docs)
        if where is None:
            return 0
        return s.scalar(select(func.count()).select_from(Chunk).join(Section, Section.section_id == Chunk.section_id)
                        .where(*where, Chunk.tsv.op("@@")(query)))


class IndexedDocument(NamedTuple):
    parser_version: str  # the reading the search looks through
    head: str


def indexed_documents(company_id: str, *, head_chars: int = 3000) -> dict[str, IndexedDocument]:
    """doc_id -> the reading and the text of its first `head_chars`, for each document of the company that `search_sections` looks through."""
    head = func.string_agg(Chunk.text, aggregate_order_by(literal(" "), Chunk.char_start)).filter(Chunk.char_start < head_chars)
    with transaction(get_settings().postgres_dsn) as s:
        rows = s.execute(select(Chunk.doc_id, func.max(Chunk.parser_version), head)
                         .where(*_current(), Chunk.company_id == company_id).group_by(Chunk.doc_id))
        return {doc_id: IndexedDocument(version, text or "") for doc_id, version, text in rows}


def search_sections(req: SearchSectionsRequest, *, without_docs: Select | None = None) -> SearchSectionsResponse:
    """`without_docs`: a select of the document ids to leave out (the Data Library's hidden documents)."""
    check_company_ids(req.company_ids or [])
    with transaction(get_settings().postgres_dsn) as s:
        words = _plain_words(req.query)
        where, unmapped = _scope(s, req, without_docs)
        if where is None:
            return SearchSectionsResponse(hits=[], unmapped_ids=unmapped, match="syntax" if words is None else "all")
        if words is None:
            match, rows = "syntax", _rows(s, where, _syntax_query(req.query), req.limit)
        else:
            clauses = [_clause(w) for w in words]
            match, rows = "all", _rows(s, where, _tsquery(" & ".join(clauses)), req.limit)
            if not rows and len(clauses) > 1:
                match, parts = "any", [_tsquery(c) for c in clauses]
                rows = _rows(s, where, _tsquery(" | ".join(clauses)), req.limit, _rarity_score(s, where, parts))
        hits = [SectionHit(chunk_id=c.chunk_id, doc_id=c.doc_id, company_id=c.company_id, doc_type=c.doc_type,
                           section_id=c.section_id, heading=heading, heading_path=path, page=c.page, text=c.text,
                           rank=float(r))
                for c, heading, path, r in rows]
    return SearchSectionsResponse(hits=hits, unmapped_ids=unmapped, match=match)
