"""The reference documents of the UK Stewardship Code report (spec `uk-stewardship-report`, slice 2). Reading needs a viewer and
changing an analyst, through the router-level `authorize`."""

from __future__ import annotations

import asyncio
from datetime import date

from fastapi import APIRouter, Depends, File, Form, UploadFile

from arp.api.auth import Principal, current_user
from arp.api.deps import blob_store_dep, read_capped, settings_dep
from arp.config import Settings
from arp.db.session import require_dsn
from arp.domains.stewardiq.desk.report_documents import DocumentKind, Documents, ReportDocumentLine, ReportDocuments
from arp.rfp.documents import parse

router = APIRouter(prefix="/api/engagement/desk/report-documents", tags=["engagement"])


def _documents(settings: Settings = Depends(settings_dep)) -> Documents:
    return Documents(require_dsn(settings))


@router.get("")
def list_report_documents(documents: Documents = Depends(_documents)) -> ReportDocuments:
    return documents.all()


@router.post("", status_code=201)
async def upload_report_document(
    file: UploadFile = File(...), kind: DocumentKind = Form(...), day: date = Form(...), documents: Documents = Depends(_documents),
    user: Principal = Depends(current_user), blobs=Depends(blob_store_dep), settings: Settings = Depends(settings_dep),
) -> ReportDocumentLine:
    name, data = file.filename or "", await read_capped(file, settings)
    parsed = await asyncio.to_thread(parse, name, data)  # 400 for a wrong type or a scan
    return await asyncio.to_thread(documents.add, name, data, parsed, kind, day, user.name, blobs)


@router.delete("/{document_id}", status_code=204)
def delete_report_document(document_id: str, documents: Documents = Depends(_documents)) -> None:
    documents.remove(document_id)
