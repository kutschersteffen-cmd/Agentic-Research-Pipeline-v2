"""Agent board API: the blocks of a thread's board (spec docs/superpowers/specs/2026-11-22-agent-board.md, "API").

Bodies are read by hand, so a body that is not a JSON object answers the spec's `invalid block` rather than
FastAPI's validation list.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import logging
import re
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from arp.agent_board.checks import BlockInvalid, check_title, checked_view, is_live, render, storable, view
from arp.agent_board.draw import DrawRefused, draw, unverified
from arp.agent_board.store import MAX_BLOCKS, BlockNotFound, BoardFull, BoardStore, NothingToUndo
from arp.api.auth import current_user
from arp.api.deps import settings_dep
from arp.config import Settings, get_settings
from arp.db.session import require_dsn
from arp.platform.llm.base import LLMClient

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/agent/boards", tags=["agent-board"])
THREAD_KINDS = ("plan", "exploration", "chat")
_SAFE_NAME = re.compile(r"[^A-Za-z0-9_.-]+")


def board_store() -> BoardStore:
    return BoardStore(require_dsn(get_settings()))


async def _board_owner(thread_kind: str, request: Request, settings: Settings = Depends(settings_dep)) -> str | None:
    """Private chat boards always resolve and enforce the signed-in owner; plan/exploration boards are team-shared."""
    if thread_kind != "chat":
        return None
    override = request.app.dependency_overrides.get(current_user)
    if override is not None:
        user = override()
        if inspect.isawaitable(user):
            user = await user
        return user.user_id
    return (await current_user(request, settings)).user_id


def draw_llm() -> Callable[[], LLMClient]:
    """Builds the model client only after the draw's own checks, so a refused request never needs a model key."""
    from arp.api.deps import get_llm_client

    return get_llm_client


def _thread(thread_kind: str, thread_id: str, store: BoardStore, owner: str | None = None) -> None:
    if thread_kind not in THREAD_KINDS:
        raise HTTPException(404, "unknown thread kind")
    if not store.thread_exists(thread_kind, thread_id, owner=owner):
        raise HTTPException(404, "thread not found")


def _reject_constant(name: str) -> None:
    raise ValueError(f"{name} is not JSON")  # NaN and Infinity: Postgres JSON refuses them


async def _body(request: Request) -> dict:
    try:
        body = json.loads(await request.body(), parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        body = None
    if not isinstance(body, dict) or not storable(body):
        raise HTTPException(422, "invalid block")
    return body


def _int(v: Any) -> int:
    if not isinstance(v, int) or isinstance(v, bool):
        raise HTTPException(422, "invalid block")
    return v


def _out(row: dict, shown: dict | None = None, data: Any = None) -> dict:
    """A block as the API answers it; without `shown`, its view is resolved against `data` (the thread data)."""
    keys = ("id", "kind", "title", "source", "position", "version", "origin", "unverified")
    out = {k: row[k] for k in keys}
    if shown is None:
        live = is_live(row["kind"], row["source"])
        shown = {"rendered": None, "live": live, "live_error": None, "live_step": None}
        try:
            if live:
                shown = view(row["kind"], row["source"], data, (row["id"], row["version"]))
            else:
                shown["rendered"] = render(row["kind"], row["source"])
        except Exception:  # noqa: BLE001 - a block that no longer draws must not hide the rest of the board
            logger.warning("agent board: block %s does not render", row["id"], exc_info=True)
    out.update(shown)
    out["created_at"], out["updated_at"] = row["created_at"], row["updated_at"]
    return out


def _data_for(store: BoardStore, thread_kind: str, thread_id: str, rows: list[dict], owner: str | None = None) -> dict | None:
    """The thread data, loaded only when a block holds a live pointer."""
    return store.thread_data(thread_kind, thread_id, owner=owner) if any(is_live(r["kind"], r["source"]) for r in rows) else None


def _checked(kind: Any, title: Any, source: Any, data: Any = None) -> dict:
    try:
        return checked_view(kind, title, source, data)
    except BlockInvalid as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("/{thread_kind}/{thread_id}")
def get_board(
    thread_kind: str,
    thread_id: str,
    store: BoardStore = Depends(board_store),
    owner: str | None = Depends(_board_owner),
) -> dict:
    _thread(thread_kind, thread_id, store, owner=owner)
    rows = store.blocks(thread_kind, thread_id)
    data = _data_for(store, thread_kind, thread_id, rows, owner=owner)
    blocks = [_out(r, data=data) for r in rows]
    return {"thread_kind": thread_kind, "thread_id": thread_id, "blocks": blocks}


def _create(thread_kind: str, thread_id: str, body: dict, store: BoardStore, owner: str | None = None) -> dict:
    _thread(thread_kind, thread_id, store, owner=owner)
    kind, title, source = body.get("kind"), body.get("title"), body.get("source")
    data = store.thread_data(thread_kind, thread_id, owner=owner) if isinstance(kind, str) and is_live(kind, source) else None
    shown = _checked(kind, title, source, data)
    origin = body.get("origin", "person")
    unverified = body.get("unverified", [])
    if origin not in ("person", "agent") or not isinstance(unverified, list) or not all(
            isinstance(n, int | float) and not isinstance(n, bool) for n in unverified):
        raise HTTPException(422, "invalid block")
    if kind in ("note", "flow", "diagram", "checklist"):
        unverified = []  # spec "Data" and Phase 2: always empty for these kinds
    position = _int(body["position"]) if body.get("position") is not None else None
    try:
        row = store.create(thread_kind, thread_id, kind, title.strip(), source, origin, unverified, position)
    except BoardFull:
        raise HTTPException(409, "board is full (50 blocks)") from None
    return _out(row, shown)


@router.post("/{thread_kind}/{thread_id}/blocks", status_code=201)
async def create_block(
    thread_kind: str,
    thread_id: str,
    request: Request,
    store: BoardStore = Depends(board_store),
    owner: str | None = Depends(_board_owner),
) -> dict:
    body = await _body(request)
    return await asyncio.to_thread(_create, thread_kind, thread_id, body, store, owner)


def _get_block(store: BoardStore, thread_kind: str, thread_id: str, block_id: str) -> dict:
    row = next((r for r in store.blocks(thread_kind, thread_id) if r["id"] == block_id), None)
    if row is None:
        raise HTTPException(404, "block not found")
    return row


def _patch(thread_kind: str, thread_id: str, block_id: str, body: dict, store: BoardStore, owner: str | None = None) -> dict:
    _thread(thread_kind, thread_id, store, owner=owner)
    row = _get_block(store, thread_kind, thread_id, block_id)
    title = body.get("title")
    if title is not None:
        try:
            title = check_title(title)
        except BlockInvalid as exc:
            raise HTTPException(422, str(exc)) from None
    source, shown, missing = body.get("source"), None, None
    d4 = source is not None and row["kind"] in ("chart", "table", "tiles")
    live = is_live(row["kind"], row["source"] if source is None else source)
    data = store.thread_data(thread_kind, thread_id, owner=owner) if d4 or live else None
    if source is not None:
        shown = _checked(row["kind"], title or row["title"], source, data)
        if d4:  # D4: a person's edit keeps the line for numbers still missing
            missing = unverified(row["kind"], source, data)
    position = _int(body["position"]) if body.get("position") is not None else None
    try:
        row = store.patch(thread_kind, thread_id, block_id, title, source, position, missing)
    except BlockNotFound:
        raise HTTPException(404, "block not found") from None
    return _out(row, shown, data)


@router.patch("/{thread_kind}/{thread_id}/blocks/{block_id}")
async def patch_block(
    thread_kind: str,
    thread_id: str,
    block_id: str,
    request: Request,
    store: BoardStore = Depends(board_store),
    owner: str | None = Depends(_board_owner),
) -> dict:
    body = await _body(request)
    return await asyncio.to_thread(_patch, thread_kind, thread_id, block_id, body, store, owner)


@router.post("/{thread_kind}/{thread_id}/blocks/{block_id}/undo")
def undo_block(
    thread_kind: str,
    thread_id: str,
    block_id: str,
    store: BoardStore = Depends(board_store),
    owner: str | None = Depends(_board_owner),
) -> dict:
    _thread(thread_kind, thread_id, store, owner=owner)
    try:
        row = store.undo(thread_kind, thread_id, block_id)
    except BlockNotFound:
        raise HTTPException(404, "block not found") from None
    except NothingToUndo:
        raise HTTPException(409, "nothing to undo") from None
    return _out(row, data=_data_for(store, thread_kind, thread_id, [row], owner=owner))


@router.delete("/{thread_kind}/{thread_id}/blocks/{block_id}", status_code=204)
def delete_block(
    thread_kind: str,
    thread_id: str,
    block_id: str,
    store: BoardStore = Depends(board_store),
    owner: str | None = Depends(_board_owner),
) -> Response:
    _thread(thread_kind, thread_id, store, owner=owner)
    try:
        store.delete(thread_kind, thread_id, block_id)
    except BlockNotFound:
        raise HTTPException(404, "block not found") from None
    return Response(status_code=204)


def _draw_checks(thread_kind: str, thread_id: str, body: dict, store: BoardStore, owner: str | None = None) -> tuple[str, dict | None, dict]:
    """Every check that runs before a model call; returns the prompt, the current block and the thread data."""
    _thread(thread_kind, thread_id, store, owner=owner)
    prompt = body.get("prompt")
    if not isinstance(prompt, str) or not 1 <= len(prompt.strip()) <= 2000:
        raise HTTPException(422, "prompt must be 1 to 2000 characters")
    current = None
    if body.get("block_id") is not None:
        current = _get_block(store, thread_kind, thread_id, body["block_id"])
    elif len(store.blocks(thread_kind, thread_id)) >= MAX_BLOCKS:
        raise HTTPException(409, "board is full (50 blocks)")
    return prompt.strip(), current, store.thread_data(thread_kind, thread_id, owner=owner)  # padding never reaches the model


@router.post("/{thread_kind}/{thread_id}/draw")
async def draw_block(
    thread_kind: str,
    thread_id: str,
    request: Request,
    store: BoardStore = Depends(board_store),
    llm: Callable[[], LLMClient] = Depends(draw_llm),
    owner: str | None = Depends(_board_owner),
) -> dict:
    body = await _body(request)
    prompt, current, data = await asyncio.to_thread(_draw_checks, thread_kind, thread_id, body, store, owner)
    client = llm()  # a missing model key is a configuration error, not a failed model call
    try:
        draft, shown, missing = await draw(client, prompt, data, current)
    except DrawRefused as exc:
        raise HTTPException(422, f"the agent could not draw this: {exc}") from None
    except Exception:  # noqa: BLE001 - spec: any model failure is a 502, nothing stored
        logger.warning("agent board: draw model call failed", exc_info=True)
        raise HTTPException(502, "the agent could not draw this: model call failed") from None
    title = draft.title.strip()
    try:
        if current is None:
            row = await asyncio.to_thread(store.create, thread_kind, thread_id, draft.kind, title, draft.source,
                                          "agent", missing)
        else:
            row = await asyncio.to_thread(store.redraw, thread_kind, thread_id, current["id"], draft.kind, title,
                                          draft.source, missing)
    except BoardFull:
        raise HTTPException(409, "board is full (50 blocks)") from None
    except BlockNotFound:
        raise HTTPException(404, "block not found") from None
    return _out(row, shown)


@router.post("/{thread_kind}/{thread_id}/export/{fmt}")
def export_board(
    thread_kind: str,
    thread_id: str,
    fmt: str,
    store: BoardStore = Depends(board_store),
    owner: str | None = Depends(_board_owner),
) -> Response:
    """Export all blocks of an Agent Board (`plan`, `exploration`, or `chat`) as MD, HTML, JSON, DOCX, XLSX, PPTX, or PDF."""
    from arp.agent import answer_export, answer_files, deliverables

    if fmt not in ("md", "html", "json", "docx", "xlsx", "pptx", "pdf"):
        raise HTTPException(422, f"unsupported board export format: {fmt}")
    _thread(thread_kind, thread_id, store, owner=owner)
    rows = store.blocks(thread_kind, thread_id)
    data = _data_for(store, thread_kind, thread_id, rows, owner=owner)
    blocks = [_out(r, data=data) for r in rows]
    md_bytes = deliverables.render_board_md(thread_kind, thread_id, blocks)
    md_text = md_bytes.decode("utf-8")
    export_payload = {"question": f"ARP Canvas Board ({thread_kind}: {thread_id})", "narrative": md_text, "result": {}}
    try:
        answer_export.checked_scan(export_payload, allow_blocked=False)
    except answer_export.DisclosureBlockedError as exc:
        raise HTTPException(422, detail={"message": str(exc), "scan": exc.scan.to_dict()}) from exc

    if fmt == "md":
        body = md_bytes
    elif fmt == "html":
        body = deliverables.render_board_html(thread_kind, thread_id, blocks)
    elif fmt == "json":
        body = deliverables.render_board_json(thread_kind, thread_id, blocks)
    else:
        body = answer_files.render_answer(fmt, export_payload)  # type: ignore[arg-type]

    safe_tid = _SAFE_NAME.sub("_", thread_id)[:64] or "board"
    headers = {
        "Content-Disposition": f'attachment; filename="arp-board-{safe_tid}.{fmt}"',
        "X-Content-Type-Options": "nosniff",
    }
    if fmt == "html":
        headers["Content-Security-Policy"] = "sandbox"
    return Response(body, media_type=answer_files.MEDIA[fmt], headers=headers)
