"""Which parser version of a document an unpinned read sees (spec evidence-reindex, D2).

`document_index_state` names it per document; a document without a row keeps every version readable."""

from __future__ import annotations

from sqlalchemy import ColumnElement, exists, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from arp.db.postgres_models import DocumentChunkModel, DocumentIndexStateModel


def current_parser(chunk: type[DocumentChunkModel] = DocumentChunkModel) -> ColumnElement[bool]:
    """True for a chunk whose document has no state row, or whose parser version is the state's."""
    state = DocumentIndexStateModel
    return ~exists().where(state.doc_id == chunk.doc_id, state.parser_version != chunk.parser_version)


def mark_current(session: Session, doc_id: str, parser_version: str) -> None:
    """The document is read under this parser version from now on."""
    stmt = insert(DocumentIndexStateModel).values(doc_id=doc_id, parser_version=parser_version)
    session.execute(stmt.on_conflict_do_update(
        index_elements=["doc_id"], set_={"parser_version": parser_version, "indexed_at": func.now()}))
