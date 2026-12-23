"""The Inbox routes (spec home-inbox-tasks): one list of tasks over every workspace and the decisions on their parts."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from arp.api.auth import Principal, current_user
from arp.api.deps import get_document_content_store, get_run_store, get_stream_store, settings_dep
from arp.api.inbox import service
from arp.api.inbox.model import Context, DecisionIn, DecisionOut, DoneRows, Inbox, Part, ReopenIn, TaskDetail, TaskRef
from arp.config import Settings
from arp.db.runs import RunStore
from arp.db.session import require_dsn
from arp.stewardship.config_store import StreamStore
from arp.storage.document_store import DocumentContentStore

router = APIRouter(prefix="/api/inbox", tags=["inbox"])


def _context(
    settings: Settings = Depends(settings_dep), run_store: RunStore = Depends(get_run_store),
    content_store: DocumentContentStore = Depends(get_document_content_store), streams: StreamStore = Depends(get_stream_store),
    principal: Principal = Depends(current_user),
) -> Context:
    return Context(settings=settings, dsn=require_dsn(settings), run_store=run_store, content_store=content_store, streams=streams, principal=principal)


@router.get("", response_model=Inbox)
def get_inbox(ctx: Context = Depends(_context)) -> Inbox:
    """The tasks the viewer has to look at (`you`), and their own work a second person has to decide (`waiting`)."""
    return service.inbox(ctx)


@router.get("/task", response_model=TaskDetail)
def get_task(id: str, ctx: Context = Depends(_context)) -> TaskDetail:
    """One task with all its parts, the decided ones too."""
    return service.detail(ctx, id)


@router.get("/part", response_model=Part)
def get_part(task: str, key: str = "-", ctx: Context = Depends(_context)) -> Part:
    """One part as the panel shows it, with the buttons the viewer has."""
    return service.part(ctx, task, key)


@router.get("/done", response_model=DoneRows)
def get_done(ctx: Context = Depends(_context)) -> DoneRows:
    """The viewer's own decisions that still count, newest first."""
    return DoneRows(rows=service.done(ctx))


@router.post("/decisions", response_model=DecisionOut)
def post_decision(body: DecisionIn, ctx: Context = Depends(_context)) -> DecisionOut:
    """Decide one part. `etag` is the one of the part as it was read."""
    return service.decide(ctx, body)


@router.post("/reopen", status_code=204)
def post_reopen(body: ReopenIn, ctx: Context = Depends(_context)) -> None:
    """Take the viewer's own last decision on a part back."""
    service.reopen(ctx, body.task, body.key, body.at)


@router.post("/withdraw", status_code=204)
def post_withdraw(body: TaskRef, ctx: Context = Depends(_context)) -> None:
    """Take back what of the viewer's own work still waits for a second person."""
    service.withdraw(ctx, body.task)
