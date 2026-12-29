"""The original SEC filing behind a vote document (spec proxy-desk, slice 1): the stored HTML, made safe to show, with
an anchor per page and the quote of a fact marked. It is never fetched here."""

from __future__ import annotations

from sqlalchemy.orm import Session

from arp.db.postgres_models import VoteDocumentModel, VoteGovernanceFactModel
from arp.domains.stewardiq.vote_store import NotFound
from arp.ingestion.html_page import page_html, with_quote
from arp.ingestion.originals import edgar_content_key
from arp.platform.storage.document_blob_store import LocalBlobStore
from arp.storage.document_store import DocumentContentStore

__all__ = ["NOT_STORED", "page_html", "quote_of", "raw_filing", "with_quote"]

NOT_STORED = "The original document is not stored"


def raw_filing(s: Session, document_id: str, blobs: LocalBlobStore, contents: DocumentContentStore) -> bytes:
    """The stored bytes of a document: under its own hash, or under the hash the document registry names for its URL."""
    doc = s.get(VoteDocumentModel, document_id)
    if doc is None:
        raise NotFound(f"Unknown document {document_id}")
    key = doc.sha256 if blobs.exists(doc.sha256) else _registered_key(doc.source_url, contents)
    if key is None or not blobs.exists(key):
        raise NotFound(NOT_STORED)
    raw = blobs.get(key)
    if b"<html" not in raw[:5000].lower():
        raise NotFound(NOT_STORED)
    return raw


def _registered_key(source_url: str | None, contents: DocumentContentStore) -> str | None:
    """The blob key of an EDGAR filing, by the content key its accession number and file name give."""
    content_key = edgar_content_key(source_url or "")
    if content_key is None:
        return None
    ref = contents.list_documents_by_content_keys([content_key]).get(content_key)
    return ref.storage_uri.rsplit("/", 1)[-1] if ref and ref.storage_uri else None


def quote_of(s: Session, fact_id: str) -> str | None:
    fact = s.get(VoteGovernanceFactModel, fact_id)
    if fact is None:
        raise NotFound(f"Unknown fact {fact_id}")
    return fact.quote
