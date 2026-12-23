"""The documents a project reads: the register's rows of its document kinds, and an upload that counts at once
(spec argus-project-screens, decision 5)."""

from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from pydantic import BaseModel
from sqlalchemy import select

from arp.db.companies import normalise_identifier, universe_id
from arp.db.models import CompanyIdentifier, Document, IdScheme
from arp.db.session import transaction
from arp.planning.doc_routing import with_same_kinds
from arp.schemas.common import DocType
from arp.storage.document_store import DocumentContentStore, derive_doc_id


class ProjectDocument(NamedTuple):
    company_id: str
    doc_id: str
    first_seen_at: datetime


class StoredDocument(BaseModel):
    doc_id: str
    company_id: str
    doc_type: DocType
    title: str


def documents_of(company_ids: list[str], kinds: list[DocType]) -> list[ProjectDocument]:
    """The registered documents of these companies; `kinds` empty means every kind."""
    query = select(Document.company_id, Document.doc_id, Document.first_seen_at).where(
        Document.company_id.in_([uuid.UUID(i) for i in company_ids]))
    if kinds:
        query = query.where(Document.doc_type.in_([str(k) for k in with_same_kinds(kinds)]))
    with transaction() as session:
        return [ProjectDocument(str(company), doc_id, seen) for company, doc_id, seen in session.execute(query)]


def companies_with_document(company_ids: list[str], kinds: list[DocType]) -> set[str]:
    return {d.company_id for d in documents_of(company_ids, kinds)}


def register_upload(company_id: str, doc_type: DocType, path: Path, content: DocumentContentStore) -> StoredDocument:
    """The document row of a file just stored in its company's folder, so it counts before any run has read it."""
    folder = path.parent.parent.name
    with transaction() as session:
        if universe_id(session, uuid.UUID(company_id)) is None:  # else the folder's name would register as a new company
            session.add(CompanyIdentifier(company_id=uuid.UUID(company_id), scheme=str(IdScheme.UNIVERSE),
                                          value=normalise_identifier(IdScheme.UNIVERSE, folder)))
    key = content.content_key_for_file(path)
    doc_id = content.register_document(
        doc_id=derive_doc_id(folder, doc_type.value, key), company_id=folder, doc_type=doc_type.value, content_key=key,
        title=path.name, local_path=str(path), source_url=None)
    return StoredDocument(doc_id=doc_id, company_id=company_id, doc_type=doc_type, title=path.name)
