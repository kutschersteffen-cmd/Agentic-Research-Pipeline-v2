"""The shared manners of the filing registers (spec national-filing-registers, decision 7), against a mock server."""

import asyncio
import gzip
import logging

import httpx
import pytest

from arp.config import Settings
from arp.discovery.registers.client import RegisterSession

URL = "https://register.example/list"


class _Body(httpx.AsyncByteStream):
    def __init__(self, content: bytes) -> None:
        self._content = content

    async def __aiter__(self):
        yield self._content


def reply(status: int, content: bytes = b"", headers: dict | None = None) -> httpx.Response:
    """A response that streams, as a real transport's does (httpx reads one made with `content=` at once)."""
    return httpx.Response(status, headers=headers, stream=_Body(content))


@pytest.fixture
def make(tmp_path, monkeypatch):
    """`make(answer, ...)`: a session whose server gives each answer once, then the last again. An answer is a status or
    `(status, content, headers)`. Returns the session, the addresses asked and the seconds slept."""

    async def noop(request):
        return None

    monkeypatch.setattr("arp.discovery.registers.client.ssrf_guard_request_hook", noop)

    def build(*answers):
        asked, slept, queue = [], [], list(answers)

        def handler(request):
            asked.append(str(request.url))
            spec = queue.pop(0) if len(queue) > 1 else queue[0]
            if isinstance(spec, Exception):
                raise spec
            return reply(*spec) if isinstance(spec, tuple) else reply(spec)

        async def sleep(seconds):
            slept.append(seconds)

        settings = Settings(documents_dir=tmp_path / "docs", cache_dir=tmp_path / "cache", discovery_state_dir=tmp_path / "state",
                            edinet_api_key="kx-test-0123456789")  # gitleaks:allow
        return RegisterSession(settings, transport=httpx.MockTransport(handler), sleep=sleep), asked, slept

    return build


async def test_a_pause_stands_before_every_request_but_the_first(make):
    session, asked, slept = make(200)
    for _ in range(3):
        assert (await session.get("fr", URL))[0] == 200
    assert slept == [1.0, 1.0] and len(asked) == 3
    await session.aclose()


async def test_the_pause_belongs_to_the_register_not_the_host(make):
    session, _, slept = make(200)
    await session.get("fr", URL)
    await session.get("fr", "https://files.example/x.zip")
    await session.get("br", URL)  # a register of its own: its first request
    assert slept == [1.0]
    await session.aclose()


async def test_a_failing_answer_is_tried_again_after_5_10_and_20_seconds(make):
    session, asked, slept = make(503, 429, 200)
    assert (await session.get("fr", URL))[0] == 200 and slept == [5, 10]
    session, asked, slept = make(503)
    assert (await session.get("fr", URL))[0] == 503 and slept == [5, 10, 20] and len(asked) == 4
    await session.aclose()


async def test_a_403_closes_the_host_for_the_run(make):
    session, asked, _ = make(403)
    assert (await session.get("fr", URL))[0] == 403
    assert (await session.get("fr", URL))[0] == 403 and len(asked) == 1
    assert (await session.get("fr", "https://other.example/x"))[0] == 403 and len(asked) == 2  # another host is asked
    assert session.last_status(URL) == 403
    await session.aclose()


async def test_a_connection_error_is_status_zero(make):
    session, _, _ = make(httpx.ConnectError("down"))
    assert await session.get("fr", URL) == (0, None)
    assert session.last_status(URL) == 0
    await session.aclose()


async def test_an_encoded_answer_is_read(make):
    session, _, _ = make((200, gzip.compress(b'{"a": 1}'), {"content-encoding": "gzip"}))
    status, response = await session.get("fr", URL)
    assert status == 200 and response.json() == {"a": 1}
    await session.aclose()


async def test_a_redirect_is_followed_and_its_end_is_the_status(make):
    session, asked, _ = make((302, b"", {"location": "https://files.example/final"}), 404)
    assert (await session.get("fr", URL))[0] == 404
    assert session.last_status(URL) == 404 and asked == [URL, "https://files.example/final"]
    await session.aclose()


async def test_an_answer_over_the_size_cap_is_a_failed_request(make):
    session, _, _ = make((200, b"x" * 100))
    session.settings.max_download_bytes = 10
    assert await session.get("fr", URL) == (0, None)
    await session.aclose()


async def test_lists_that_search_at_the_same_time_stop_after_two_gave_up(make):
    import asyncio

    session, asked, _ = make(503)

    async def yielding(seconds):  # the other companies get their turn while one waits
        await asyncio.sleep(0)

    session._sleep = yielding
    answers = await asyncio.gather(*(session.get_list("fr", f"{URL}?c={i}") for i in range(4)))
    assert [a[0] for a in answers] == [503] * 4 and len(asked) == 8
    await session.aclose()


async def test_a_list_that_answered_resets_the_count(make):
    session, asked, _ = make(503, 503, 503, 503, 200, 503)
    statuses = [(await session.get_list("fr", f"{URL}?c={i}"))[0] for i in range(4)]
    assert statuses == [503, 200, 503, 503] and len(asked) == 4 + 1 + 4 + 4
    await session.aclose()


async def test_the_key_goes_to_its_own_host_only_and_stays_out_of_what_is_kept_and_logged(make, caplog):
    session, asked, _ = make(200)
    caplog.set_level(logging.INFO, logger="httpx")
    _, keyed = await session.get("jp", "https://api.edinet-fsa.go.jp/api/v2/documents.json?date=2026-03-27&type=2")
    _, other = await session.get("jp", "https://disclosure2dl.edinet-fsa.go.jp/searchdocument/codelist/Edinetcode.zip")
    assert asked[0].endswith("type=2&Subscription-Key=kx-test-0123456789") and "Subscription-Key" not in asked[1]  # gitleaks:allow
    assert "kx-test" not in str(keyed.request.url) and "kx-test" not in str(other.request.url)
    assert "api.edinet-fsa.go.jp" in caplog.text and "kx-test" not in caplog.text
    await session.aclose()


async def test_an_error_inside_a_200_answer_is_tried_again_like_a_429(make):
    session, asked, slept = make((200, b'{"StatusCode": 429, "message": "Too many requests"}'), 200)
    status, response = await session.get("jp", "https://api.edinet-fsa.go.jp/api/v2/documents.json?date=2026-03-27&type=2")
    assert (status, slept, len(asked)) == (200, [5], 2) and response.content == b""
    await session.aclose()


EDINET = "https://api.edinet-fsa.go.jp/api/v2/documents.json?date=2026-03-27&type=2"


@pytest.mark.parametrize("location", [
    "https://elsewhere.example/api/v2/documents.json?date=2026-03-27&type=2&Subscription-Key=kx-test-0123456789",  # gitleaks:allow
    "https://api.edinet-fsa.go.jp/api/v2/other?Subscription-Key=kx-test-0123456789",  # gitleaks:allow
    "http://api.edinet-fsa.go.jp/api/v2/other",
])
async def test_a_request_with_a_key_is_never_redirected(make, location):
    session, asked, _ = make((302, b"", {"location": location}), 200)
    status, response = await session.get("jp", EDINET)
    assert (status, len(asked)) == (302, 1) and "location" not in response.headers and session.last_status(EDINET) == 302
    await session.aclose()


async def test_a_request_without_a_key_is_still_redirected(make):
    session, asked, _ = make((302, b"", {"location": "https://register.example/final"}), 200)
    status, _ = await session.get("fr", URL)
    assert (status, len(asked)) == (200, 2)
    await session.aclose()


async def test_the_key_goes_only_over_https(make):
    session, asked, _ = make(200)
    await session.get("jp", EDINET.replace("https", "http"))
    assert asked == [EDINET.replace("https", "http")]
    await session.aclose()


async def test_a_refused_key_stops_the_requests_of_companies_that_wait_for_their_turn(make):
    session, asked, _ = make((200, b'{"StatusCode": 401, "message": "Access denied"}'))
    results = await asyncio.gather(*(session.get_list("jp", f"{EDINET}&n={n}") for n in range(4)))
    assert [status for status, _ in results] == [401] * 4 and len(asked) == 1 and session.key_refused("jp")
    await session.aclose()


async def test_an_error_inside_a_200_answer_counts_for_the_stop_after_two_lists(make):
    session, asked, _ = make((200, b'{"StatusCode": 503}'))
    statuses = [(await session.get_list("jp", f"{EDINET}&n={n}"))[0] for n in range(3)]
    assert statuses == [503, 503, 503] and len(asked) == 8  # two lists, each asked four times; the third is not asked
    await session.aclose()


async def test_a_host_that_fails_does_not_stop_the_lists_of_another_host(make):
    session, asked, _ = make(503, 503, 503, 503, 503, 503, 503, 503, 200)
    for n in range(2):
        await session.get_list("jp", f"https://api.openfigi.com/v3/mapping?n={n}")
    status, _ = await session.get_list("jp", EDINET)
    assert status == 200 and len(asked) == 9
    await session.aclose()


async def test_a_kept_file_must_be_readable(make):
    session, asked, _ = make((200, b"<html>maintenance</html>"), (200, b"PK-good"))
    readable = lambda body: body.startswith(b"PK")  # noqa: E731
    assert await session.get_kept("br", URL, 7, readable) == (0, None)
    assert await session.get_kept("br", URL, 7, readable) == (200, b"PK-good")  # the page was not kept: asked again
    assert await session.get_kept("br", URL, 7, readable) == (200, b"PK-good") and len(asked) == 2  # the good one is kept
    await session.aclose()
