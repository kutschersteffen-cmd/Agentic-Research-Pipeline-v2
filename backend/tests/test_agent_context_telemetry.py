"""Tests for agent context engineering (tool-result clearing, thread compaction) and OpenTelemetry span helper."""
from __future__ import annotations

import json

import pytest

from arp.agent import quant_loop
from arp.agent.router import compact_earlier_turns, user_prompt
from arp.platform import telemetry
from arp.platform.semantic import openapi_sdk


def _fake_turn(index: int, artifact_id: str) -> dict:
    return {
        "turn_index": index,
        "status": "done",
        "code": f"RESULT = [{index}]",
        "summary": {
            "artifact_id": artifact_id,
            "status": "done",
            "kind": "table",
            "row_count": 100 + index,
            "provenance": {"capabilities": ["query_facts"], "tool_calls": 1},
            "columns": [{"name": "col_a", "type": "number", "nulls": 0}],
            "sample_rows": [[12345 + index]],
        },
    }


def test_quant_loop_clears_older_turn_payloads_but_keeps_recent_full(monkeypatch):
    monkeypatch.setattr(openapi_sdk, "artifacts", lambda: {"am_sdk": ""})
    turns = [_fake_turn(0, "art_0"), _fake_turn(1, "art_1"), _fake_turn(2, "art_2"), _fake_turn(3, "art_3")]
    prompt = quant_loop.build_prompt("analyze", turns, max_turns=5)

    # Turns 0 and 1 are older than RECENT_FULL_TURNS (2): sample_rows/columns cleared, artifact_id + provenance kept.
    assert "12345" not in prompt and "12346" not in prompt
    assert '"artifact_id": "art_0"' in prompt and '"cleared": true' in prompt
    assert '"artifact_id": "art_1"' in prompt
    # Turns 2 and 3 are the most recent 2 turns: full sample_rows preserved.
    assert "12347" in prompt and "12348" in prompt


def test_compact_earlier_turns_summarizes_without_replaying_raw_questions():
    assert compact_earlier_turns([]) is None
    earlier = [
        {"question": "q1", "route": "read", "capability": "query_facts", "context": {"company_id": "C1"}},
        {"question": "q2", "route": "code", "exploration_id": "exp_1", "context": {"taxonomy_id": "tax_1"}},
        {"question": "q3", "route": "plan", "plan_id": "pln_9", "context": {"company_id": "C1"}},
    ]
    summary = compact_earlier_turns(earlier)
    assert summary is not None
    assert "3 earlier turns" in summary
    assert "capabilities=query_facts" in summary
    assert "companies=C1" in summary
    assert "taxonomies=tax_1" in summary
    assert "exploration:exp_1" in summary and "plan:pln_9" in summary
    assert "Q: q1 ->" not in summary


def test_user_prompt_includes_earlier_summary_only_when_present():
    without = user_prompt("now?", {"workspace": "home"}, ["Q: a -> read: a"])
    assert "Earlier thread summary:" not in without
    with_summary = user_prompt("now?", {"workspace": "home"}, ["Q: a -> read: a"], earlier_summary="2 earlier turns; routes=read")
    assert "Earlier thread summary:\n2 earlier turns; routes=read" in with_summary
    assert json.dumps({"workspace": "home"}) in with_summary


def test_telemetry_span_notifies_listeners_and_records_errors():
    events: list[tuple[str, dict, BaseException | None]] = []

    def observer(name: str, attrs: dict, exc: BaseException | None) -> None:
        events.append((name, attrs, exc))

    telemetry.add_listener(observer)
    try:
        with telemetry.span("agent.turn", workspace="home", count=3, extra=None):
            pass
        with pytest.raises(ValueError, match="boom"), telemetry.span("sandbox.exec", tier="python"):
            raise ValueError("boom")
    finally:
        telemetry.remove_listener(observer)

    assert len(events) == 2
    assert events[0] == ("agent.turn", {"workspace": "home", "count": 3}, None)
    assert events[1][0] == "sandbox.exec"
    assert events[1][1] == {"tier": "python"}
    assert isinstance(events[1][2], ValueError)
