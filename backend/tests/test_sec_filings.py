"""One client for every request to SEC, and the filings of a company over all pages of SEC's list (spec sec-company-data, slice 1)."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from arp.api.main import app
from arp.db.companies import resolve
from arp.db.session import transaction
from arp.ingestion.edgar import EdgarDocumentSource
from arp.platform import sec_client
from arp.platform.sec_client import REFUSED, UNREACHABLE, SecClient
from arp.schemas.common import CompanyRef, DocType
from arp.standins import StandInSec
from arp.xbrl_pipeline._common import _retryable

LIST = "https://data.sec.gov/submissions/CIK0000000123.json"
PROXY, ANNUAL = DocType.PROXY_DEF14A, DocType.ANNUAL_REPORT_10K


def _columns(*filings):
    """SEC's list format, from (form, filed, items) per filing, newest first."""
    names = [f"{form.replace(' ', '').replace('/', '')}-{filed}" for form, filed, *_ in filings]
    return {"form": [f[0] for f in filings], "filingDate": [f[1] for f in filings], "items": [f[2] if len(f) > 2 else "" for f in filings],
            "accessionNumber": names, "primaryDocument": [f"{n}.htm" for n in names], "reportDate": [""] * len(filings)}  # fmt: skip


def _page(n, filed_from, filed_to):
    return {"name": f"CIK0000000123-submissions-{n:03}.json", "filingFrom": filed_from, "filingTo": filed_to}


def _older(n):
    return f"https://data.sec.gov/submissions/CIK0000000123-submissions-{n:03}.json"


def _archive(form, filed):
    name = f"{form.replace(' ', '')}-{filed}"
    return f"https://www.sec.gov/Archives/edgar/data/123/{name.replace('-', '')}/{name}.htm"


class Sec:
    """A SEC that answers from sec.json, and what was asked of it."""

    def __init__(self, folder):
        self.folder = folder

    def answers(self, entries):
        (self.folder / "sec.json").write_text(json.dumps(entries))

    def filings(self, *recent, older=(), **pages):
        body = {"filings": {"recent": _columns(*recent), "files": list(older)}}
        self.answers({LIST: {"body": body}} | {_older(int(n[1:])): {"body": p} for n, p in pages.items()})

    def calls(self, kind="sec", key="url"):
        log = self.folder / "calls.jsonl"
        rows = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
        return [r[key] for r in rows if r["kind"] == kind]


@pytest.fixture
def sec(tmp_path):
    sec_client.use_stand_in(StandInSec(tmp_path))
    yield Sec(tmp_path)
    sec_client.use_stand_in(None)


@pytest.fixture
def get(pg, sec):
    with transaction(pg) as s:
        resolve(s, [("CIK", "0000000123")], name="Alpha Inc", allow_create=True)
        resolve(s, [("ISIN", "US0000000002")], name="Beta Inc", allow_create=True)
    client = TestClient(app)
    return lambda query="", ref="CIK:0000000123": client.get(f"/api/companies/{ref}/sec/filings{query}")


def _source(tmp_path):
    return EdgarDocumentSource("test agent", tmp_path / "cache")


OK = {"body": {"filings": {"recent": _columns(("10-K", "2026-02-01"))}}}


@pytest.mark.parametrize(("answers", "waits"), [
    ([{"status": 503}, {"status": 503}, OK], [1, 2]),
    ([{"status": 429, "headers": {"Retry-After": "7"}}, OK], [7]),
    ([{"status": 429, "headers": {"Retry-After": "600"}}, OK], [60]),
    ([{"status": 429, "headers": {"Retry-After": "Sun, 27 Dec 2026 10:00:00 GMT"}}, OK], [1]),
    ([{"status": 0}, OK], [1]),
])  # fmt: skip
def test_a_passing_failure_is_tried_again(get, sec, answers, waits):
    sec.answers({LIST: answers})
    assert [f["form"] for f in get().json()["filings"]] == ["10-K"]
    assert sec.calls() == [LIST] * len(answers) and sec.calls("sec_wait", "seconds") == waits


@pytest.mark.parametrize(("status", "code", "message", "requests"), [(503, 503, UNREACHABLE, 4), (0, 503, UNREACHABLE, 4), (403, 502, REFUSED, 1)])
def test_a_lasting_failure_says_what_to_do(get, sec, status, code, message, requests):
    sec.answers({LIST: {"status": status}})
    answer = get()
    assert (answer.status_code, answer.json()["detail"], len(sec.calls())) == (code, message, requests)


def test_no_more_than_one_request_starts_in_any_second(monkeypatch):
    starts, clock = [], [100.0]
    monkeypatch.setattr(sec_client, "_limiter", sec_client._Limiter())
    monkeypatch.setattr(sec_client.time, "monotonic", lambda: clock[0])

    async def sleep(seconds):
        starts.append(clock[0] + seconds)

    monkeypatch.setattr(sec_client, "sleep", sleep)
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)))

    async def go():
        await asyncio.gather(*(SecClient("a").get("https://data.sec.gov/x", client=http) for _ in range(2)),
                             *(SecClient("b").get("https://data.sec.gov/y", client=http) for _ in range(2)))

    asyncio.run(go())
    starts.sort()
    assert len(starts) == 4 and all(later - first > 1 for first, later in zip(starts, starts[1:], strict=False))


def test_an_older_filing_is_found_on_an_older_page(get, sec):
    sec.filings(("8-K", "2026-01-10"), older=[_page(1, "2025-01-02", "2026-01-09"), _page(2, "2020-01-01", "2024-12-31")],
                p1=_columns(("DEF 14A", "2025-04-07")))
    answer = get("?form=DEF 14A&filed_from=2025-01-01").json()
    assert [(f["filed_at"], f["url"]) for f in answer["filings"]] == [("2025-04-07", _archive("DEF 14A", "2025-04-07"))]
    assert answer["truncated"] is False and sec.calls() == [LIST, _older(1)]


def test_a_search_without_a_start_day_ends_after_ten_older_pages(get, sec):
    sec.filings(("8-K", "2026-01-10"), older=[_page(n, f"20{26 - n}-01-01", f"20{26 - n}-12-31") for n in range(1, 13)])
    answer = get("?form=DEF 14A").json()
    assert (answer["filings"], answer["truncated"], len(sec.calls())) == ([], True, 11)
    sec.filings(*[("4", "2026-01-10")] * 3, older=[_page(1, "2025-01-01", "2025-12-31")])
    answer = get("?form=4&limit=3").json()  # the limit is reached on the newest page
    assert (len(answer["filings"]), answer["truncated"], len(sec.calls())) == (3, False, 12)


def test_forms_items_and_days_select_the_filings(get, sec):
    sec.filings(("8-K", "2026-05-01", "5.07"), ("10-K/A", "2026-03-01"), ("8-K", "2026-02-02", "2.02,9.01"), ("10-K", "2026-02-01"))
    found = lambda query: [f["filed_at"] for f in get(query).json()["filings"]]  # noqa: E731
    assert found("?form=10-K") == ["2026-02-01"]
    assert found("?form=10-K&form=10-K/A") == ["2026-03-01", "2026-02-01"]
    assert found("?form=8-K&item=5.07") == ["2026-05-01"]
    assert found("?filed_to=2026-02-02&filed_from=2026-02-02") == ["2026-02-02"]
    assert get("?limit=1").json()["filings"] == [{"accession": "8-K-2026-05-01", "form": "8-K", "filed_at": "2026-05-01", "report_date": None,
                                                  "items": "5.07", "url": _archive("8-K", "2026-05-01")}]  # fmt: skip


def test_requests_that_cannot_be_answered(get, sec):
    beta = get(ref="ISIN:US0000000002")
    assert (beta.status_code, beta.json()["detail"]) == (422, "No SEC number (CIK) for Beta Inc")
    assert get(ref="CIK:0000000999").status_code == 404
    assert [get(f"?limit={n}").status_code for n in (0, 201)] == [422, 422]
    empty = get()  # SEC does not know the number
    assert (empty.status_code, empty.json()) == (200, {"cik": "123", "truncated": False, "stored_on": None, "filings": []})


COMPANY = CompanyRef(company_id="alpha", name="Alpha Inc", cik="123")


def _fetch(tmp_path, *doc_types, **kw):
    return asyncio.run(_source(tmp_path).fetch(COMPANY, list(doc_types), **kw))


def test_a_fetch_by_a_day_finds_the_filing_on_an_older_page(tmp_path, sec):
    sec.filings(("DEF 14A", "2026-04-07"), older=[_page(1, "2025-01-02", "2025-12-31"), _page(2, "2020-01-01", "2022-12-31")],
                p1=_columns(("DEF 14A", "2025-04-07")))
    entries = json.loads((tmp_path / "sec.json").read_text())
    sec.answers(entries | {_archive("DEF 14A", "2025-04-07"): {"body": "<html><body><p>Last year's proxy statement.</p></body></html>"}})
    docs = _fetch(tmp_path, PROXY, filed_by="2025-06-30")
    assert [d.fiscal_period for d in docs] == ["2025-04-07"] and "Last year's" in docs[0].full_text
    assert _fetch(tmp_path, PROXY, filed_by="2025-01-15") == [] and _older(2) not in sec.calls()  # too long before the day


def test_a_filing_that_fails_does_not_take_the_other_along(tmp_path, sec):
    sec.filings(("DEF 14A", "2026-04-07"), ("10-K", "2026-02-01"))
    entries = json.loads((tmp_path / "sec.json").read_text())
    proxy = {_archive("DEF 14A", "2026-04-07"): {"body": "<html><body><p>The proxy statement.</p></body></html>"}}
    annual = _archive("10-K", "2026-02-01")
    sec.answers(entries | proxy | {annual: {"status": 503}})
    assert [d.doc_type for d in _fetch(tmp_path, PROXY, ANNUAL)] == [PROXY]
    sec.answers(entries | {_archive("DEF 14A", "2026-04-07"): {"status": 403}, annual: {"status": 403}})
    with pytest.raises(sec_client.SecRefused):  # none loaded: the refusal is reported, not "no filings"
        _fetch(tmp_path, PROXY, ANNUAL)


def test_the_pipeline_does_not_repeat_the_attempts_of_the_client():
    assert not _retryable(sec_client.SecUnavailable()) and _retryable(httpx.ConnectError("x"))


def test_wire_answers_from_the_stand_ins(tmp_path, monkeypatch):
    from arp import standins
    from arp.runtime.container import wire

    monkeypatch.setattr(standins, "active_dir", lambda: tmp_path)
    try:
        wire()
        assert not sec_client.cache_allowed()
    finally:
        sec_client.use_stand_in(None)
