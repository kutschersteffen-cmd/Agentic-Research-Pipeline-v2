"""The Data Library (spec data-hub, slice 4): one search over documents, values, results and lists, the page of a document
or a value, hiding a document, and adding one. `authorize` (arp/api/main.py) lets viewers read and analysts write."""

from __future__ import annotations

import asyncio
import mimetypes
from datetime import datetime
from functools import cache
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from arp import catalog
from arp.api.auth import Principal, current_user
from arp.api.deps import (
    Offset,
    blob_store_dep,
    get_document_content_store,
    get_portfolio_store,
    get_reporting_store,
    get_run_store,
    get_taxonomy_store,
    read_capped,
    settings_dep,
)
from arp.api.inline_file import inline_headers
from arp.argus.documents import store_upload
from arp.config import Settings
from arp.db import models as m
from arp.db.companies import lookup
from arp.db.company_view import resolve_ref
from arp.db.runs import RunStore
from arp.db.session import require_dsn, transaction
from arp.domains.argus.public import all_datasets, list_projects
from arp.domains.data_hub.public import library_collections as collections
from arp.domains.data_hub.public import library_document as document
from arp.domains.data_hub.public import library_hidden as hidden
from arp.domains.data_hub.public import library_intake as intake
from arp.domains.data_hub.public import library_passages as passages
from arp.domains.data_hub.public import library_search as search
from arp.ingestion.originals import file_of, kind_of
from arp.job_runtime.jobs import enqueue, settings_patch
from arp.research_desk.uploads import detect_company, registry_keys
from arp.schemas.common import DocType
from arp.storage.document_store import DocumentContentStore
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore
from arp.storage.reporting_store import ReportingStore
from arp.storage.taxonomy_store import TaxonomyStore

router = APIRouter(prefix="/api/data-hub/library", tags=["data-library"])
Kind = Literal["documents", "values", "results", "lists"]
ROWS_OF_ALL, ROWS_OF_ONE = 10, 100


class LibraryAnswer(BaseModel):
    """Every kind carries its total; with `kind` only that kind carries rows. `passages` is null without a search."""

    passages: list[passages.LibraryPassage] | None
    documents: search.LibraryDocuments
    values: search.LibraryValues
    results: collections.LibraryResults
    lists: collections.LibraryLists


def _company(session: Session, ref: str | None) -> UUID | None:
    if not ref:
        return None
    found = resolve_ref(session, ref) or lookup(session, m.IdScheme.UNIVERSE, ref)  # a provisional key holds a colon: ARP:<id>
    if found is None:
        raise HTTPException(404, "Company not found")
    return found


def _datasets(settings: Settings) -> list[collections.LibraryList]:
    found = all_datasets(settings)
    names = {p.project_id: p.name for p in list_projects()} if found else {}
    return [collections.LibraryList(
        id=f"{pid}:{d.version}", kind="Argus dataset", name=f"{names.get(pid, pid)} {d.year}, version {d.version}",
        size=f"{d.counts.approved} approved values", updated_at=datetime.fromisoformat(d.created_at), used_by=[]) for pid, d in found]


@router.get("", response_model=LibraryAnswer)
def search_library(
    q: Annotated[str, Query(max_length=200)] = "",
    kind: Kind | None = None,
    company: str | None = None,
    run: str | None = None,
    status: str | None = None,
    offset: Offset = 0,
    limit: Annotated[int | None, Query(ge=1, le=ROWS_OF_ONE)] = None,
    user: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep),
    run_store: RunStore = Depends(get_run_store),
    taxonomies: TaxonomyStore = Depends(get_taxonomy_store),
    reports: ReportingStore = Depends(get_reporting_store),
    portfolios: PostgresPortfolioStore = Depends(get_portfolio_store),
    content: DocumentContentStore = Depends(get_document_content_store),
) -> LibraryAnswer:
    """One search over the four kinds, newest first; every word must be found. Without `kind` each holds its first 10 rows,
    with it up to 100 from `offset`. `status` filters `values`, `results` and, with `Hidden`, `documents` when `kind`
    names them. A list belongs to no company, so `company` leaves none. `run` (a run id) keeps what that run produced or
    cites: the documents a value of it quotes, its values and itself as the only result, with no lists and no passages;
    an unknown run is a 404."""
    words = q.split()

    def rows(of: Kind) -> int:
        return (limit or ROWS_OF_ALL) if kind is None else (limit or ROWS_OF_ONE) if kind == of else 0

    def wanted(of: Kind) -> str | None:
        return status if kind == of else None

    if kind is None:
        offset = 0
    runs, links = run_store.list_runs(), cache(lambda: catalog.used_by(run_store, reports))
    if run is not None and not any(r.run_id == run for r in runs):
        raise HTTPException(404, "Run not found")
    sources = collections.Sources() if company or run else collections.Sources(
        universes=catalog.universes(settings.runs_dir), taxonomies=taxonomies.list_all(), datasets=_datasets(settings),
        portfolios=portfolios.list_portfolios() if "holdings_reader" in user.roles else [])
    with transaction(require_dsn(settings)) as session:
        cid = _company(session, company)
        return LibraryAnswer(
            passages=passages.passages(session, content, q, company=cid) if words and kind in (None, "documents") and wanted("documents") is None and run is None else None,
            documents=search.documents(session, words, company=cid, hidden=wanted("documents") == search.HIDDEN, offset=offset, limit=rows("documents"), run=run),
            values=search.values(session, words, company=cid, status=wanted("values"), offset=offset, limit=rows("values"), run=run),
            results=collections.results(session, runs, links, words, company=cid, status=wanted("results"), offset=offset, limit=rows("results"), run=run),
            lists=collections.LibraryLists(total=0, rows=[]) if cid or run else collections.lists(
                session, sources, runs, links, words, offset=offset, limit=rows("lists")))


# --- one document, one value -------------------------------------------------------------------------------------


def _document(session: Session, doc_id: str) -> m.Document:
    row = session.get(m.Document, doc_id)
    if row is None:
        raise HTTPException(404, "Document not found")
    return row


@router.get("/documents/{doc_id}", response_model=document.LibraryDocumentPage)
def library_document(doc_id: str, settings: Settings = Depends(settings_dep),
                     content: DocumentContentStore = Depends(get_document_content_store)) -> document.LibraryDocumentPage:
    with transaction(require_dsn(settings)) as session:
        return document.document_page(session, _document(session, doc_id), content, settings.documents_dir)


@router.get("/documents/{doc_id}/file", response_class=Response)
def library_document_file(doc_id: str, settings: Settings = Depends(settings_dep), blobs=Depends(blob_store_dep)) -> Response:
    """The original file itself."""
    with transaction(require_dsn(settings)) as session:
        row = _document(session, doc_id)
        data, name = file_of(row, blobs), row.local_path or row.source_url or ""
    if data is None:
        raise HTTPException(404, "ARP does not hold this document")
    media = {"pdf": "application/pdf", "html": "text/html"}.get(kind_of(data)) or mimetypes.guess_type(name)[0] or "application/octet-stream"
    return Response(data, media_type=media, headers=inline_headers(media))


@router.get("/documents/{doc_id}/text", response_model=document.LibraryTextPage)
def library_document_text(doc_id: str, page: Annotated[int, Query(ge=1)] = 1, settings: Settings = Depends(settings_dep),
                          content: DocumentContentStore = Depends(get_document_content_store)) -> document.LibraryTextPage:
    """The stored text of one page."""
    with transaction(require_dsn(settings)) as session:
        pages = document.page_texts(session, content, _document(session, doc_id))
    if page > len(pages):
        raise HTTPException(404, "ARP has no text of this page.")
    return document.LibraryTextPage(page=page, pages=len(pages), text=pages[page - 1])


@router.get("/documents/{doc_id}/find", response_model=document.LibraryMatches)
def find_in_library_document(doc_id: str, q: Annotated[str, Query(min_length=1, max_length=200)], settings: Settings = Depends(settings_dep),
                             content: DocumentContentStore = Depends(get_document_content_store)) -> document.LibraryMatches:
    with transaction(require_dsn(settings)) as session:
        pages = document.page_texts(session, content, _document(session, doc_id))
    return document.LibraryMatches(matches=document.find_in(pages, q))


@router.get("/values/{fact_id}", response_model=document.LibraryValuePage)
def library_value(fact_id: int, settings: Settings = Depends(settings_dep)) -> document.LibraryValuePage:
    with transaction(require_dsn(settings)) as session:
        found = document.value_page(session, fact_id)
    if found is None:
        raise HTTPException(404, "Value not found")
    return found


def _set_hidden(doc_id: str, to: bool, user: Principal, settings: Settings) -> None:
    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        _document(session, doc_id)
    hidden.set_hidden(dsn, doc_id, to, user.user_id)


@router.post("/documents/{doc_id}/hide", status_code=204)
def hide_document(doc_id: str, user: Principal = Depends(current_user), settings: Settings = Depends(settings_dep)) -> None:
    """Out of the library's lists and search. It stays readable behind its values, and runs still use it."""
    _set_hidden(doc_id, True, user, settings)


@router.post("/documents/{doc_id}/show", status_code=204)
def show_document(doc_id: str, user: Principal = Depends(current_user), settings: Settings = Depends(settings_dep)) -> None:
    _set_hidden(doc_id, False, user, settings)


# --- adding ------------------------------------------------------------------------------------------------------


async def _incoming(file: UploadFile | None, url: str | None, settings: Settings) -> intake.Incoming:
    if (file is None) == (not url):
        raise HTTPException(422, "Send a file or a web address.")
    if file is not None:
        return intake.Incoming(file.filename or "", await read_capped(file, settings))
    try:
        return await intake.fetch(url, settings)
    except intake.RefusedFile as exc:
        raise HTTPException(422, str(exc)) from exc


def _detect(text: str) -> tuple[str, str] | None:
    key, _ = detect_company(text, [])
    return registry_keys().get(key.upper()) if key else None


@router.post("/documents/check", response_model=intake.DocumentCheck)
async def check_document(file: UploadFile | None = File(None), url: str | None = Form(None),
                         settings: Settings = Depends(settings_dep)) -> intake.DocumentCheck:
    """Reads the first pages of a file or web address and proposes company, kind and year. Stores nothing."""
    incoming = await _incoming(file, url, settings)
    return await asyncio.to_thread(intake.check, incoming, settings, _detect)


@router.post("/documents", status_code=202, response_model=intake.DocumentReading)
async def add_document(company_id: str = Form(...), kind: DocType = Form(...), year: int | None = Form(None, ge=1990, le=2100),
                       file: UploadFile | None = File(None), url: str | None = Form(None), settings: Settings = Depends(settings_dep),
                       content: DocumentContentStore = Depends(get_document_content_store)) -> intake.DocumentReading:
    """Stores the file with the company's others, registers it and starts reading it as a job. 422 with the reason for a file
    ARP cannot read, 409 for bytes it already has."""
    dsn = require_dsn(settings)
    with transaction(dsn) as session:
        cid = _company(session, company_id)
        if cid is None:
            raise HTTPException(422, "Choose a company.")
        key = intake.filing_key(session, cid)
    incoming = await _incoming(file, url, settings)
    try:
        reading = await asyncio.to_thread(intake.add, incoming, company_key=key, kind=kind, year=year, source_url=url or None, settings=settings,
                                          content=content, store=store_upload)
    except intake.RefusedFile as exc:
        raise HTTPException(409 if str(exc) == intake.ALREADY_HERE else 422, str(exc)) from exc
    try:
        await asyncio.to_thread(enqueue, dsn, intake.JOB, {"doc_id": reading.doc_id, "settings": settings_patch(settings)})
    except Exception:
        await asyncio.to_thread(intake.fail, dsn, reading.doc_id, intake.READ_STOPPED)
        raise
    return reading


@router.get("/documents/{doc_id}/reading", response_model=intake.DocumentReading)
def library_document_reading(doc_id: str, settings: Settings = Depends(settings_dep)) -> intake.DocumentReading:
    """How far reading an added document is; still answers after an unreadable one was taken out again."""
    found = intake.reading_of(require_dsn(settings), doc_id)
    if found is None:
        raise HTTPException(404, "ARP did not read this document here.")
    return found
