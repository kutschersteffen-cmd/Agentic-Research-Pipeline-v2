"""Postgres acceptance tests for persistent turn event bus & Last-Event-ID SSE replay (AC-3)."""
from __future__ import annotations

import os
from uuid import uuid4

import pytest

from arp.agent.turn_events import events_for_turn, events_for_user, format_sse, latest_event_id, publish_event

DSN = os.environ.get("ARP_TEST_POSTGRES_DSN") or os.environ.get("ARP_POSTGRES_DSN", "")
pytestmark = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set")


def test_turn_events_persist_and_replay_after_id():
    thread_id = f"thread_{uuid4().hex[:10]}"
    turn_id = f"turn_{uuid4().hex[:12]}"
    user_id = f"user_{uuid4().hex[:8]}"

    ev1 = publish_event(
        DSN, thread_id=thread_id, turn_id=turn_id, asked_by=user_id,
        event_type="turn.created", payload={"step": 1},
    )
    ev2 = publish_event(
        DSN, thread_id=thread_id, turn_id=turn_id, asked_by=user_id,
        event_type="read.completed", payload={"step": 2},
    )
    ev3 = publish_event(
        DSN, thread_id=thread_id, turn_id=turn_id, asked_by=user_id,
        event_type="turn.completed", payload={"step": 3},
    )

    assert ev1["event_id"] < ev2["event_id"] < ev3["event_id"]
    assert [ev1["seq"], ev2["seq"], ev3["seq"]] == [1, 2, 3]
    assert latest_event_id(DSN, user_id) == ev3["event_id"]

    all_events = events_for_turn(DSN, turn_id, user_id)
    assert [e["event_id"] for e in all_events] == [ev1["event_id"], ev2["event_id"], ev3["event_id"]]

    replayed = events_for_turn(DSN, turn_id, user_id, after_event_id=ev1["event_id"])
    assert [e["event_id"] for e in replayed] == [ev2["event_id"], ev3["event_id"]]

    # Tenant isolation: another user cannot read this turn's events
    assert events_for_turn(DSN, turn_id, "other_user") == []

    user_events = events_for_user(DSN, user_id, after_event_id=ev1["event_id"])
    assert [e["event_id"] for e in user_events] == [ev2["event_id"], ev3["event_id"]]

    sse_frame = format_sse(ev2["event_type"], ev2["payload"], event_id=ev2["event_id"])
    assert f"id: {ev2['event_id']}\n" in sse_frame
    assert "event: read.completed\n" in sse_frame
