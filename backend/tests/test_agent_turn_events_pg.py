"""Postgres & HTTP acceptance tests for persistent turn event bus, LISTEN wakeup & Last-Event-ID SSE replay (AC-6)."""
from __future__ import annotations

import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from arp.agent import turn_events
from arp.api.main import app
from arp.config import get_settings
from arp.db.agent_models import AgentThreadModel, AgentTurnModel
from arp.db.engine import get_engine
from arp.runtime.container import wire


@pytest.fixture
def client(monkeypatch, pg):
    monkeypatch.setenv("ARP_POSTGRES_DSN", pg)
    monkeypatch.setenv("ARP_AUTH_MODE", "dev")
    get_settings.cache_clear()
    wire()
    yield TestClient(app)
    get_settings.cache_clear()


def test_turn_events_persist_replay_and_http_routes(client, pg):
    me = client.get("/api/me").json()["user_id"]
    thread_id = f"thread_{uuid4().hex[:10]}"
    turn_id = f"turn_{uuid4().hex[:12]}"

    # Unknown turn returns 404 immediately (no 300s hang)
    missing = client.get(f"/api/agent/turns/{turn_id}/events?once=true")
    assert missing.status_code == 404

    ev1 = turn_events.publish_event(
        pg, thread_id=thread_id, turn_id=turn_id, asked_by=me,
        event_type="turn.created", payload={"step": 1},
    )
    ev2 = turn_events.publish_event(
        pg, thread_id=thread_id, turn_id=turn_id, asked_by=me,
        event_type="read.completed", payload={"step": 2},
    )
    ev3 = turn_events.publish_event(
        pg, thread_id=thread_id, turn_id=turn_id, asked_by=me,
        event_type="turn.completed", payload={"step": 3},
    )

    assert ev1["event_id"] < ev2["event_id"] < ev3["event_id"]
    assert [ev1["seq"], ev2["seq"], ev3["seq"]] == [1, 2, 3]
    assert turn_events.latest_event_id(pg, me) >= ev3["event_id"]

    # Replay via Last-Event-ID skips ev1 and emits ev2 + ev3
    resp = client.get(
        f"/api/agent/turns/{turn_id}/events?once=true",
        headers={"Last-Event-ID": str(ev1["event_id"])},
    )
    assert resp.status_code == 200
    assert "event: turn.created" not in resp.text
    assert f"id: {ev2['event_id']}\nevent: read.completed\n" in resp.text
    assert f"id: {ev3['event_id']}\nevent: turn.completed\n" in resp.text

    # Invalid Last-Event-ID degrades gracefully to cursor 0 (no HTTP 500)
    bad_hdr = client.get(
        f"/api/agent/turns/{turn_id}/events?once=true",
        headers={"Last-Event-ID": "not-a-number"},
    )
    assert bad_hdr.status_code == 200
    assert "event: turn.created" in bad_hdr.text

    # Tenant isolation: another user cannot read this turn's events
    assert turn_events.events_for_turn(pg, turn_id, "other_user") == []
    assert not turn_events.turn_owned_by(pg, turn_id, "other_user")

    # Global per-user SSE stream delivers notifications after cursor
    stream_resp = client.get(f"/api/events/stream?once=true&after={ev1['event_id']}")
    assert stream_resp.status_code == 200
    assert "event: connected" in stream_resp.text
    assert "event: notification" in stream_resp.text
    assert turn_id in stream_resp.text


def test_live_listen_wakeup_and_owned_turn_streaming(client, pg):
    me = client.get("/api/me").json()["user_id"]
    thread_id = f"thr_{uuid4().hex[:10]}"
    turn_id = f"turn_{uuid4().hex[:12]}"

    # Ownership resolved via AgentTurnModel even before any turn_events row exists
    with Session(get_engine(pg)) as s, s.begin():
        s.add(AgentThreadModel(thread_id=thread_id, asked_by=me))
        s.add(AgentTurnModel(turn_id=turn_id, thread_id=thread_id, seq=0, asked_by=me, body={"turn_id": turn_id, "status": "running"}))
    assert turn_events.turn_owned_by(pg, turn_id, me)

    # Live SSE stream (once=False) wakes up on real Postgres NOTIFY + local wakeup when terminal event arrives
    def _emit_later():
        time.sleep(0.15)
        turn_events.publish_event(
            pg, thread_id=thread_id, turn_id=turn_id, asked_by=me,
            event_type="turn.completed", payload={"status": "done"},
        )

    bg = threading.Thread(target=_emit_later, daemon=True)
    bg.start()
    live_resp = client.get(f"/api/agent/turns/{turn_id}/events?max_seconds=3.0")
    bg.join(timeout=3.0)
    assert live_resp.status_code == 200
    assert "event: turn.completed" in live_resp.text

    # Global user stream (once=False) closes cleanly at short max_seconds
    user_live = client.get("/api/events/stream?max_seconds=0.2")
    assert user_live.status_code == 200
    assert "event: connected" in user_live.text

    # Direct wait_for_event wakes promptly on publish_event
    async def _run_wait():
        def _pub():
            time.sleep(0.05)
            turn_events.publish_event(pg, thread_id=thread_id, turn_id=turn_id, asked_by=me, event_type="ping", payload={})

        t = threading.Thread(target=_pub, daemon=True)
        t.start()
        t0 = time.monotonic()
        await turn_events.wait_for_event(pg, timeout=2.0)
        elapsed = time.monotonic() - t0
        t.join(timeout=2.0)
        return elapsed

    assert asyncio.run(_run_wait()) < 1.5


def test_concurrent_publish_assigns_unique_monotonic_seq(pg):
    thread_id = f"thread_{uuid4().hex[:10]}"
    turn_id = f"turn_{uuid4().hex[:12]}"

    def _pub(i: int):
        return turn_events.publish_event(
            pg, thread_id=thread_id, turn_id=turn_id, asked_by="conc_user",
            event_type="step.progress", payload={"i": i},
        )

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(_pub, range(12)))

    seqs = sorted(r["seq"] for r in results)
    assert seqs == list(range(1, 13))
    assert turn_events.safe_publish_event("", thread_id=thread_id, turn_id="", asked_by="u", event_type="x", payload={}) is None
