"""The worker's recurring tasks (arp/worker/clocks.py)."""

from __future__ import annotations

import asyncio
import contextlib

import pytest

from arp.config import Settings
from arp.worker import clocks
from arp.worker.clocks import CLOCKS, Clock, run_clock


async def _turns(clock: Clock, wait: float) -> None:
    task = asyncio.create_task(run_clock(clock, Settings(anthropic_api_key="unused")))
    await asyncio.sleep(wait)
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


async def test_a_failed_turn_is_logged_and_the_next_one_comes(caplog):
    turns = []

    async def turn(settings):
        turns.append(settings)
        raise RuntimeError("database away")

    await _turns(Clock("test task", 0.01, turn), 0.2)
    assert len(turns) > 1
    assert "test task failed" in caplog.text


async def test_the_first_turn_comes_at_once_and_the_next_after_the_interval():
    turns = []

    async def turn(settings):
        turns.append(settings)

    await _turns(Clock("test task", 60, turn), 0.1)
    assert len(turns) == 1


@pytest.mark.parametrize(("connected", "checks"), [(True, 1), (False, 0)])
async def test_the_tracker_control_needs_both_connections(monkeypatch, connected, checks):
    done = []
    monkeypatch.setattr(clocks, "set_up", lambda settings: connected)
    monkeypatch.setattr(clocks, "TrackerStore", lambda dsn: "store")
    monkeypatch.setattr(clocks, "run_check", lambda settings, store: done.append(store))
    await clocks.tracker_control(Settings(anthropic_api_key="unused", postgres_dsn="postgresql+psycopg://arp:arp@localhost/arp"))
    assert len(done) == checks


def test_each_task_has_its_own_name():
    assert len({clock.name for clock in CLOCKS}) == len(CLOCKS)
