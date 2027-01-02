"""Persistent ordered event bus for agent turns and global user notifications (SSE + `pg_notify` / `LISTEN`).

Every worker job (`quant_loop`, `plan_executor`, `present`) and inline turn publishes events here so clients
reconnect cleanly with `Last-Event-ID` and receive live tool/code/gate progress without polling loops.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from arp.db.agent_models import AgentTurnEventModel, AgentTurnModel
from arp.db.engine import get_engine

logger = logging.getLogger(__name__)
NOTIFY_CHANNEL = "arp_turn_events"
TERMINAL_EVENTS = frozenset({"turn.completed", "turn.failed", "done", "error"})

# Lightweight in-process wakeups keyed by DSN so same-process publishers wake SSE streams in <1ms without polling.
_WAKE_LOCK = threading.Lock()
_WAITERS: dict[str, set[tuple[asyncio.AbstractEventLoop, asyncio.Event]]] = {}


def _notify_local_waiters(dsn: str) -> None:
    with _WAKE_LOCK:
        waiters = list(_WAITERS.get(dsn, ()))
    for loop, ev in waiters:
        if not loop.is_closed():
            loop.call_soon_threadsafe(ev.set)


def _psycopg_dsn(dsn: str) -> str:
    return dsn.replace("postgresql+psycopg://", "postgresql://", 1)


async def wait_for_event(dsn: str, *, timeout: float = 5.0) -> None:
    """Wait until either a local publish or a cross-process Postgres `LISTEN arp_turn_events` notification arrives."""
    loop = asyncio.get_running_loop()
    local_ev = asyncio.Event()
    pair = (loop, local_ev)
    with _WAKE_LOCK:
        _WAITERS.setdefault(dsn, set()).add(pair)
    try:
        try:
            import psycopg

            async with await psycopg.AsyncConnection.connect(_psycopg_dsn(dsn), autocommit=True) as aconn:
                await aconn.execute(f"LISTEN {NOTIFY_CHANNEL}")
                pg_task = asyncio.create_task(_next_notify(aconn))
                local_task = asyncio.create_task(local_ev.wait())
                done, pending = await asyncio.wait({pg_task, local_task}, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
                for task in pending:
                    task.cancel()
                for task in done:
                    task.exception() if not task.cancelled() else None
                return
        except Exception:  # noqa: BLE001
            try:
                await asyncio.wait_for(local_ev.wait(), timeout=timeout)
            except TimeoutError:
                return
    finally:
        with _WAKE_LOCK:
            bucket = _WAITERS.get(dsn)
            if bucket:
                bucket.discard(pair)
                if not bucket:
                    _WAITERS.pop(dsn, None)


async def _next_notify(aconn: Any) -> None:
    async for _ in aconn.notifies():
        return


def format_sse(event_type: str, payload: Any, *, event_id: int | None = None) -> str:
    """Format one Server-Sent Event frame, including `id:` when backed by a persisted event row."""
    head = f"id: {event_id}\n" if event_id is not None else ""
    body = json.dumps(payload, default=str, ensure_ascii=False)
    return f"{head}event: {event_type}\ndata: {body}\n\n"


def _row_dict(row: AgentTurnEventModel) -> dict[str, Any]:
    return {
        "event_id": int(row.event_id),
        "thread_id": row.thread_id,
        "turn_id": row.turn_id,
        "asked_by": row.asked_by,
        "seq": int(row.seq),
        "event_type": row.event_type,
        "payload": dict(row.payload_json or {}),
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def publish_event(
    dsn: str,
    *,
    thread_id: str,
    turn_id: str,
    asked_by: str,
    event_type: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Append an event row for `turn_id` with serialized monotonic `seq` and emit `pg_notify`."""
    with Session(get_engine(dsn)) as s, s.begin():
        s.execute(text("SELECT pg_advisory_xact_lock(hashtext(:tid))"), {"tid": turn_id})
        next_seq = (s.scalar(select(func.coalesce(func.max(AgentTurnEventModel.seq), 0)).where(
            AgentTurnEventModel.turn_id == turn_id)) or 0) + 1
        row = AgentTurnEventModel(
            thread_id=thread_id,
            turn_id=turn_id,
            asked_by=asked_by,
            seq=next_seq,
            event_type=event_type,
            payload_json=payload,
        )
        s.add(row)
        s.flush()
        out = _row_dict(row)
        notify_payload = json.dumps({
            "event_id": out["event_id"], "turn_id": turn_id, "asked_by": asked_by, "event_type": event_type,
        })
        s.execute(text("SELECT pg_notify(:ch, :pl)"), {"ch": NOTIFY_CHANNEL, "pl": notify_payload})
    _notify_local_waiters(dsn)
    return out


def safe_publish_event(
    dsn: str,
    *,
    thread_id: str,
    turn_id: str,
    asked_by: str,
    event_type: str,
    payload: dict[str, Any],
) -> dict[str, Any] | None:
    """Best-effort publisher used by workers so an event-log hiccup never aborts an analytical job."""
    if not dsn or not turn_id:
        return None
    try:
        return publish_event(
            dsn, thread_id=thread_id, turn_id=turn_id, asked_by=asked_by,
            event_type=event_type, payload=payload,
        )
    except Exception:  # noqa: BLE001
        logger.warning("turn_events publish failed for %s (%s)", turn_id, event_type, exc_info=True)
        return None


def turn_owned_by(dsn: str, turn_id: str, asked_by: str) -> bool:
    """True when `turn_id` exists in either `agent_turns` or `agent_turn_events` for `asked_by`."""
    with Session(get_engine(dsn)) as s:
        in_turns = s.scalar(
            select(AgentTurnModel.turn_id).where(AgentTurnModel.turn_id == turn_id, AgentTurnModel.asked_by == asked_by).limit(1),
        )
        if in_turns is not None:
            return True
        in_events = s.scalar(
            select(AgentTurnEventModel.event_id)
            .where(AgentTurnEventModel.turn_id == turn_id, AgentTurnEventModel.asked_by == asked_by)
            .limit(1),
        )
        return in_events is not None


def events_for_turn(dsn: str, turn_id: str, asked_by: str, *, after_event_id: int = 0, limit: int = 500) -> list[dict[str, Any]]:
    """Return ordered events for one turn belonging to `asked_by`, optionally resuming after `after_event_id`."""
    stmt = (
        select(AgentTurnEventModel)
        .where(
            AgentTurnEventModel.turn_id == turn_id,
            AgentTurnEventModel.asked_by == asked_by,
            AgentTurnEventModel.event_id > after_event_id,
        )
        .order_by(AgentTurnEventModel.seq.asc(), AgentTurnEventModel.event_id.asc())
        .limit(max(1, min(limit, 2000)))
    )
    with Session(get_engine(dsn)) as s:
        return [_row_dict(r) for r in s.scalars(stmt)]


def events_for_user(dsn: str, asked_by: str, *, after_event_id: int = 0, limit: int = 100) -> list[dict[str, Any]]:
    """Return global events across all threads for `asked_by` after `after_event_id`."""
    stmt = (
        select(AgentTurnEventModel)
        .where(AgentTurnEventModel.asked_by == asked_by, AgentTurnEventModel.event_id > after_event_id)
        .order_by(AgentTurnEventModel.event_id.asc())
        .limit(max(1, min(limit, 500)))
    )
    with Session(get_engine(dsn)) as s:
        return [_row_dict(r) for r in s.scalars(stmt)]


def latest_event_id(dsn: str, asked_by: str) -> int:
    """Newest event id for `asked_by`, or 0 when none exist yet."""
    with Session(get_engine(dsn)) as s:
        return int(s.scalar(select(func.coalesce(func.max(AgentTurnEventModel.event_id), 0)).where(
            AgentTurnEventModel.asked_by == asked_by)) or 0)
