"""Unified realtime SSE event streams for agent turns (`Last-Event-ID` replay) and global user notifications.

Backed by Postgres `agent_turn_events` + `pg_notify` / `LISTEN` so workers (`arp worker run`) push live
tool/code/gate progress without continuous 250ms DB polling loops.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from arp.agent import turn_events
from arp.api.auth import Principal, current_user
from arp.api.deps import settings_dep
from arp.config import Settings
from arp.db.session import require_dsn

router = APIRouter(tags=["agent"])

_LISTEN_TIMEOUT_SECONDS = 5.0
_KEEPALIVE_TICKS = 3


def _parse_cursor(last_event_id: str | None, after: int | None) -> int:
    if after is not None and after >= 0:
        return after
    if last_event_id:
        try:
            return max(0, int(last_event_id.strip()))
        except ValueError:
            return 0
    return 0


@router.get("/api/agent/turns/{turn_id}/events")
def stream_turn_events(
    turn_id: str,
    request: Request,
    after: int | None = Query(default=None, ge=0),
    max_seconds: float = Query(default=300.0, gt=0, le=600.0),
    once: bool = Query(default=False, description="Replay persisted events and close immediately (useful for catch-up/tests)."),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    principal: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep),
) -> StreamingResponse:
    """Replay persisted events for `turn_id` after `Last-Event-ID` and stream live worker events until terminal."""
    dsn = require_dsn(settings)
    if not turn_events.turn_owned_by(dsn, turn_id, principal.user_id):
        raise HTTPException(status_code=404, detail=f"Turn {turn_id!r} not found")
    cursor = _parse_cursor(last_event_id, after)

    async def gen():
        nonlocal cursor
        loop = asyncio.get_running_loop()
        deadline = loop.time() + max_seconds
        idle = 0
        while True:
            rows = await run_in_threadpool(turn_events.events_for_turn, dsn, turn_id, principal.user_id, after_event_id=cursor)
            for ev in rows:
                cursor = max(cursor, ev["event_id"])
                idle = 0
                yield turn_events.format_sse(ev["event_type"], ev["payload"], event_id=ev["event_id"])
                if ev["event_type"] in turn_events.TERMINAL_EVENTS:
                    return
            if once or loop.time() >= deadline or await request.is_disconnected():
                return
            remaining = max(0.1, min(_LISTEN_TIMEOUT_SECONDS, deadline - loop.time()))
            await turn_events.wait_for_event(dsn, timeout=remaining)
            idle += 1
            if idle >= _KEEPALIVE_TICKS:
                idle = 0
                yield ": keepalive\n\n"

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/api/events/stream")
def stream_user_events(
    request: Request,
    after: int | None = Query(default=None, ge=0),
    max_seconds: float = Query(default=120.0, gt=0, le=600.0),
    once: bool = Query(default=False),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    principal: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep),
) -> StreamingResponse:
    """Global per-user notification stream pushing turn completions, gate approvals, and action receipts."""
    dsn = require_dsn(settings)
    cursor = _parse_cursor(last_event_id, after)
    if after is None and not last_event_id and not once:
        cursor = turn_events.latest_event_id(dsn, principal.user_id)

    async def gen():
        nonlocal cursor
        loop = asyncio.get_running_loop()
        deadline = loop.time() + max_seconds
        idle = 0
        yield turn_events.format_sse("connected", {"cursor": cursor, "user_id": principal.user_id})
        while True:
            rows = await run_in_threadpool(turn_events.events_for_user, dsn, principal.user_id, after_event_id=cursor)
            for ev in rows:
                cursor = max(cursor, ev["event_id"])
                idle = 0
                payload: dict[str, Any] = {
                    "thread_id": ev["thread_id"],
                    "turn_id": ev["turn_id"],
                    "event_type": ev["event_type"],
                    "data": ev["payload"],
                    "created_at": ev["created_at"],
                }
                yield turn_events.format_sse("notification", payload, event_id=ev["event_id"])
            if once or loop.time() >= deadline or await request.is_disconnected():
                return
            remaining = max(0.1, min(_LISTEN_TIMEOUT_SECONDS, deadline - loop.time()))
            await turn_events.wait_for_event(dsn, timeout=remaining)
            idle += 1
            if idle >= _KEEPALIVE_TICKS:
                idle = 0
                yield ": keepalive\n\n"

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
