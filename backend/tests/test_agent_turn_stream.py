"""Unit tests for POST /api/agent/turns/stream SSE streaming endpoint."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from arp.agent import loop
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
    dsn = ""  # no database: the answer comes without a stored audit trail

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
        loop,
        "run_read",
        lambda *_a, **_kw: {"status": "done", "result": {"answer_text": "AM opposes unequal voting rights."}},
    )
    req = agent_router.AgentTurnRequest(question="What is our stance on Big Tech?", context={"workspace": "stewardiq"})
    resp = await agent_router.stream_agent_turn(
        req,
        turns=store,
        llm=_FakeRouterLLM(routing),
        settings=Settings(),
        principal=Principal(user_id="u1", name="Analyst", role="analyst"),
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
    assert done_payload["result"]["answer_text"] == "AM opposes unequal voting rights."
    assert len(store.added) == 1


@pytest.mark.asyncio
async def test_stream_sends_the_data_of_a_read_before_the_answer_is_written(monkeypatch) -> None:
    store = _FakeTurnStore()
    read = TurnRouting(route="read", capability="query_votes", args={}, standalone_question="Q", reason="r", then_continue=True)
    writing = asyncio.Event()

    class _SlowWriter:
        steps = 0

        async def complete_structured(self, **_kw):
            self.steps += 1
            if self.steps > 1:
                await writing.wait()  # the model writes until the test has seen the data
            routing = read if self.steps == 1 else TurnRouting(route="answer", standalone_question="", reason="", text="We voted.")
            return routing, LLMUsage(input_tokens=1, output_tokens=1, model="gemini-4-hydrogen")

    monkeypatch.setattr(loop, "run_read", lambda *_a, **_kw: {"status": "done", "result": {"summary": {"total_items": 94}}})
    resp = await agent_router.stream_agent_turn(
        agent_router.AgentTurnRequest(question="How did we vote?", context={"workspace": "stewardiq"}), turns=store,
        llm=_SlowWriter(), settings=Settings(), principal=Principal(user_id="u1", name="Analyst", role="analyst"),
        reports=SimpleNamespace(), run_store=SimpleNamespace())
    events = []
    async for chunk in resp.body_iterator:
        events += _parse_sse(chunk)
        if events[-1][0] == "read":
            assert store.added == []
            writing.set()
    assert [n for n, _ in events] == ["status", "status", "read", "status", "delta", "done"]
    assert events[2][1] == {"capability": "query_votes", "result": {"summary": {"total_items": 94}}}
    assert events[3][1]["label"] == "Writing the answer…"
    assert events[-1][1]["narrative"] == "We voted."


@pytest.mark.asyncio
async def test_stream_agent_turn_emits_error_on_router_failure() -> None:
    store = _FakeTurnStore()
    req = agent_router.AgentTurnRequest(
        question="Compare carbon intensity across our holdings and explain the multi-year trend",
        context={"workspace": "stewardiq"},
    )
    resp = await agent_router.stream_agent_turn(
        req,
        turns=store,
        llm=_FakeRouterLLM(RuntimeError("upstream 503")),
        settings=Settings(),
        principal=Principal(user_id="u1", name="Analyst", role="analyst"),
        reports=SimpleNamespace(),
        run_store=SimpleNamespace(),
    )
    chunks = [chunk async for chunk in resp.body_iterator]
    events = _parse_sse("".join(c if isinstance(c, str) else c.decode() for c in chunks))
    assert events[-1][0] == "error"
    assert events[-1][1] == {"detail": "The model service did not answer.", "technical": "upstream 503"}  # spec nine-medium-ux-findings AC-29
    assert store.added == []


async def _error_event(failure: Exception) -> dict:
    resp = await agent_router.stream_agent_turn(
        agent_router.AgentTurnRequest(question="Compare carbon intensity across our holdings", context={"workspace": "stewardiq"}), turns=_FakeTurnStore(),
        llm=_FakeRouterLLM(failure), settings=Settings(), principal=Principal(user_id="u1", name="Analyst", role="analyst"),
        reports=SimpleNamespace(), run_store=SimpleNamespace())
    events = _parse_sse("".join([c if isinstance(c, str) else c.decode() async for c in resp.body_iterator]))
    assert events[-1][0] == "error"
    return events[-1][1]


@pytest.mark.asyncio
async def test_stream_names_the_model_service_and_keeps_its_error_as_technical() -> None:  # AC-29
    event = await _error_event(RuntimeError("Cannot connect to host 127.0.0.1:443"))
    assert event == {"detail": "The model service did not answer.", "technical": "Cannot connect to host 127.0.0.1:443"}


@pytest.mark.asyncio
async def test_stream_without_a_model_says_what_the_post_says_and_has_no_technical_text() -> None:  # AC-83
    from arp.core.errors import NotConfigured

    assert await _error_event(NotConfigured("ARP_GEMINI_API_KEY is not set")) == {"detail": "ARP_GEMINI_API_KEY is not set"}


@pytest.mark.asyncio
async def test_stream_names_a_used_up_limit() -> None:  # AC-84
    from google.genai import errors

    limit = errors.ClientError(429, {"error": {"code": 429, "message": "spending cap", "status": "RESOURCE_EXHAUSTED"}})
    event = await _error_event(limit)
    assert event["detail"] == "The model service has reached its limit. Try again later."
    assert "spending cap" in event["technical"]


def test_stream_helpers_cover_all_routes_and_text_extraction() -> None:
    assert agent_router._stage_label("read", "query_votes") == "Reading the votes…"
    assert agent_router._stage_label("code", None) == "Calculating…"
    assert agent_router._stage_label("documents", None) == "Searching the reports…"
    assert agent_router._stage_label("plan", None) == "Drafting the plan…"
    assert agent_router._stage_label("edit", None) == "Applying the edit…"

    assert agent_router._extract_stream_text({"narrative": "Exec summary"}) == "Exec summary"
    assert agent_router._extract_stream_text({"result": {"answer_text": "Answer"}}) == "Answer"
    assert agent_router._extract_stream_text({"result": []}) == ""


@pytest.mark.asyncio
async def test_dispatch_route_and_thread_history_branches(monkeypatch) -> None:
    from fastapi import HTTPException

    async def _fake_docs(*_a, **_kw):
        return {"status": "running", "desk_chat_id": "d1"}

    async def _fake_edit(*_a, **_kw):
        return {"status": "running", "refine_turn_id": "r1"}

    monkeypatch.setattr(agent_router, "_documents", _fake_docs)
    monkeypatch.setattr(agent_router, "_edit", _fake_edit)

    req = agent_router.AgentTurnRequest(question="Q", context={"workspace": "stewardiq"})
    principal = Principal(user_id="u1", name="Analyst", role="analyst")
    llm = _FakeRouterLLM(RuntimeError("unused"))
    s = Settings()
    ns = SimpleNamespace()

    # code and plan are not answered here: they are queued as `agent_turn` jobs (see test_agent_turn_job_pg.py)
    for route, key in [("documents", "desk_chat_id"), ("edit", "refine_turn_id")]:
        routing = TurnRouting(route=route, standalone_question="Q", reason="test")
        out = await agent_router._dispatch_inline(routing, "p", req, {}, None, s, principal, ns, ns, llm)
        assert key in out

    # Skill refusal path
    refusal_skill = SimpleNamespace(refusal=lambda _r, _c: "blocked by skill")
    out_refused = await agent_router._dispatch_inline(
        TurnRouting(route="documents", standalone_question="Q", reason="test"), "p", req, {}, refusal_skill, s, principal, ns, ns, llm,
    )
    assert out_refused["status"] == "failed" and out_refused["error"] == "blocked by skill"

    # Thread lookup 404 path
    class _MissingThreadStore(_FakeTurnStore):
        def history(self, thread_id: str, user_id: str):
            return None

    req_thread = agent_router.AgentTurnRequest(question="Q", thread_id="missing", context={"workspace": "stewardiq"})
    with pytest.raises(HTTPException) as exc_info:
        await agent_router.stream_agent_turn(req_thread, turns=_MissingThreadStore(), llm=llm, settings=s, principal=principal, reports=ns, run_store=ns)
    assert exc_info.value.status_code == 404
