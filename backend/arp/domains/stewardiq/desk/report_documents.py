"""The reference documents of the reports (spec `uk-stewardship-report`, slice 2): earlier reports, policies and notes on what
we did. They are kept apart from the documents of the RFP answers, because a note must not become an answer to an investor."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from datetime import date
from pathlib import PurePath
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field
from sqlalchemy import func, select

from arp.db import models as m
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import transaction
from arp.db.table_versions import kept
from arp.domains.stewardiq.desk.lists import DeskError
from arp.domains.stewardiq.desk.uk_code_notes import Vocabulary, vocabulary
from arp.platform.storage.document_blob_store import upload_or_fail
from arp.rfp import documents as rfp_documents
from arp.rfp.documents import RefDoc
from arp.schemas.common import DocType, SourceDocument

NAMESPACE = "uk_code_documents"
DocumentKind = Literal["last_report", "statement", "policy", "activity", "other"]


class ReportDocumentLine(BaseModel):
    id: str
    name: str
    kind: DocumentKind | None  # null for a document of the RFP answers
    day: date
    pages: int | None  # null for Word
    uploaded_by: str
    from_: Literal["report", "rfp"] = Field(serialization_alias="from")


class ReportDocuments(BaseModel):
    documents: list[ReportDocumentLine]
    approved_answers: int


class StoredDocument(BaseModel):
    name: str
    kind: DocumentKind
    day: date
    uploaded_by: str
    content_key: str
    text: str
    page_breaks: list[int]


class Documents:
    def __init__(self, dsn: str) -> None:
        self.dsn = dsn
        self._repo = JsonDocumentRepo(dsn, NAMESPACE)

    def all(self) -> ReportDocuments:
        own = [_line(key, doc) for key, doc in self._repo.list_items("text")]
        with transaction(self.dsn) as s:
            answers = s.scalar(select(func.count()).select_from(m.RfpLibraryEntry).where(m.RfpLibraryEntry.status == "active"))
            rfp = [ReportDocumentLine(id=str(d.id), name=d.title, kind=None, day=d.document_date, pages=d.pages, uploaded_by=d.uploaded_by, from_="rfp")
                   for d in map(rfp_documents.doc_out, s.scalars(_active_rfp()))]
        return ReportDocuments(documents=[*sorted(own, key=lambda d: (-d.day.toordinal(), d.name.lower(), d.id)), *rfp], approved_answers=answers)

    def add(self, name: str, data: bytes, parsed: tuple[str, list[int]], kind: DocumentKind, day: date, by: str, blobs) -> ReportDocumentLine:
        text, page_breaks = parsed
        content_key = hashlib.sha256(data).hexdigest()
        upload_or_fail(blobs, content_key, data)
        document = StoredDocument(name=PurePath(name).name, kind=kind, day=day, uploaded_by=by, content_key=content_key, text=text, page_breaks=page_breaks)
        key, stored = uuid4().hex, document.model_dump(mode="json")
        self._repo.put(key, stored)
        return _line(key, stored)

    def remove(self, document_id: str) -> None:
        if not self._repo.delete(document_id):
            raise DeskError(404, "Document not found.")

    def last_report(self, year: int) -> RefDoc | None:
        """The newest earlier report from before the end of `year`."""
        earlier = [d for d in self._stored() if d.kind == "last_report" and d.day < date(year, 12, 31)]
        return _ref(1, max(earlier, key=lambda d: d.day), priority=1) if earlier else None

    def to_draft_from(self) -> list[RefDoc]:
        """Our own documents, then those of the RFP answers in their order, numbered for one run. An earlier report is never
        among them, also not as a copy: what it says about its year is not true for this one."""
        stored = self._stored()
        past = {d.content_key for d in stored if d.kind == "last_report"}
        own = [_ref(0, d, priority=1) for d in stored if d.content_key not in past]
        with transaction(self.dsn) as s:
            rfp = [rfp_documents.ref_doc(d) for d in s.scalars(_active_rfp()) if d.content_key not in past]
        return [_numbered(n, d) for n, d in enumerate([*own, *(replace(d, priority=d.priority + 1) for d in rfp)], 1)]

    def _stored(self) -> list[StoredDocument]:
        return [StoredDocument.model_validate(doc) for _, doc in self._repo.list_items()]


@kept
def our_words(dsn: str) -> Vocabulary:
    """How all documents of the reports and those of the RFP answers put things."""
    own = [doc["text"] for _, doc in JsonDocumentRepo(dsn, NAMESPACE).list_items()]
    with transaction(dsn) as s:
        return vocabulary([*own, *(rfp_documents.ref_doc(d).source.full_text for d in s.scalars(_active_rfp()))])


def _active_rfp():
    d = m.RfpReferenceDocument
    return select(d).where(d.status == "active").order_by(d.priority, d.id)


def _line(key: str, doc: dict) -> ReportDocumentLine:
    pages = len(doc["page_breaks"]) if doc["name"].lower().endswith(".pdf") else None
    return ReportDocumentLine(id=key, pages=pages, from_="report", **{k: doc[k] for k in ("name", "kind", "day", "uploaded_by")})


def _ref(number: int, d: StoredDocument, priority: int) -> RefDoc:
    source = SourceDocument(doc_id=f"rfpdoc-{number}", company_id="rfp", doc_type=DocType.OTHER, title=d.name, full_text=d.text, page_breaks=d.page_breaks)
    return RefDoc(number, d.name, priority, date.max, source)


def _numbered(number: int, d: RefDoc) -> RefDoc:
    return replace(d, id=number, source=d.source.model_copy(update={"doc_id": f"rfpdoc-{number}"}))
