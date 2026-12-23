"""Draft an extraction schema from a document (spec schema-from-document) or from a description (spec schema-workbench-a, slice 2)."""

from __future__ import annotations

import asyncio
from io import BytesIO
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import get_run_store, read_capped, settings_dep
from arp.api.inline_file import inline_headers
from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.db.runs import RunStore
from arp.extraction.schema_drafts import (
    DraftStateError,
    DraftStore,
    fail_if_running,
    read_document,
    schema_id_of,
    start_draft,
    stop,
    store_document,
)
from arp.extraction.schema_from_document import KINDS
from arp.job_runtime.jobs import enqueue_other
from arp.schemas.datapoints import DataPointSchema

router = APIRouter(prefix="/api/extraction", tags=["extraction"])

MAX_PAGES = 800
MAX_FOCUS = 500
MAX_DESCRIPTION = 4_000
_CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".html": "text/html",
    ".htm": "text/html",
}


class DraftStarted(BaseModel):
    draft_id: str
    run_id: str
    schema_id: str


class DescriptionDraft(BaseModel):
    name: str
    text: str = Field(description="What the person wants to know from the reports; at most 4,000 characters.")


class DraftRow(BaseModel):
    draft_id: str
    name: str
    schema_id: str
    status: Literal["running", "done", "failed"]
    message: str | None
    created_at: str


class DraftList(BaseModel):
    drafts: list[DraftRow]


class DraftProgress(BaseModel):
    windows_done: int
    windows_total: int


class DraftDocument(BaseModel):
    document_id: str
    title: str
    suffix: str = Field(description="The file type, with its dot; with the title it is the name as uploaded.")
    pages: int | None


class DraftReport(BaseModel):
    windows: int
    proposed: int
    dropped_unverified: int
    merged: int
    cut: int
    truncated: bool
    fields: int


class Draft(BaseModel):
    draft_id: str
    run_id: str
    name: str
    schema_id: str
    status: Literal["running", "done", "failed", "saved"]
    message: str | None
    progress: DraftProgress | None
    document: DraftDocument | None = Field(description="None for a draft from a description.")
    text: str | None = Field(default=None, description="The description it was drafted from.")
    kind: str
    focus: str | None
    report: DraftReport | None
    schema_: DataPointSchema | None = Field(default=None, alias="schema")  # `schema` is a BaseModel attribute


class DraftSaved(BaseModel):
    schema_id: str


class SchemaSource(BaseModel):
    draft_id: str
    file_name: str


class DraftSavedAnswer(BaseModel):
    draft_id: str
    status: Literal["saved"]
    saved_schema_id: str


def _drafts(settings: Settings = Depends(settings_dep)) -> DraftStore:
    return DraftStore(settings.postgres_dsn)


def _draft(drafts: DraftStore, draft_id: str) -> dict:
    record = drafts.get(draft_id)
    if record is None:
        raise HTTPException(404, "Draft not found.")
    return record


def _file_name(document: dict) -> str:
    """The name of the file as it was uploaded."""
    return document["title"] + document["suffix"]


def _page_count(data: bytes) -> int:
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise HTTPException(422, "This PDF cannot be read.")
        return len(reader.pages)
    except (PyPdfError, ValueError, OSError, KeyError):
        raise HTTPException(422, "This PDF cannot be read.") from None


def _registered(settings: Settings, schema_id: str) -> bool:
    try:
        SchemaRegistry(settings.postgres_dsn).get(schema_id)
    except KeyError:
        return False
    return True


def named_schema_id(name: str) -> str:
    """The id of a new schema with this name; 422 when the name has no letter or digit."""
    schema_id = schema_id_of(name)
    if schema_id == "sch_":
        raise HTTPException(422, "Give the schema a name.")
    return schema_id


def refuse_taken_id(settings: Settings, schema_id: str) -> None:
    """409 when a schema or an open draft has this id."""
    if DraftStore(settings.postgres_dsn).holds_schema_id(schema_id) or _registered(settings, schema_id):
        raise HTTPException(409, f"A schema with id {schema_id} exists. Choose another name.")


def _start(data: bytes, file_name: str, name: str, kind: str, focus: str | None,
           settings: Settings, run_store: RunStore, principal: Principal) -> dict:
    """The checks of a new draft, in the order the spec gives them, then the stored file, draft and run. Blocking."""
    suffix = Path(file_name).suffix.lower()
    if suffix not in _CONTENT_TYPES:
        raise HTTPException(415, "Upload a PDF, DOCX or HTML file.")
    schema_id = named_schema_id(name)
    if kind not in KINDS:
        raise HTTPException(422, "Kind must be criteria or disclosures.")
    if focus and len(focus) > MAX_FOCUS:
        raise HTTPException(422, f"Focus is limited to {MAX_FOCUS} characters.")
    refuse_taken_id(settings, schema_id)
    pages = _page_count(data) if suffix == ".pdf" else None
    if pages is not None and pages > MAX_PAGES:
        raise HTTPException(422, f"This PDF has {pages} pages; the limit is {MAX_PAGES}. Split it or use Focus.")
    return start_draft(settings, run_store, started_by=(principal.user_id, principal.name), record={
        "name": name.strip(), "schema_id": schema_id, "kind": kind, "focus": focus or None, "author": principal.user_id,
        "document": store_document(settings, data, file_name, pages),
    })


def _start_from_text(body: DescriptionDraft, settings: Settings, run_store: RunStore, principal: Principal) -> dict:
    """The checks of a described draft, then the draft and its run. Blocking."""
    schema_id = named_schema_id(body.name)
    if not body.text.strip():
        raise HTTPException(422, "Describe what you want to know.")
    if len(body.text) > MAX_DESCRIPTION:
        raise HTTPException(422, f"The description is limited to {MAX_DESCRIPTION} characters.")
    refuse_taken_id(settings, schema_id)
    return start_draft(settings, run_store, started_by=(principal.user_id, principal.name), record={
        "name": body.name.strip(), "schema_id": schema_id, "kind": "description", "focus": None, "author": principal.user_id,
        "document": None, "text": body.text,
    })


async def _enqueue(record: dict, settings: Settings, run_store: RunStore) -> DraftStarted:
    try:
        await asyncio.to_thread(enqueue_other, run_store, "schema_draft", record["run_id"], settings, {"draft_id": record["draft_id"]})
    except Exception:  # no job: nothing would ever end the draft
        await asyncio.to_thread(fail_if_running, settings, run_store, record["draft_id"], "Drafting could not be started. Start it again.")
        raise
    return DraftStarted(draft_id=record["draft_id"], run_id=record["run_id"], schema_id=record["schema_id"])


@router.post("/schemas/draft-from-document", response_model=DraftStarted, status_code=202)
async def draft_from_document(
    file: UploadFile = File(...),
    name: str = Form(""),
    kind: str = Form(""),
    focus: str | None = Form(None),
    settings: Settings = Depends(settings_dep),
    run_store: RunStore = Depends(get_run_store),
    principal: Principal = Depends(require_role("analyst")),
) -> DraftStarted:
    """Stores the file and starts drafting a schema from it; the draft is read at /schema-drafts/{draft_id}."""
    data = await read_capped(file, settings)
    record = await asyncio.to_thread(
        _start, data, file.filename or "document", name, kind, focus, settings, run_store, principal)
    return await _enqueue(record, settings, run_store)


@router.post("/schemas/draft-from-text", response_model=DraftStarted, status_code=202)
async def draft_from_text(
    body: DescriptionDraft, settings: Settings = Depends(settings_dep), run_store: RunStore = Depends(get_run_store),
    principal: Principal = Depends(require_role("analyst")),
) -> DraftStarted:
    """Starts drafting a schema from a description; the draft is read at /schema-drafts/{draft_id}."""
    record = await asyncio.to_thread(_start_from_text, body, settings, run_store, principal)
    return await _enqueue(record, settings, run_store)


@router.get("/schema-drafts", response_model=DraftList)
def list_drafts(drafts: DraftStore = Depends(_drafts), principal: Principal = Depends(current_user)) -> DraftList:
    """The caller's drafts that are drafting, ready or failed, newest first."""
    return DraftList(drafts=[DraftRow.model_validate(r) for r in drafts.items() if r["author"] == principal.user_id and r["status"] != "saved"])


@router.get("/schema-drafts/{draft_id}", response_model=Draft)
def get_draft(draft_id: str, drafts: DraftStore = Depends(_drafts)) -> Draft:
    return Draft.model_validate(_draft(drafts, draft_id))


@router.get("/schema-drafts/{draft_id}/document")
def get_draft_document(draft_id: str, settings: Settings = Depends(settings_dep), drafts: DraftStore = Depends(_drafts)) -> Response:
    try:
        document = drafts.document_of(draft_id)
    except KeyError:
        raise HTTPException(404, "Draft not found.") from None
    if document is None:
        raise HTTPException(404, "This draft was written from a description.")
    name = _file_name(document)
    fallback = name.encode("ascii", "replace").decode().replace("?", "_").replace('"', "")  # headers are latin-1
    return Response(
        read_document(settings, document), media_type=_CONTENT_TYPES[document["suffix"]],
        headers=inline_headers(
            _CONTENT_TYPES[document["suffix"]], f"inline; filename=\"{fallback}\"; filename*=UTF-8''{quote(name)}"),
    )


@router.get("/schemas/{schema_id}/source", response_model=SchemaSource | None)
def get_schema_source(
    schema_id: str, settings: Settings = Depends(settings_dep), drafts: DraftStore = Depends(_drafts),
) -> SchemaSource | None:
    """The uploaded file the schema was drafted from, null for a schema made another way."""
    if not _registered(settings, schema_id):
        raise HTTPException(404, "Schema not found")
    draft = drafts.source_of(schema_id)
    return SchemaSource(draft_id=draft["draft_id"], file_name=_file_name(draft["document"])) if draft else None


@router.post("/schema-drafts/{draft_id}/cancel", response_model=Draft)
def cancel_draft(
    draft_id: str, settings: Settings = Depends(settings_dep), run_store: RunStore = Depends(get_run_store),
    drafts: DraftStore = Depends(_drafts), _principal: Principal = Depends(require_role("analyst")),
) -> Draft:
    """Stops a draft that is still being written, whoever started it; answers the draft, now failed with `Stopped.`"""
    _draft(drafts, draft_id)
    try:
        return Draft.model_validate(stop(settings, run_store, draft_id))
    except DraftStateError:
        raise HTTPException(409, "Only a running draft can be stopped.") from None


@router.post("/schema-drafts/{draft_id}/saved", response_model=DraftSavedAnswer)
def mark_draft_saved(
    draft_id: str, body: DraftSaved, settings: Settings = Depends(settings_dep), drafts: DraftStore = Depends(_drafts),
    _principal: Principal = Depends(require_role("analyst")),
) -> DraftSavedAnswer:
    """The editor saved the draft as this schema; the draft is not offered again."""
    if _draft(drafts, draft_id)["status"] != "done":
        raise HTTPException(409, "Only a finished draft can be saved.")
    if not _registered(settings, body.schema_id):
        raise HTTPException(422, f"Schema {body.schema_id} is not registered.")
    drafts.move(draft_id, "saved", saved_schema_id=body.schema_id)
    return DraftSavedAnswer(draft_id=draft_id, status="saved", saved_schema_id=body.schema_id)
