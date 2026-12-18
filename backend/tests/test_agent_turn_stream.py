"""Unit tests for POST /api/agent/turns/stream SSE streaming endpoint."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from arp.agent.router import TurnRouting
from arp.api.routers import agent as agent_router
from arp.config import Settings
from arp.core.auth import Principal
from arp.platform.llm.base import LLMUsage


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for frame in raw.strip().split("\n\n"):
        ev = "message"
        data_lines: list[str] = []
        for line in frame.splitlines():
            if line.startswith("event:"):
                ev = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if data_lines:
            events.append((ev, json.loads("\n".join(data_lines))))
    return events


class _FakeTurnStore:
    def __init__(self) -> None:
        self.added: list[dict] = []

    def history(self, thread_id: str, user_id: str):
        return []

    def earlier_summary(self, thread_id: str, user_id: str):
        return None

    def add(self, turn: dict, user_id: str, context: dict) -> None:
        self.added.append(turn)


class _FakeRouterLLM:
    def __init__(self, routing: TurnRouting | Exception) -> None:
        self.routing = routing

    async def complete_structured(self, **_kw):
        if isinstance(self.routing, Exception):
            raise self.routing
        return self.routing, LLMUsage(input_tokens=50, output_tokens=20, model="gemini-4-hydrogen")


@pytest.mark.asyncio
async def test_stream_agent_turn_emits_status_delta_and_done(monkeypatch) -> None:
    store = _FakeTurnStore()
    routing = TurnRouting(
        route="read",
        capability="query_stewardship_policy",
        args={"query": "Big Tech"},
        standalone_question="What is our stance on Big Tech?",
        reason="Policy lookup.",
    )
    monkeypatch.setattr(
        agent_router,
        "run_read",
        lambda *_a, **_kw: {"status": "done", "result": {"answer_text": "DWS opposes unequal voting rights."}},
    )
    req = agent_router.AgentTurnRequest(question="What is our stance on Big Tech?", context={"workspace": "stewardiq"})
    resp = await agent_router.stream_agent_turn(
        req,
        turns=store,
        llm=_FakeRouterLLM(routing),
        settings=Settings(),
        principal=Principal(user_id="u1", name="Analyst", role="analyst"),
        explorations=SimpleNamespace(),
        plan_store_=SimpleNamespace(),
        reports=SimpleNamespace(),
        run_store=SimpleNamespace(),
    )
    assert resp.media_type == "text/event-stream"
    chunks = [chunk async for chunk in resp.body_iterator]
    events = _parse_sse("".join(c if isinstance(c, str) else c.decode() for c in chunks))
    names = [name for name, _ in events]
    assert names[0] == "status"
    assert events[0][1]["stage"] == "routing"
    assert "delta" in names
    assert names[-1] == "done"
    done_payload = events[-1][1]
    assert done_payload["route"] == "read"
    assert done_payload["result"]["answer_text"] == "DWS opposes unequal voting rights."
    assert len(store.added) == 1


@pytest.mark.asyncio
async def test_stream_agent_turn_emits_error_on_router_failure() -> None:
    store = _FakeTurnStore()
    req = agent_router.AgentTurnRequest(question="What is our stance?", context={"workspace": "stewardiq"})
    resp = await agent_router.stream_agent_turn(
        req,
        turns=store,
        llm=_FakeRouterLLM(RuntimeError("upstream 503")),
        settings=Settings(),
        principal=Principal(user_id="u1", name="Analyst", role="analyst"),
        explorations=SimpleNamespace(),
        plan_store_=SimpleNamespace(),
        reports=SimpleNamespace(),
        run_store=SimpleNamespace(),
    )
    chunks = [chunk async for chunk in resp.body_iterator]
    events = _parse_sse("".join(c if isinstance(c, str) else c.decode() for c in chunks))
    assert events[-1][0] == "error"
    assert "router model failed" in events[-1][1]["detail"]
    assert store.added == []
