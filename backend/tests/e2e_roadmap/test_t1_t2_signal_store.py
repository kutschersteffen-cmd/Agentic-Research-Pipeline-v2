"""Area 13 (Feature 27 / PR F7): Signal Store, Retries, 10 req/s SEC Limiter, Light Scan Worker & Health API."""

from __future__ import annotations

import asyncio
import hashlib
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import numpy as np
import pytest

from arp.config import Settings
from arp.db.postgres_schema import ensure_schema
from arp.schemas.emerging_themes import MentionSourceType, RawMention


def _raw_mention(
    url: str,
    title: str,
    text: str,
    *,
    source: MentionSourceType = MentionSourceType.GDELT,
    published_at: str | None = "2026-11-10T12:00:00+00:00",
) -> RawMention:
    return RawMention(
        source_type=source,
        title=title,
        text=text,
        url=url,
        raw_entity_names=["Acme"],
        published_at=published_at,
        published_at_is_estimated=published_at is None,
    )


# ---------------------------------------------------------------------------
# Tier 1 — Happy Path (6 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier1
def test_t1_signal_store_schema_placement_and_worker_scheduler_wiring(isolated_pg_schema):
    """SignalSourceType has 5 values; SignalStore is in emerging_themes; LightScanScheduler mounts in worker/main.py."""
    from arp.api import deps as api_deps
    from arp.emerging_themes.scheduler import LightScanScheduler
    from arp.emerging_themes.signal_store import SignalStore
    from arp.platform.interval_scheduler import IntervalScheduler
    from arp.schemas.emerging_themes import LightScanScheduleConfig, SignalSourceType
    from arp.worker import main as worker_main

    schema_dsn, _ = isolated_pg_schema
    ensure_schema(schema_dsn)
    assert {v.value for v in SignalSourceType} == {"news", "filings", "regulators", "research", "jobs"}
    assert SignalStore is not None
    assert hasattr(api_deps, "get_signal_store")
    assert hasattr(api_deps, "get_light_scan_scheduler")
    assert issubclass(LightScanScheduler, IntervalScheduler)
    cfg = LightScanScheduleConfig()
    assert cfg.enabled is False and cfg.interval_hours == 24.0 and cfg.last_scan_id is None

    schedulers = worker_main._build_schedulers()
    assert any(isinstance(s, LightScanScheduler) for s in schedulers)


@pytest.mark.tier1
def test_t1_signal_store_add_dedupe_hash_and_read_items_window(isolated_pg_schema, monkeypatch):
    """SignalStore computes exact sha256 content_hash, deduplicates whitespace variants, and sorts read_items."""
    from arp.emerging_themes.signal_store import SignalStore
    from arp.retrieval import embeddings
    from arp.schemas.emerging_themes import SignalSourceType

    schema_dsn, _ = isolated_pg_schema
    ensure_schema(schema_dsn)
    monkeypatch.setattr(embeddings, "embed_texts", lambda texts, **_kw: np.ones((len(texts), 384), dtype=np.float32))

    store = SignalStore(schema_dsn)
    t1 = datetime(2026, 11, 10, 10, 0, tzinfo=UTC)
    t2 = datetime(2026, 11, 10, 14, 0, tzinfo=UTC)

    m1 = _raw_mention("https://ex.com/a", "  Solid  State  ", "New\tbattery   line.", published_at="2026-11-10")
    m1_dup = _raw_mention("https://ex.com/a", "Solid State", "New battery line.", published_at="2026-11-10")
    m2 = _raw_mention(
        "https://ex.com/b",
        "10-K filing",
        "Water risk.",
        source=MentionSourceType.EDGAR_FTS,
        published_at="2026-11-10T11:00:00+00:00",
    )

    inserted = store.add_items([m1, m1_dup, m2], seen_at=t1)
    assert inserted == 2
    expected_hash = hashlib.sha256(b"https://ex.com/a\nSolid State\nNew battery line.").hexdigest()

    inserted_again = store.add_items([m1_dup], seen_at=t2)
    assert inserted_again == 0

    items = store.read_items(since=datetime(2026, 11, 9, tzinfo=UTC))
    assert len(items) == 2
    assert items[0].content_hash == expected_hash
    assert items[0].published_at == "2026-11-10T00:00:00+00:00"
    assert items[0].first_seen_at.startswith("2026-11-10T10:00:00")
    assert items[0].last_seen_at.startswith("2026-11-10T14:00:00")

    filings_only = store.read_items(since=datetime(2026, 11, 9, tzinfo=UTC), source_types=[SignalSourceType.FILINGS])
    assert len(filings_only) == 1 and filings_only[0].source_type == SignalSourceType.FILINGS


@pytest.mark.tier1
async def test_t1_signal_fetchers_retry_429_503_and_send_user_agent(monkeypatch):
    """GdeltSource retries 429->503->200 with failed_requests=0; EDGAR & RSS send User-Agent header."""
    from arp.emerging_themes.ingestion import base as ing_base
    from arp.emerging_themes.ingestion.edgar_fts import EdgarFullTextSearchSource
    from arp.emerging_themes.ingestion.gdelt import GdeltSource
    from arp.emerging_themes.ingestion.regulatory_rss import RegulatoryRssSource

    monkeypatch.setattr(ing_base, "RETRY_DELAYS_SECONDS", (0.0, 0.0))
    attempts = 0

    def gdelt_handler(_req: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, text="rate limited")
        if attempts == 2:
            return httpx.Response(503, text="unavailable")
        return httpx.Response(200, json={"articles": [{"url": "https://n.ex/1", "title": "Grid", "seendate": "20261110T000000Z"}]})

    src = GdeltSource(query_terms=["one"], transport=httpx.MockTransport(gdelt_handler))
    mentions = await src.fetch(since=datetime(2026, 11, 1, tzinfo=UTC))
    assert attempts == 3
    assert src.failed_requests == 0
    assert len(mentions) >= 1

    seen_ua: list[str] = []

    def ua_handler(req: httpx.Request) -> httpx.Response:
        seen_ua.append(req.headers.get("user-agent", ""))
        if "efts.sec.gov" in str(req.url):
            return httpx.Response(200, json={"hits": {"hits": []}})
        return httpx.Response(200, text="<rss><channel></channel></rss>")

    tr = httpx.MockTransport(ua_handler)
    edgar = EdgarFullTextSearchSource("ARP-Test research@example.com", transport=tr)
    rss = RegulatoryRssSource("ARP-Test research@example.com", transport=tr)
    await edgar.fetch(since=datetime(2026, 11, 1, tzinfo=UTC))
    await rss.fetch(since=datetime(2026, 11, 1, tzinfo=UTC))
    assert seen_ua and all("ARP-Test" in ua for ua in seen_ua)


@pytest.mark.tier1
async def test_t1_signal_light_scan_records_scan_without_llm_runs_or_topics(isolated_pg_schema, isolated_env, monkeypatch):
    """run_light_scan ingests items, writes kind='light' scan (run_id=None, unclustered_share=None), creates no run/period."""
    from arp.db.runs import RunStore
    from arp.emerging_themes.ingestion.base import MentionSource
    from arp.emerging_themes.pipeline import run_light_scan
    from arp.emerging_themes.signal_store import SignalStore
    from arp.retrieval import embeddings
    from arp.storage.topic_store import TopicStateStore

    schema_dsn, _ = isolated_pg_schema
    ensure_schema(schema_dsn)
    monkeypatch.setattr(embeddings, "embed_texts", lambda texts, **_kw: np.ones((len(texts), 384), dtype=np.float32))

    class StubSource(MentionSource):
        name = "gdelt"

        async def fetch(self, since: datetime) -> list[RawMention]:
            self.failed_requests = 0
            return [_raw_mention("https://ex.com/ls1", "Grid Storage", "Utility battery capex.")]

    store = SignalStore(schema_dsn)
    scan = await run_light_scan([StubSource()], store, Settings())
    assert scan.kind == "light"
    assert scan.run_id is None
    assert scan.unclustered_share is None
    assert scan.items_fetched["gdelt"] == 1
    assert scan.items_new["gdelt"] == 1
    assert scan.fetch_failures["gdelt"] == 0
    assert RunStore(schema_dsn, isolated_env["runs_dir"]).list_runs("emerging_themes") == []
    assert TopicStateStore(isolated_env["emerging_themes_state_dir"] / "topics", dsn=schema_dsn).list_periods() == []


@pytest.mark.tier1
def test_t1_signal_light_scan_schedule_and_health_endpoints(isolated_pg_schema, isolated_env, api_client, set_principal):
    """GET/PUT /light-scan-schedule and GET /health return exact defaults, updated schedule, and newest-first scans."""
    from arp.emerging_themes.signal_store import SignalStore
    from arp.schemas.emerging_themes import SignalScan

    schema_dsn, _ = isolated_pg_schema
    ensure_schema(schema_dsn)
    set_principal("analyst", "alice", "Alice")

    g1 = api_client.get("/api/emerging-themes/light-scan-schedule")
    assert g1.status_code == 200, g1.text
    assert g1.json()["enabled"] is False
    assert g1.json()["interval_hours"] == 24.0

    p1 = api_client.put("/api/emerging-themes/light-scan-schedule", json={"enabled": True, "interval_hours": 12.0})
    assert p1.status_code == 200, p1.text
    assert p1.json()["enabled"] is True and p1.json()["interval_hours"] == 12.0

    store = SignalStore(schema_dsn)
    now = datetime.now(UTC)
    store.record_scan(
        SignalScan(
            scan_id="scan_older",
            kind="light",
            run_id=None,
            started_at=(now - timedelta(hours=2)).isoformat(),
            finished_at=(now - timedelta(hours=2)).isoformat(),
            items_fetched={"gdelt": 1},
            items_new={"gdelt": 1},
        )
    )
    store.record_scan(
        SignalScan(
            scan_id="scan_newer",
            kind="full",
            run_id="run_1",
            started_at=(now - timedelta(hours=1)).isoformat(),
            finished_at=(now - timedelta(hours=1)).isoformat(),
            items_fetched={"gdelt": 2},
            items_new={"gdelt": 2},
            unclustered_share=0.25,
        )
    )

    h = api_client.get("/api/emerging-themes/health?limit=1")
    assert h.status_code == 200, h.text
    scans = h.json()["scans"]
    assert len(scans) == 1 and scans[0]["scan_id"] == "scan_newer"


@pytest.mark.tier1
async def test_t1_signal_full_scan_fetch_false_reads_store_without_calling_sources(
    isolated_pg_schema, isolated_env, monkeypatch, fake_llm
):
    """execute_emerging_themes_run(..., signal_store=store, fetch=False) reads store and skips all sources."""
    from arp.db.runs import RunStore
    from arp.emerging_themes import pipeline as et_pipe
    from arp.emerging_themes.signal_store import SignalStore
    from arp.retrieval import embeddings
    from arp.schemas.emerging_themes import ExtractedTag
    from arp.storage.topic_store import TopicStateStore

    schema_dsn, _ = isolated_pg_schema
    ensure_schema(schema_dsn)
    monkeypatch.setattr(embeddings, "embed_texts", lambda texts, **_kw: np.ones((len(texts), 384), dtype=np.float32))

    store = SignalStore(schema_dsn)
    store.add_items([_raw_mention("https://ex.com/f1", "Grid HVDC", "HVDC subsea cable order.")], seen_at=datetime.now(UTC))

    class MustNotFetch:
        name = "gdelt"
        failed_requests = 0

        async def fetch(self, since: datetime):
            raise AssertionError("fetch=False must never invoke sources")

    from arp.llm.base import LLMUsage

    async def _fake_tag(m, _llm, fuzzy_threshold=0.92):
        return (
            [ExtractedTag(mention_id=m.mention_id, label="HVDC", claim="Order", quote="HVDC", grounded=True)],
            LLMUsage(),
        )

    monkeypatch.setattr(et_pipe, "tag_mention", _fake_tag)

    run_store = RunStore(schema_dsn, isolated_env["runs_dir"])
    topic_store = TopicStateStore(isolated_env["emerging_themes_state_dir"] / "topics", dsn=schema_dsn)
    run_id = et_pipe.create_emerging_themes_run(run_store, [], triggered_by="test")
    await et_pipe.execute_emerging_themes_run(
        run_id,
        [],
        llm=fake_llm({}),
        settings=Settings(),
        run_store=run_store,
        topic_store=topic_store,
        sources=[MustNotFetch()],
        signal_store=store,
        fetch=False,
    )
    scans = store.latest_scans(5)
    assert any(s.kind == "full" and s.run_id == run_id for s in scans)


# ---------------------------------------------------------------------------
# Tier 2 — Boundary & Negative Checks (6 tests)
# ---------------------------------------------------------------------------


@pytest.mark.tier2
def test_t2_signal_store_embedding_failure_swallowed_and_unparseable_date_estimated(isolated_pg_schema, monkeypatch):
    """embed_texts RuntimeError does not prevent item persistence; bad published_at becomes None + estimated=True."""
    from arp.emerging_themes.signal_store import SignalStore
    from arp.retrieval import embeddings

    schema_dsn, _ = isolated_pg_schema
    ensure_schema(schema_dsn)
    monkeypatch.setattr(embeddings, "embed_texts", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("embed down")))

    store = SignalStore(schema_dsn)
    bad_date = _raw_mention("https://ex.com/bad", "Bad Date", "Body text.", published_at="not-a-valid-date")
    count = store.add_items([bad_date], seen_at=datetime(2026, 11, 10, 12, 0, tzinfo=UTC))
    assert count == 1
    items = store.read_items(since=datetime(2026, 11, 1, tzinfo=UTC))
    assert len(items) == 1
    assert items[0].published_at is None
    assert items[0].published_at_is_estimated is True


@pytest.mark.tier2
async def test_t2_signal_fetchers_do_not_retry_404_and_count_failed_requests(monkeypatch):
    """HTTP 404 is NOT retried (1 attempt, failed_requests=1); ConnectError retries 3x then failed_requests=1."""
    from arp.emerging_themes.ingestion import base as ing_base
    from arp.emerging_themes.ingestion.gdelt import GdeltSource

    monkeypatch.setattr(ing_base, "RETRY_DELAYS_SECONDS", (0.0, 0.0))
    calls_404 = 0

    def handler_404(_req: httpx.Request) -> httpx.Response:
        nonlocal calls_404
        calls_404 += 1
        return httpx.Response(404, text="not found")

    s404 = GdeltSource(query_terms=["one"], transport=httpx.MockTransport(handler_404))
    await s404.fetch(since=datetime(2026, 11, 1, tzinfo=UTC))
    assert calls_404 == 1 and s404.failed_requests == 1

    calls_err = 0

    def handler_err(req: httpx.Request) -> httpx.Response:
        nonlocal calls_err
        calls_err += 1
        raise httpx.ConnectError("refused", request=req)

    serr = GdeltSource(query_terms=["one"], transport=httpx.MockTransport(handler_err))
    await serr.fetch(since=datetime(2026, 11, 1, tzinfo=UTC))
    assert calls_err == 3 and serr.failed_requests == 1


@pytest.mark.tier2
async def test_t2_signal_sec_shared_rate_limiter_enforces_10_rps_across_concurrent_fetches(monkeypatch):
    """Process-wide SEC limiter spaces concurrent sec.gov request starts by >=0.099s (>=10 req/s cap)."""
    from arp.emerging_themes.ingestion import base as ing_base
    from arp.emerging_themes.ingestion.edgar_fts import EdgarFullTextSearchSource

    monkeypatch.setattr(ing_base, "RETRY_DELAYS_SECONDS", (0.0, 0.0))
    starts: list[float] = []

    def handler(_req: httpx.Request) -> httpx.Response:
        starts.append(time.monotonic())
        return httpx.Response(200, json={"hits": {"hits": []}})

    sources = [EdgarFullTextSearchSource("ARP-Test a@b.com", transport=httpx.MockTransport(handler)) for _ in range(4)]
    await asyncio.gather(*(s.fetch(since=datetime(2026, 11, 1, tzinfo=UTC)) for s in sources))
    assert len(starts) >= 4
    starts.sort()
    gaps = [starts[i + 1] - starts[i] for i in range(len(starts) - 1)]
    assert all(g >= 0.095 for g in gaps), f"SEC rate limiter violated: gaps={gaps}"


@pytest.mark.tier2
async def test_t2_signal_light_scan_survives_raising_source_and_records_failure(isolated_pg_schema, monkeypatch):
    """If one source raises in run_light_scan, sibling sources still complete and fetch_failures[bad]=1."""
    from arp.emerging_themes.ingestion.base import MentionSource
    from arp.emerging_themes.pipeline import run_light_scan
    from arp.emerging_themes.signal_store import SignalStore
    from arp.retrieval import embeddings

    schema_dsn, _ = isolated_pg_schema
    ensure_schema(schema_dsn)
    monkeypatch.setattr(embeddings, "embed_texts", lambda texts, **_kw: np.ones((len(texts), 384), dtype=np.float32))

    class BoomSource(MentionSource):
        name = "boom"

        async def fetch(self, since: datetime):
            raise RuntimeError("network exploded")

    class GoodSource(MentionSource):
        name = "gdelt"

        async def fetch(self, since: datetime):
            self.failed_requests = 0
            return [_raw_mention("https://ex.com/good", "Good", "Text")]

    scan = await run_light_scan([BoomSource(), GoodSource()], SignalStore(schema_dsn), Settings())
    assert scan.fetch_failures["boom"] == 1
    assert scan.items_fetched["boom"] == 0
    assert scan.items_fetched["gdelt"] == 1
    assert scan.items_new["gdelt"] == 1


@pytest.mark.tier2
def test_t2_signal_schedule_and_health_validation_422_and_auth_401(isolated_pg_schema, api_client, set_principal, clear_auth):
    """PUT /light-scan-schedule interval<=0 -> 422; GET /health limit=0/51 -> 422; unauth -> 401."""
    schema_dsn, _ = isolated_pg_schema
    ensure_schema(schema_dsn)
    set_principal("analyst", "alice", "Alice")

    bad_sched = api_client.put("/api/emerging-themes/light-scan-schedule", json={"enabled": True, "interval_hours": 0})
    assert bad_sched.status_code == 422
    assert bad_sched.json()["detail"] == "Interval must be greater than 0 hours."

    assert api_client.get("/api/emerging-themes/health?limit=0").status_code == 422
    assert api_client.get("/api/emerging-themes/health?limit=51").status_code == 422

    clear_auth()
    assert api_client.get("/api/emerging-themes/health").status_code == 401
    assert api_client.get("/api/emerging-themes/light-scan-schedule").status_code == 401


@pytest.mark.tier2
def test_t2_signal_light_scan_never_started_in_fastapi_lifespan():
    """v2 constitution: LightScanScheduler must NOT be started inside arp/api/main.py lifespan."""
    from arp.api import main as api_main
    from arp.emerging_themes.scheduler import LightScanScheduler

    assert LightScanScheduler is not None
    src = Path(api_main.__file__).read_text(encoding="utf-8")
    assert "get_light_scan_scheduler" not in src
    assert "LightScanScheduler" not in src
