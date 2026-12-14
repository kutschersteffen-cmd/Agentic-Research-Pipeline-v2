"""Slice 3 of postgres-job-engine: the rest of the background work is jobs, and a row whose job is gone ends `failed`
(AC-62, AC-68b)."""

from __future__ import annotations

import asyncio
import dataclasses
from datetime import timedelta

from sqlalchemy import func, update

from arp.config import get_settings
from arp.db import models as m
from arp.db.session import transaction
from arp.job_runtime.jobs import _KINDS, enqueue, work
from arp.research_desk import turn as desk_turn
from tests.job_helpers import run_queued

SLICE3_TIMEOUTS = {"desk_upload": 60 * 60, "desk_turn": 30 * 60, "run_review": 15 * 60, "schema_draft": 30 * 60,
                   "argus_run_review": 15 * 60, "profile_test": 2 * 60 * 60}


def test_the_kinds_take_one_attempt_end_their_row_when_given_up_and_sweep_their_orphans():
    assert {k: _KINDS[k].max_attempts for k in SLICE3_TIMEOUTS} == dict.fromkeys(SLICE3_TIMEOUTS, 1)
    assert {k: _KINDS[k].timeout_s for k in SLICE3_TIMEOUTS} == SLICE3_TIMEOUTS
    assert all(_KINDS[k].on_fail and _KINDS[k].sweep for k in (*SLICE3_TIMEOUTS, "refine_turn"))


def _turn(chat_id: int, minutes_old: int = 0) -> int:
    with transaction() as s:
        turn = m.DeskTurn(chat_id=chat_id, user_id="u", question="q", mode="quick", stages=[])
        s.add(turn)
        s.flush()
        s.execute(update(m.DeskTurn).where(m.DeskTurn.id == turn.id).values(created_at=func.now() - timedelta(minutes=minutes_old)))
        return turn.id


def _chat() -> int:
    with transaction() as s:
        chat = m.DeskChat(owner_id="u", title="New chat")
        s.add(chat)
        s.flush()
        return chat.id


def _status(turn_id: int) -> tuple[str, str | None, bool]:
    with transaction() as s:
        t = s.get(m.DeskTurn, turn_id)
        return t.status, t.error, t.finished_at is not None


def test_a_desk_turn_job_that_times_out_fails_its_turn(pg, monkeypatch):  # AC-62
    async def slow(params):
        await asyncio.sleep(5)

    monkeypatch.setitem(_KINDS, "desk_turn", dataclasses.replace(_KINDS["desk_turn"], handler=slow, timeout_s=1))
    turn_id = _turn(_chat())
    enqueue(pg, "desk_turn", {"turn_id": turn_id})
    (job,) = run_queued(pg)
    assert job["status"] == "failed"
    assert _status(turn_id) == ("failed", "interrupted", True)


def test_a_worker_starting_fails_the_old_turns_no_job_names_and_leaves_the_young_ones(pg):  # AC-68b
    first_chat, second_chat = _chat(), _chat()
    old, young = _turn(first_chat, minutes_old=6), _turn(second_chat, minutes_old=1)

    async def start_and_stop():
        stop = asyncio.Event()
        stop.set()
        await work(get_settings(), stop)

    asyncio.run(start_and_stop())
    assert _status(old) == ("failed", "interrupted", True)
    assert _status(young)[0] == "running"
    assert _turn(first_chat)  # the first chat takes a new turn: the running one no longer blocks it


def test_a_turn_a_job_names_is_not_swept_however_old(pg):
    chat = _chat()
    old = _turn(chat, minutes_old=30)
    enqueue(pg, "desk_turn", {"turn_id": old})
    assert desk_turn.sweep(pg) == 0
    assert _status(old)[0] == "running"
