"""Hybrid recovery through the public selector with a controlled clock and fusion boundary."""

import asyncio
from concurrent.futures import CancelledError, ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from arp.retrieval import select_evidence
from tests.test_hybrid_retrieval import _chunk

FUSED = (["semantic", "lex"], "embed")


@pytest.fixture
def search(monkeypatch):
    chunks = [_chunk("lex", "capex plan"), _chunk("semantic", "electric vehicles"), _chunk("noise", "miscellaneous")]
    clock = SimpleNamespace(now=0)
    fusion = Mock(return_value=FUSED)
    monkeypatch.setattr(select_evidence, "time", SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr(select_evidence, "_fusion_states", {})
    monkeypatch.setattr(select_evidence, "_hybrid_fuse", fusion)

    def run(model="A", store=object(), enabled=True):
        trace = {}
        hits = select_evidence.select_relevant_chunks(
            chunks, ["capex"], max_chunks=1, require_hit=False, hybrid_retrieval_enabled=enabled,
            content_store=store, embed_model=model, explain=trace,
        )
        return [hit.chunk_id for hit in hits], trace

    fusion.side_effect = TimeoutError("DOC_SENTINEL")
    hits, trace = run()
    assert hits == ["lex"]
    assert trace["method"] == "bm25"
    assert trace["hybrid_status"] == "error"
    assert "DOC_SENTINEL" not in repr(trace)
    fusion.side_effect = None
    return run, clock, fusion


def test_warning_only_contains_class_name(search, caplog):
    assert [r.getMessage() for r in caplog.get_records("setup") if r.name == select_evidence.__name__] == [
        "Hybrid fusion unavailable TimeoutError"
    ]
    run, _, fusion = search
    fusion.side_effect = type("E" * 100, (Exception,), {})("DOC_SENTINEL")
    run("B")
    assert caplog.messages == ["Hybrid fusion unavailable " + "E" * 64]


def test_recovery_at_exact_boundary(search):
    run, clock, fusion = search
    clock.now = 29.999
    assert run()[1]["hybrid_status"] == "cooldown"
    assert fusion.call_count == 1
    clock.now = 30
    hits, trace = run()
    assert hits == ["semantic"]
    assert trace["hybrid_status"] == "recovered"
    assert trace["method"] == "hybrid"
    clock.now = 31
    assert run()[1]["hybrid_status"] == "healthy"


def test_cooldown_shared_by_stores_but_isolated_by_model(search):
    run, clock, _ = search
    clock.now = 1
    assert run(store=object())[1]["hybrid_status"] == "cooldown"
    assert run("B")[0] == ["semantic"]


@pytest.mark.parametrize(("enabled", "store", "status"), [
    (False, object(), "disabled"), (False, None, "disabled"), (True, None, "no_store"),
])
def test_disabled_and_missing_store_take_precedence(search, enabled, store, status):
    run, _, fusion = search
    hits, trace = run(enabled=enabled, store=store)
    assert hits == ["lex"]
    assert trace["hybrid_status"] == status
    assert fusion.call_count == 1


def test_failed_retry_restarts_window_from_completion(search):
    run, clock, fusion = search

    def slow_failure(*args, **kwargs):
        clock.now = 35
        raise TimeoutError

    clock.now = 30
    fusion.side_effect = slow_failure
    assert run()[1]["hybrid_status"] == "error"
    fusion.side_effect = None
    for clock.now in (59, 60, 64.999):
        assert run()[1]["hybrid_status"] == "cooldown"
    clock.now = 65
    assert run()[1]["hybrid_status"] == "recovered"


@pytest.mark.parametrize("error", [asyncio.CancelledError(), CancelledError()])
def test_cancelled_probe_propagates_and_rearms(search, error):
    run, clock, fusion = search
    clock.now = 30
    fusion.side_effect = error
    with pytest.raises(type(error)) as caught:
        run()
    assert caught.value is error
    fusion.side_effect = None
    clock.now = 59.999
    assert run()[1]["hybrid_status"] == "cooldown"
    clock.now = 60
    assert run()[0] == ["semantic"]


def test_concurrent_searches_return_lexical_before_probe_finishes(search):
    run, clock, fusion = search
    clock.now = 30
    entered, release = Barrier(2, timeout=5), Barrier(2, timeout=5)

    def probe(*args, **kwargs):
        entered.wait()
        release.wait()
        return FUSED

    fusion.side_effect = probe
    with ThreadPoolExecutor(max_workers=8) as pool:
        recovery = pool.submit(run)
        entered.wait()
        others = [pool.submit(run) for _ in range(7)]
        for other in others:
            hits, trace = other.result(timeout=3)
            assert hits == ["lex"]
            assert trace["hybrid_status"] == "probing"
        assert fusion.call_count == 2
        release.wait()
        assert recovery.result()[1]["hybrid_status"] == "recovered"
