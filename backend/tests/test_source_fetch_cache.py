import json
import os

import httpx

from arp.research.taxonomy_sources import fetch as fetch_module
from arp.research.taxonomy_sources.fetch import _cache_paths, fetch_source_original


async def test_fetch_source_original_returns_cached_bytes_without_network(tmp_path):
    url = "https://iea.org/report.pdf"
    content_path, meta_path = _cache_paths(tmp_path, url)
    content_path.write_bytes(b"%PDF-1.4 fake pdf content")
    meta_path.write_text(json.dumps({"content_type": "application/pdf", "url": url}))

    # user_agent is irrelevant here since the cache hit must short-circuit
    # before any httpx call is made -- if this test reaches the network it
    # will hang/fail in a sandboxed environment, which is exactly what it's
    # checking against.
    result = await fetch_source_original(url, "test-agent", tmp_path)
    assert result is not None
    content, content_type = result
    assert content == b"%PDF-1.4 fake pdf content"
    assert content_type == "application/pdf"


async def test_corrupted_cache_entry_is_not_fatal(tmp_path, monkeypatch):
    url = "https://iea.org/report.pdf"
    content_path, meta_path = _cache_paths(tmp_path, url)
    content_path.write_bytes(b"stale")
    meta_path.write_text("not valid json")

    class _FailingClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc_info):
            return False

        def stream(self, *args, **kwargs):
            raise httpx.ConnectError("simulated network failure")

    monkeypatch.setattr(fetch_module.httpx, "AsyncClient", _FailingClient)

    # Falls through to a fetch attempt (network mocked to fail immediately)
    # -- confirming the corrupt cache entry doesn't raise on its own, it
    # just falls back to a real fetch, which then fails cleanly.
    result = await fetch_source_original(url, "test-agent", tmp_path)
    assert result is None


def _answer_with(monkeypatch, handler):
    """`fetch_source_original` talks through an httpx client whose transport answers with `handler`."""
    real = httpx.AsyncClient
    monkeypatch.setattr(fetch_module.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))


async def test_a_body_over_the_cap_is_refused_and_not_cached(tmp_path, monkeypatch, offline_dns):  # B3-06
    monkeypatch.setattr(fetch_module, "_MAX_ORIGINAL_BYTES", 10)
    _answer_with(monkeypatch, lambda request: httpx.Response(200, content=b"x" * 11, headers={"content-type": "application/pdf"}))
    assert await fetch_source_original("https://example.org/big.pdf", "ua", tmp_path) is None
    assert list(tmp_path.iterdir()) == []


async def test_a_declared_length_over_the_cap_is_refused_before_reading(tmp_path, monkeypatch, offline_dns):  # B3-06
    monkeypatch.setattr(fetch_module, "_MAX_ORIGINAL_BYTES", 10)
    _answer_with(monkeypatch, lambda request: httpx.Response(200, content=b"x", headers={"content-length": "11"}))
    assert await fetch_source_original("https://example.org/big.pdf", "ua", tmp_path) is None


async def test_a_body_within_the_cap_is_served_and_cached(tmp_path, monkeypatch, offline_dns):  # B3-06
    _answer_with(monkeypatch, lambda request: httpx.Response(200, content=b"<p>hi</p>", headers={"content-type": "text/html; charset=utf-8"}))
    assert await fetch_source_original("https://example.org/a", "ua", tmp_path) == (b"<p>hi</p>", "text/html")
    assert len(list(tmp_path.glob("*.bin"))) == 1


async def test_the_cache_drops_its_oldest_entries_at_the_cap(tmp_path, monkeypatch, offline_dns):  # B3-06
    monkeypatch.setattr(fetch_module, "_MAX_CACHED_ORIGINALS", 2)
    seeded = []
    for age, name in ((1000, "old"), (2000, "newer")):
        body, meta = _cache_paths(tmp_path, f"https://example.org/{name}")
        body.write_bytes(name.encode())
        meta.write_text(json.dumps({"content_type": "text/html", "url": name}))
        os.utime(body, (age, age))
        seeded.append((body, meta))
    _answer_with(monkeypatch, lambda request: httpx.Response(200, content=b"fresh", headers={"content-type": "text/html"}))
    await fetch_source_original("https://example.org/fresh", "ua", tmp_path)
    assert not seeded[0][0].exists() and not seeded[0][1].exists()  # the oldest entry, body and meta
    assert seeded[1][0].exists() and len(list(tmp_path.glob("*.bin"))) == 2
