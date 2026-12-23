"""How many indexed passages a field's search terms hit (spec schema-workbench, slice 6)."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import case, func, select

from arp.core.errors import ClientInputError
from arp.db.index_state import current_parser
from arp.db.postgres_models import DocumentChunkModel as Chunk
from arp.db.session import transaction
from arp.retrieval.evidence import keywords_match, without
from arp.retrieval.sections import CHUNKER_VERSION

SAMPLES = 3
SAMPLE_CHARS = 300


def preview_hits(dsn: str, keywords: list[str], company_ids: list[str], doc_types: list[str], exclude: Sequence[str] = ()) -> dict:
    """The current chunks of these companies (and doc types) that the keywords match as `find_evidence`'s full-text stage
    matches them: the count, how many more `exclude` left out, which companies have hits and which do not, and up to 3 samples in company order."""
    match = keywords_match(keywords)
    if match is None:
        raise ClientInputError("Give at least one search term.")
    where = [Chunk.chunker_version == CHUNKER_VERSION, current_parser(Chunk), Chunk.company_id.in_(company_ids), match]
    if doc_types:
        where.append(Chunk.doc_type.in_(doc_types))
    order = case({cid: i for i, cid in reversed(list(enumerate(company_ids)))}, value=Chunk.company_id)
    with transaction(dsn) as s:
        chunks = matched = s.scalar(select(func.count()).where(*where)) or 0
        if exclude:
            where += without(exclude)
            chunks = s.scalar(select(func.count()).where(*where)) or 0
        with_hits = set(s.scalars(select(Chunk.company_id).where(*where).distinct()))
        samples = s.execute(select(Chunk.company_id, Chunk.doc_id, Chunk.page, func.left(Chunk.text, SAMPLE_CHARS))
                            .where(*where).order_by(order, Chunk.doc_id, Chunk.page, Chunk.char_start).limit(SAMPLES)).all()
    return {
        "chunks": chunks,
        "excluded": matched - chunks,
        "companies_with_hits": len(with_hits),
        "companies_without_hits": [c for c in dict.fromkeys(company_ids) if c not in with_hits],
        "samples": [{"company_id": c, "doc_id": d, "page": p, "text": t} for c, d, p, t in samples],
    }
