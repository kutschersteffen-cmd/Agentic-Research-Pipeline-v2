"""Research Desk: chats with a scope (companies, saved universes, runs), each question answered in the background
from the scope's stored reports (spec research-desk-wave1, slice 1). A chat is visible to its owner only."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import Integer, cast, delete, func, select, update
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.exc import IntegrityError

from arp.api.auth import Principal, require_role
from arp.api.deps import get_llm_client, get_run_store
from arp.argus.documents import store_upload
from arp.catalog import universe_label
from arp.config import get_settings
from arp.core.safe_path import UnsafeIdentifierError, safe_id
from arp.db import models as m
from arp.db.session import require_dsn, transaction
from arp.job_runtime.jobs import enqueue, settings_patch
from arp.research_desk import uploads
from arp.research_desk.companies import KnownCompany, known_companies, named_companies
from arp.research_desk.turn import (
    STAGES,
    company_names,
    fail_turn,
    report_files,
    review_values,
    risk_counts,
    scope_companies,
    xbrl_facts,
)
from arp.schemas.common import DocType

router = APIRouter(prefix="/api/desk", tags=["desk"])
_analyst = require_role("analyst")
MAX_SCOPE = 50
MAX_QUESTION_CHARS = 2000
MAX_RUNNING_PER_USER = 3
BUSY = "A question is already running in this chat."


class DeskChatIn(BaseModel):
    title: str | None = None


class DeskChatCreated(BaseModel):
    id: int
    title: str
    created_at: datetime


class DeskChatListItem(BaseModel):
    id: int
    title: str
    updated_at: datetime
    turns: int
    question: str | None
    companies: list[str]


class DeskScopeItemIn(BaseModel):
    kind: Literal["company", "universe", "run", "upload"]
    ref: str


class DeskScopeIn(BaseModel):
    items: list[DeskScopeItemIn]


class DeskScopeItem(BaseModel):
    kind: str
    ref: str
    label: str


class DeskScopeOut(BaseModel):
    scope: list[DeskScopeItem]


class DeskUploadOut(BaseModel):
    id: int
    filename: str
    size_bytes: int
    status: str
    error: str | None
    detected_company_id: str | None
    detected_company_name: str | None
    detection: str
    saved_company_id: str | None
    saved_company_name: str | None
    saved_at: datetime | None
    created_at: datetime


class DeskUploadSaveIn(BaseModel):
    company_id: str | None = None
    doc_type: DocType = DocType.OTHER


class DeskTurnSummary(BaseModel):
    id: int
    question: str
    mode: str
    status: str
    created_at: datetime


class DeskChatOut(BaseModel):
    id: int
    title: str
    created_at: datetime
    scope: list[DeskScopeItem]
    turns: list[DeskTurnSummary]


class DeskCompany(BaseModel):
    company_id: str
    name: str
    reports: int
    reviewed_values: int
    risk_factors: int
    xbrl_first_year: int | None
    xbrl_last_year: int | None


class DeskCompanies(BaseModel):
    total: int
    items: list[DeskCompany]


class DeskQuestionIn(BaseModel):
    question: str


class DeskNamedCompany(BaseModel):
    company_id: str
    name: str


class DeskAmbiguousName(BaseModel):
    term: str
    companies: list[DeskNamedCompany]


class DeskQuestionScope(BaseModel):
    """The companies a question reads. `named` is false when it names none: `companies` then holds the ones with a
    report, at most as many as a scope takes, out of `total`."""

    named: bool
    companies: list[DeskNamedCompany]
    ambiguous: list[DeskAmbiguousName]
    total: int


class DeskTurnIn(BaseModel):
    question: str
    mode: Literal["quick", "thorough"] = "quick"


class DeskTurnStarted(BaseModel):
    turn_id: int


class DeskStage(BaseModel):
    name: str
    status: str
    ms: int | None
    detail: dict | None


class DeskTurnOut(BaseModel):
    id: int
    chat_id: int
    question: str
    mode: str
    status: str
    error: str | None
    created_at: datetime
    finished_at: datetime | None
    stages: list[DeskStage]
    sources: list[dict]
    answer: dict | None


def _chat(s, chat_id: int, user: Principal) -> m.DeskChat:
    chat = s.get(m.DeskChat, chat_id)
    if chat is None or chat.owner_id != user.user_id:
        raise HTTPException(404, "Chat not found")
    return chat


def _scope(s, chat_id: int) -> list[dict]:
    return [{"kind": x.kind, "ref": x.ref, "label": x.label}
            for x in s.scalars(select(m.DeskScope).where(m.DeskScope.chat_id == chat_id).order_by(m.DeskScope.id))]


@router.post("/chats", status_code=201, response_model=DeskChatCreated)
def create_chat(body: DeskChatIn, user: Principal = Depends(_analyst)) -> dict:
    with transaction() as s:
        chat = m.DeskChat(owner_id=user.user_id, title=body.title or "New chat")
        s.add(chat)
        s.flush()
        s.refresh(chat)
        return {"id": chat.id, "title": chat.title, "created_at": chat.created_at}


def recent_chats(user: Principal, limit: int) -> list[dict]:
    """The user's own chats, newest first, with their turn counts, last question and the names in their scope."""
    turns = select(func.count(m.DeskTurn.id)).where(m.DeskTurn.chat_id == m.DeskChat.id).scalar_subquery()
    question = (select(m.DeskTurn.question).where(m.DeskTurn.chat_id == m.DeskChat.id)
                .order_by(m.DeskTurn.id.desc()).limit(1).scalar_subquery())
    scope = (select(func.array_agg(aggregate_order_by(m.DeskScope.label, m.DeskScope.id)))
             .where(m.DeskScope.chat_id == m.DeskChat.id).scalar_subquery())
    with transaction() as s:
        rows = s.execute(select(m.DeskChat, turns, question, scope).where(m.DeskChat.owner_id == user.user_id)
                         .order_by(m.DeskChat.updated_at.desc(), m.DeskChat.id.desc()).limit(limit)).all()
        return [{"id": c.id, "title": c.title, "updated_at": c.updated_at, "turns": n, "question": q,
                 "companies": names or []} for c, n, q, names in rows]


@router.get("/chats", response_model=list[DeskChatListItem])
def list_chats(user: Principal = Depends(_analyst)) -> list[dict]:
    return recent_chats(user, 20)


@router.get("/chats/{chat_id}", response_model=DeskChatOut)
def get_chat(chat_id: int, user: Principal = Depends(_analyst)) -> dict:
    with transaction() as s:
        chat = _chat(s, chat_id, user)
        turns = s.scalars(select(m.DeskTurn).where(m.DeskTurn.chat_id == chat_id).order_by(m.DeskTurn.id))
        return {"id": chat.id, "title": chat.title, "created_at": chat.created_at, "scope": _scope(s, chat_id),
                "turns": [{"id": t.id, "question": t.question, "mode": t.mode, "status": t.status,
                           "created_at": t.created_at} for t in turns]}


@router.put("/chats/{chat_id}/scope", response_model=DeskScopeOut)
def put_scope(chat_id: int, body: DeskScopeIn, user: Principal = Depends(_analyst)) -> dict:
    with transaction() as s:
        _chat(s, chat_id, user)
        upload_names = uploads.chat_filenames(s, chat_id)
    items = list(dict.fromkeys((i.kind, i.ref) for i in body.items))
    if sum(kind != "upload" for kind, _ in items) > MAX_SCOPE:  # an upload names no company
        raise HTTPException(422, "Scope is limited to 50 companies.")
    names = company_names()
    rows, companies = [], set()
    for kind, ref in items:
        if kind == "company":
            if not _company_folder(ref) and ref.upper() not in names:
                raise HTTPException(422, f"Unknown company: {ref}")
            label = names.get(ref.upper(), ref)
        elif kind == "universe":
            label = universe_label(ref)
        elif kind == "upload":
            if ref not in upload_names:
                raise HTTPException(422, f"Unknown upload: {ref}")
            label = upload_names[ref]
        else:
            if get_run_store().load_manifest(ref) is None:
                raise HTTPException(422, f"Unknown run: {ref}")
            label = ref
        companies.update(scope_companies(kind, ref))
        rows.append(m.DeskScope(chat_id=chat_id, kind=kind, ref=ref, label=label))
    if len(companies) > MAX_SCOPE:
        raise HTTPException(422, "Scope is limited to 50 companies.")
    with transaction() as s:
        s.execute(delete(m.DeskScope).where(m.DeskScope.chat_id == chat_id))
        s.add_all(rows)
        s.execute(update(m.DeskChat).where(m.DeskChat.id == chat_id).values(updated_at=func.now()))
        s.flush()
        return {"scope": _scope(s, chat_id)}


def _upload(s, chat_id: int, upload_id: int, user: Principal) -> m.DeskUpload:
    row = s.get(m.DeskUpload, upload_id)
    if row is None or row.chat_id != chat_id or row.owner_id != user.user_id:
        raise HTTPException(404, "Upload not found")
    return row


async def _enqueue(kind: str, params: dict, fail_row: Callable[[], None]) -> None:
    """The job of a row just stored, enqueued last; if none can be queued nothing would end the row, so it fails."""
    settings = get_settings()
    try:
        await asyncio.to_thread(enqueue, require_dsn(settings), kind, {**params, "settings": settings_patch(settings)})
    except Exception:
        await asyncio.to_thread(fail_row)
        raise


@router.post("/chats/{chat_id}/uploads", status_code=202, response_model=DeskUploadOut)
async def post_upload(chat_id: int, file: UploadFile, user: Principal = Depends(_analyst)) -> dict:
    with transaction() as s:
        _chat(s, chat_id, user)
    max_bytes = get_settings().max_upload_bytes
    data = await file.read(max_bytes + 1)
    try:
        record = await asyncio.to_thread(uploads.create_upload, user.user_id, chat_id, file.filename or "", data)
    except uploads.UploadError as e:
        raise HTTPException(e.status, e.detail) from None
    await _enqueue("desk_upload", {"upload_id": record["id"]}, lambda: uploads.fail_reading(record["id"]))
    return record


@router.get("/chats/{chat_id}/uploads", response_model=list[DeskUploadOut])
def list_uploads(chat_id: int, user: Principal = Depends(_analyst)) -> list[dict]:
    with transaction() as s:
        _chat(s, chat_id, user)
    return uploads.list_records(chat_id)


@router.post("/chats/{chat_id}/uploads/{upload_id}/save", response_model=DeskUploadOut)
def save_upload(chat_id: int, upload_id: int, body: DeskUploadSaveIn, user: Principal = Depends(_analyst)) -> dict:
    """Files the report under its company as `/api/documents/upload` does; the chat keeps its own copy."""
    with transaction() as s:
        row = _upload(s, chat_id, upload_id, user)
        path, filename = row.stored_path, row.filename
        try:
            key = uploads.save_target(row, body.company_id)
        except uploads.UploadError as e:
            raise HTTPException(e.status, e.detail) from None
    try:
        store_upload(get_settings().documents_dir, key, body.doc_type.value, filename, Path(path).read_bytes())
        return uploads.mark_saved(upload_id, key, body.doc_type.value)
    except UnsafeIdentifierError as e:
        raise HTTPException(422, str(e)) from None
    except uploads.UploadError as e:
        raise HTTPException(e.status, e.detail) from None


def _company_folder(key: str) -> bool:
    try:
        return (get_settings().documents_dir / safe_id(key, label="company_id")).is_dir()
    except UnsafeIdentifierError:
        return False


@router.get("/companies", response_model=DeskCompanies)
def list_companies(q: str = "", limit: int = Query(20, ge=1, le=100), registry: bool = False,
                   user: Principal = Depends(_analyst)) -> dict:
    """Companies that have data; `registry=true` lists every registry company, with or without data."""
    folder = get_settings().documents_dir
    names = company_names()
    found: dict[str, dict] = {}  # upper-cased key -> counts; a report folder's spelling of the key comes first

    def company(key: str) -> dict:
        return found.setdefault(key.upper(), {"company_id": key, "reports": 0, "reviewed_values": 0,
                                              "risk_factors": 0, "xbrl_first_year": None, "xbrl_last_year": None})

    for key in sorted(p.name for p in folder.iterdir()) if folder.is_dir() else ():
        company(key)["reports"] = len(report_files(key))
    for v in review_values(None):
        company(v["company_id"])["reviewed_values"] += 1
    for key, n in risk_counts().items():
        company(key)["risk_factors"] = n
    for ids, facts in xbrl_facts(None):
        years = [int(f.period_end[:4]) for f in facts if f.period_end]
        for c in map(company, ids if years else ()):
            c["xbrl_first_year"] = min(years + [c["xbrl_first_year"] or min(years)])
            c["xbrl_last_year"] = max(years + [c["xbrl_last_year"] or max(years)])
    if registry:
        for key, _ in uploads.registry_keys().values():
            company(key)
    items = []
    for c in found.values():
        name = names.get(c["company_id"].upper(), c["company_id"])
        listed = c["company_id"].upper() in names if registry else (
            c["reports"] or c["reviewed_values"] or c["risk_factors"] or c["xbrl_last_year"])
        if listed and (
                q.lower() in name.lower() or q.lower() in c["company_id"].lower()):
            items.append({**c, "name": name})
    items.sort(key=lambda c: c["name"].lower())
    return {"total": len(items), "items": items[:limit]}


def _names(companies: list[KnownCompany]) -> list[dict]:
    return [{"company_id": c.company_id, "name": c.name} for c in companies]


@router.post("/question-scope", response_model=DeskQuestionScope)
def question_scope(body: DeskQuestionIn, user: Principal = Depends(_analyst)) -> dict:
    """Which companies a question is about; reads only, the caller puts them into a chat's scope."""
    known = known_companies()
    found = named_companies(body.question[:MAX_QUESTION_CHARS], known)
    named = bool(found.companies or found.ambiguous)
    companies = found.companies if named else [c for c in known if c.reports]
    return {"named": named, "companies": _names(companies[:MAX_SCOPE]), "total": len(companies),
            "ambiguous": [{"term": a.term, "companies": _names(a.companies)} for a in found.ambiguous]}


@router.post("/chats/{chat_id}/turns", status_code=202, response_model=DeskTurnStarted)
async def post_turn(chat_id: int, body: DeskTurnIn, user: Principal = Depends(_analyst)) -> DeskTurnStarted:
    question = body.question.strip()
    with transaction() as s:
        _chat(s, chat_id, user)
    if not 1 <= len(question) <= MAX_QUESTION_CHARS:
        raise HTTPException(422, "A question is 1 to 2000 characters.")
    with transaction() as s:
        if not _scope(s, chat_id):
            raise HTTPException(409, "Add a company, universe, run or upload to this chat first.")
        reading = s.scalar(select(m.DeskUpload.filename).where(
            m.DeskUpload.id.in_(select(cast(m.DeskScope.ref, Integer)).where(m.DeskScope.chat_id == chat_id, m.DeskScope.kind == "upload")),
            m.DeskUpload.status == "reading").limit(1))
        running = s.execute(select(m.DeskTurn.chat_id).join(m.DeskChat, m.DeskChat.id == m.DeskTurn.chat_id)
                            .where(m.DeskTurn.status == "running", m.DeskChat.owner_id == user.user_id)).scalars().all()
    if reading:
        raise HTTPException(409, f"Still reading {reading}. Ask again when it is ready.")
    if chat_id in running:
        raise HTTPException(409, BUSY)
    if len(running) >= MAX_RUNNING_PER_USER:
        raise HTTPException(429, "You have 3 questions running. Wait for one to finish.")
    get_llm_client()  # before the turn exists: a missing key leaves no turn behind (the job builds its own client)
    try:
        with transaction() as s:  # own transaction: the partial unique index is the lock across API workers
            chat = s.get(m.DeskChat, chat_id)
            first = s.scalar(select(func.count(m.DeskTurn.id)).where(m.DeskTurn.chat_id == chat_id)) == 0
            turn = m.DeskTurn(chat_id=chat_id, user_id=user.user_id, question=question, mode=body.mode,
                              stages=[{"name": n, "status": "pending", "ms": None, "detail": None} for n in STAGES])
            s.add(turn)
            if first and chat.title == "New chat":
                chat.title = question[:60]
            chat.updated_at = func.now()
            s.flush()
            turn_id = turn.id
    except IntegrityError as e:
        if "uq_desk_turns_running" in str(e.orig):
            raise HTTPException(409, BUSY) from None
        raise
    await _enqueue("desk_turn", {"turn_id": turn_id}, lambda: fail_turn(turn_id))
    return DeskTurnStarted(turn_id=turn_id)


@router.get("/turns/{turn_id}", response_model=DeskTurnOut)
def get_turn(turn_id: int, user: Principal = Depends(_analyst)) -> dict:
    with transaction() as s:
        t = s.get(m.DeskTurn, turn_id)
        if t is None or s.get(m.DeskChat, t.chat_id).owner_id != user.user_id:
            raise HTTPException(404, "Turn not found")
        return {"id": t.id, "chat_id": t.chat_id, "question": t.question, "mode": t.mode, "status": t.status,
                "error": t.error, "created_at": t.created_at, "finished_at": t.finished_at, "stages": t.stages or [],
                "sources": t.sources or [], "answer": t.answer}


def _turn_stages(turn_id: int, user: Principal) -> tuple[str, list[dict]]:
    with transaction() as s:
        t = s.get(m.DeskTurn, turn_id)
        if t is None or s.get(m.DeskChat, t.chat_id).owner_id != user.user_id:
            raise HTTPException(404, "Turn not found")
        return t.status, t.stages or []


@router.get("/turns/{turn_id}/events", response_class=StreamingResponse)
def turn_events(turn_id: int, user: Principal = Depends(_analyst)) -> StreamingResponse:
    """Server-sent events: every stage record, then each one that changes (polled every 0.5 s, no connection held
    between polls), then `end` once the turn is no longer running."""
    _turn_stages(turn_id, user)

    async def stream():
        sent: list[dict] = []
        while True:
            status, stages = _turn_stages(turn_id, user)
            for i, stage in enumerate(stages):
                if i >= len(sent) or sent[i] != stage:
                    yield f"event: stage\ndata: {json.dumps(stage)}\n\n"
            sent = stages
            if status != "running":
                yield f"event: end\ndata: {json.dumps({'status': status})}\n\n"
                return
            await asyncio.sleep(0.5)

    return StreamingResponse(stream(), media_type="text/event-stream")
