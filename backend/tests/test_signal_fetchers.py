"""Theme Radar signal store, slice b (spec theme-radar-signal-store): fetcher retries, failed_requests,
transport injection, SEC 10 req/s rate limit, RSS User-Agent, and parsing parity (AC-14 through AC-20c)."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from arp.config import Settings
from arp.emerging_themes.ingestion import base as ingestion_base
from arp.emerging_themes.ingestion.edgar_fts import EdgarFullTextSearchSource
from arp.emerging_themes.ingestion.gdelt import GdeltSource
from arp.emerging_themes.ingestion.regulatory_rss import RegulatoryRssSource
from arp.emerging_themes.scheduler import default_sources

pytestmark = pytest.mark.usefixtures("offline_dns")  # the RSS source guards its fetches with the SSRF hook
SINCE = datetime(2026, 11, 1, tzinfo=UTC)
UA = "Acme research@acme.example"


@pytest.fixture
def zero_retry_delays(monkeypatch):
    monkeypatch.setattr(ingestion_base, "RETRY_DELAYS_SECONDS", (0.0, 0.0))


async def test_ac14_gdelt_retries_429_and_503_then_succeeds(zero_retry_delays):
    calls: list[str] = []
    first_term_responses = [
        httpx.Response(429),
        httpx.Response(503),
        httpx.Response(
            200,
            json={
                "articles": [
                    {"title": "Battery deal 1", "url": "https://n.example/1"},
                    {"title": "Battery deal 2", "url": "https://n.example/2"},
                ]
            },
        ),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        term = request.url.params["query"]
        calls.append(term)
        if term == "t1":
            return first_term_responses.pop(0)
        return httpx.Response(200, json={"articles": []})

    source = GdeltSource(query_terms=["t1", "t2", "t3", "t4"], transport=httpx.MockTransport(handler))
    mentions = await source.fetch(SINCE)

    assert len(mentions) == 2
    assert calls.count("t1") == 3
    assert source.failed_requests == 0


async def test_ac15_gdelt_retries_connect_error_three_times_and_continues(zero_retry_delays):
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        term = request.url.params["query"]
        calls.append(term)
        if term == "t1":
            raise httpx.ConnectError("connection refused", request=request)
        return httpx.Response(200, json={"articles": [{"title": f"News {term}", "url": f"https://n.example/{term}"}]})

    source = GdeltSource(query_terms=["t1", "t2", "t3", "t4"], transport=httpx.MockTransport(handler))
    mentions = await source.fetch(SINCE)

    assert calls.count("t1") == 3
    assert len(mentions) == 3
    assert source.failed_requests == 1


async def test_ac16_gdelt_404_not_retried_and_counts_failure(zero_retry_delays):
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        term = request.url.params["query"]
        calls.append(term)
        if term == "t1":
            return httpx.Response(404)
        return httpx.Response(200, json={"articles": []})

    source = GdeltSource(query_terms=["t1", "t2"], transport=httpx.MockTransport(handler))
    mentions = await source.fetch(SINCE)

    assert mentions == []
    assert calls.count("t1") == 1
    assert source.failed_requests == 1


async def test_gdelt_and_edgar_non_json_fail_without_retry(zero_retry_delays):
    gdelt_calls = 0

    def bad_json_gdelt(_request: httpx.Request) -> httpx.Response:
        nonlocal gdelt_calls
        gdelt_calls += 1
        return httpx.Response(200, text="<html>not json</html>")

    gdelt = GdeltSource(query_terms=["t1"], transport=httpx.MockTransport(bad_json_gdelt))
    assert await gdelt.fetch(SINCE) == []
    assert gdelt_calls == 1
    assert gdelt.failed_requests == 1

    edgar_calls = 0

    def bad_json_edgar(_request: httpx.Request) -> httpx.Response:
        nonlocal edgar_calls
        edgar_calls += 1
        return httpx.Response(200, text="not json")

    edgar = EdgarFullTextSearchSource(UA, query_terms=["t1"], forms="8-K", transport=httpx.MockTransport(bad_json_edgar))
    assert await edgar.fetch(SINCE) == []
    assert edgar_calls == 1
    assert edgar.failed_requests == 1


async def test_ac17_unpatched_retry_delays_wait_1s_then_2s():
    starts: list[float] = []
    statuses = [503, 503, 200]

    def handler(_request: httpx.Request) -> httpx.Response:
        starts.append(time.monotonic())
        status = statuses.pop(0)
        if status == 200:
            return httpx.Response(200, json={"articles": []})
        return httpx.Response(status)

    source = GdeltSource(query_terms=["t1"], transport=httpx.MockTransport(handler))
    await source.fetch(SINCE)

    assert len(starts) == 3
    assert starts[1] - starts[0] >= 1.0
    assert starts[2] - starts[1] >= 2.0
    assert source.failed_requests == 0


async def test_ac18_edgar_rate_limited_to_10_req_per_second(zero_retry_delays):
    starts: list[float] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        starts.append(time.monotonic())
        return httpx.Response(200, json={"hits": {"hits": []}})

    terms = [f"term_{i}" for i in range(25)]
    source = EdgarFullTextSearchSource(UA, query_terms=terms, transport=httpx.MockTransport(handler))
    await source.fetch(SINCE)

    assert len(starts) == 25
    for i in range(len(starts) - 10):
        assert starts[i + 10] - starts[i] >= 0.99


async def test_ac19_default_sources_send_edgar_user_agent_for_edgar_and_rss(zero_retry_delays):
    seen_headers: list[tuple[str, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append((request.url.host, request.headers.get("User-Agent")))
        if request.url.host == "efts.sec.gov":
            return httpx.Response(200, json={"hits": {"hits": []}})
        return httpx.Response(200, text='<rss version="2.0"><channel></channel></rss>')

    sources = default_sources(Settings(edgar_user_agent=UA), transport=httpx.MockTransport(handler))
    edgar = next(s for s in sources if s.name == "edgar_fts")
    rss = next(s for s in sources if s.name == "regulatory_rss")

    await edgar.fetch(SINCE)
    await rss.fetch(SINCE)

    assert len(seen_headers) == 10
    assert all(ua == UA for _host, ua in seen_headers)


async def test_ac19b_concurrent_edgar_and_sec_rss_share_rate_limiter(zero_retry_delays, monkeypatch):
    # Record when the limiter lets each call through (B6-09), not when the handler runs: on a busy runner the handler can be
    # delayed, which shortens the gap seen between two handler clocks while the limiter kept its 0.1 s.
    grants: list[float] = []
    wait_for_slot = ingestion_base._wait_for_sec_slot

    async def spy() -> None:
        await wait_for_slot()
        grants.append(ingestion_base._sec_last_start)  # set inside the limiter's lock; no other call runs before this line

    monkeypatch.setattr(ingestion_base, "_wait_for_sec_slot", spy)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "efts.sec.gov":
            return httpx.Response(200, json={"hits": {"hits": []}})
        return httpx.Response(200, text='<rss version="2.0"><channel></channel></rss>')

    transport = httpx.MockTransport(handler)
    edgar = EdgarFullTextSearchSource(UA, query_terms=[f"q{i}" for i in range(5)], transport=transport)
    rss = RegulatoryRssSource(
        UA,
        feed_urls=["https://www.sec.gov/news/pressreleases.rss"] * 5,
        transport=transport,
    )

    await asyncio.gather(edgar.fetch(SINCE), rss.fetch(SINCE))

    assert len(grants) == 10
    for prev, curr in zip(grants, grants[1:], strict=False):
        assert curr - prev >= 0.099  # the limiter spaces calls 0.1 s; 1 ms for the event loop's timer resolution


async def test_ac20_gdelt_parsing_unchanged(zero_retry_delays):
    payload = {"articles": [{"title": "Grid deal", "url": "https://n.example/1"}, {"title": "", "url": "https://n.example/2"}]}
    source = GdeltSource(query_terms=["q"], transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=payload)))
    mentions = await source.fetch(SINCE)

    assert len(mentions) == 1
    m = mentions[0]
    assert m.source_type.value == "gdelt"
    assert m.title == "Grid deal"
    assert m.text == "Grid deal"
    assert m.url == "https://n.example/1"
    assert m.published_at is None
    assert m.published_at_is_estimated is True


async def test_ac20b_edgar_parsing_unchanged(zero_retry_delays):
    payload = {
        "hits": {
            "hits": [
                {
                    "_source": {
                        "display_names": ["Acme Corp (CIK 0000012345)"],
                        "adsh": "0000012345-26-000001",
                        "ciks": ["0000012345"],
                        "root_forms": ["8-K"],
                        "file_date": "2026-11-10",
                    },
                    "highlight": {"text": ["new plant"]},
                }
            ]
        }
    }
    source = EdgarFullTextSearchSource(
        UA, query_terms=["q"], transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=payload))
    )
    mentions = await source.fetch(SINCE)

    assert len(mentions) == 1
    m = mentions[0]
    assert m.source_type.value == "edgar_fts"
    assert m.title == "8-K filed by Acme Corp (CIK 0000012345)"
    assert m.text == "new plant"
    assert m.url == "https://www.sec.gov/Archives/edgar/data/12345/000001234526000001/0000012345-26-000001-index.htm"
    assert m.raw_entity_names == ["Acme Corp"]
    assert m.published_at == "2026-11-10"


async def test_ac20c_rss_parsing_unchanged_and_unparseable_feed_not_a_failure(zero_retry_delays):
    rss_xml = (
        '<rss version="2.0"><channel><item>'
        "<title>Fed statement</title><link>https://r.example/1</link><description>Rates held</description>"
        "</item></channel></rss>"
    )
    source = RegulatoryRssSource(
        UA,
        feed_urls=["https://r.example/feed"],
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, text=rss_xml)),
    )
    mentions = await source.fetch(SINCE)

    assert len(mentions) == 1
    m = mentions[0]
    assert m.source_type.value == "regulatory_rss"
    assert m.title == "Fed statement"
    assert m.text == "Rates held"
    assert m.url == "https://r.example/1"
    assert m.published_at is None
    assert m.published_at_is_estimated is True
    assert source.failed_requests == 0

    # A 200 response with garbage XML gives 0 entries and is NOT counted as a failure.
    broken_xml = RegulatoryRssSource(
        UA,
        feed_urls=["https://r.example/bad", "https://r.example/500"],
        transport=httpx.MockTransport(
            lambda req: httpx.Response(200, text="<<<not xml>>>")
            if req.url.path == "/bad"
            else httpx.Response(500)
        ),
    )
    assert await broken_xml.fetch(datetime.now(UTC) - timedelta(days=1)) == []
    assert broken_xml.failed_requests == 1


# theme-catalog-adopt slice 2: a list entry of `query_terms` is one OR query (rows AC-22 to AC-24, AC-29, AC-31, AC-32)


def _recording(seen: list[dict], payload: dict):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(dict(request.url.params))
        return httpx.Response(200, json=payload)

    return httpx.MockTransport(handler)


async def test_gdelt_sends_a_group_as_one_query_with_quoting_ac22_ac31():
    seen: list[dict] = []
    group = ["electrolyser", "green hydrogen plant", "catalyst-coated membrane", "power-to-x", "AI"]
    source = GdeltSource(query_terms=["t1", group, ["green hydrogen plant", "AI"]], transport=_recording(seen, {"articles": []}))
    await source.fetch(SINCE)
    assert [p["query"] for p in seen] == [
        "t1", '(electrolyser OR "green hydrogen plant" OR "catalyst-coated membrane" OR "power-to-x")', '"green hydrogen plant"',
    ]


@pytest.mark.parametrize("entries", [[["AI", "EV"]], [[]]])  # GDELT drops terms under 3 characters
async def test_gdelt_sends_nothing_for_an_empty_group_ac23(entries):
    seen: list[dict] = []
    source = GdeltSource(query_terms=entries, transport=_recording(seen, {"articles": []}))
    assert await source.fetch(SINCE) == [] and source.failed_requests == 0
    assert seen == []


async def test_edgar_sends_nothing_for_an_empty_group_ac32():
    seen: list[dict] = []
    source = EdgarFullTextSearchSource(UA, query_terms=[[]], transport=_recording(seen, {"hits": {"hits": []}}))
    assert await source.fetch(SINCE) == [] and source.failed_requests == 0
    assert seen == []


async def test_edgar_sends_a_group_as_one_or_query_ac24():
    seen: list[dict] = []
    source = EdgarFullTextSearchSource(
        UA, query_terms=["t1", ["electrolyser", "green hydrogen plant"]], transport=_recording(seen, {"hits": {"hits": []}})
    )
    await source.fetch(SINCE)
    assert [p["q"] for p in seen] == ['"t1"', '"electrolyser" OR "green hydrogen plant"']


async def test_a_group_hit_without_highlight_names_no_term_ac29():
    hit = {"_source": {"display_names": ["Acme Inc"], "root_forms": ["8-K"], "adsh": "0001-26-000001", "ciks": ["0000123"]}}
    source = EdgarFullTextSearchSource(
        UA, query_terms=[["electrolyser", "green hydrogen plant"]], transport=_recording([], {"hits": {"hits": [hit]}})
    )
    (mention,) = await source.fetch(SINCE)
    assert mention.text == "Matched a tracked-theme search in a 8-K filing by Acme Inc."
