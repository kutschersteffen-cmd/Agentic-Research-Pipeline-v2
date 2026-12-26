"""Green Bonds: the web search for reports ARP does not have. Invented data; no question leaves the test."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest

from arp.core.web_search import SearchResult, WebSearchClient
from arp.db.postgres_models import Job
from arp.db.session import transaction
from arp.domains.argus.green_bonds import report_search, service
from arp.domains.argus.green_bonds.package import DocumentEntry, Package
from tests.test_argus_projects_api import client, run_store, settings  # noqa: F401 - fixtures
from tests.test_green_bonds_api import API, BETA, _package

FOUND = SearchResult(title="Green bond report 2026", url="https://alpha.example/green-bond-report-2026.pdf#page=2")


class _Engine(WebSearchClient):
    def __init__(self, answer) -> None:
        self.asked: list[str] = []
        self._answer = answer

    async def search(self, query: str, max_results: int = 5) -> list[SearchResult]:
        self.asked.append(query)
        if isinstance(self._answer, Exception):
            raise self._answer
        return self._answer


async def _no_pause(_seconds: float) -> None: ...


def _search(engine: _Engine) -> report_search.SearchOutcome:
    return asyncio.run(report_search.search_reports(engine, sleep=_no_pause))


@pytest.mark.parametrize(("title", "url", "fits"), [
    ("Green Bond Allocation Report", "https://a.example/x.pdf", True), ("", "https://a.example/green-bond-impact-report.pdf", True),
    ("Annual report", "https://a.example/ar.pdf", False), ("Green bond framework", "https://a.example/f.pdf", False), ("Green bond report", "javascript:alert(1)", False)])
def test_only_a_report_on_green_bonds_is_a_find(title, url, fits):
    assert report_search.fits(SearchResult(title=title, url=url)) is fits


def test_the_question_holds_the_name_of_the_issuer_and_nothing_a_portfolio_holds():
    assert report_search.question("Alpha Energy AG", 2026) == '"Alpha Energy" green bond allocation impact report 2026'
    assert report_search.question("SA", 2026).startswith('"SA"')


def test_a_find_is_stored_once_and_a_person_decides_about_it(client):
    service.import_package(_package(), "ana")
    engine = _Engine([FOUND, FOUND, SearchResult(title="News", url="https://alpha.example/news")])
    assert (_search(engine).found, _search(engine).found) == (1, 0)
    assert all('"Alpha"' in q and "Fund" not in q and "2030" not in q for q in engine.asked)
    [find] = client.get(f"{API}/report-finds").json()["finds"]
    assert (find["issuer"], find["url"], find["state"]) == ("Alpha", "https://alpha.example/green-bond-report-2026.pdf", "new")
    assert client.post(f"{API}/report-finds/{find['find_id']}", json={"decision": "dismissed"}).status_code == 204
    assert _search(engine).found == 0
    assert client.get(f"{API}/report-finds").json()["finds"][0]["state"] == "dismissed"
    assert client.post(f"{API}/report-finds/999999", json={"decision": "useful"}).status_code == 404


def test_an_issuer_whose_report_is_fresh_is_not_searched(client):
    service.import_package(_package(), "ana")
    now = datetime.now(UTC)

    def names(today: datetime) -> list[str]:
        with transaction() as session:
            return [i.name for i in report_search.issuers_to_search(session, today)]

    assert names(now) == ["Alpha"]  # nobody knows how old the report is
    service.import_package(Package(documents=[DocumentEntry(document="alpha.pdf", kind="report", dated=f"{now:%Y-%m}")]), "ana")
    assert names(now) == []
    assert names(now.replace(year=now.year + 1, day=1)) == ["Alpha"]


def test_the_search_stops_when_the_engine_refuses(client):
    package = _package().model_dump()
    package["pools"], package["figures"] = [], []
    isins = [package["bonds"][0]["isin"], BETA, "US02079K3059", "US0231351067"]
    package["bonds"] = [{"isin": isin, "name": f"Bond {i}", "issuer": f"Issuer {i}", "currency": "EUR"} for i, isin in enumerate(isins)]
    package["lists"][0]["positions"] = [{"isin": isin, "nominal": 1e6, "market_value_eur": 1e6} for isin in isins]
    service.import_package(Package.model_validate(package), "ana")
    engine = _Engine(RuntimeError("rate limit"))
    outcome = _search(engine)
    assert (len(engine.asked), outcome.stopped, outcome.searched) == (3, True, 0)


def test_the_weekly_search_is_off_until_a_person_turns_it_on(client):
    assert client.get(f"{API}/report-finds/schedule").json() == {"enabled": False, "interval_hours": 168}
    client.put(f"{API}/report-finds/schedule", json={"enabled": True, "interval_hours": 168})
    assert client.get(f"{API}/report-finds/schedule").json()["enabled"] is True


def test_a_person_sees_what_became_of_the_last_search(client):
    assert client.get(f"{API}/report-finds").json()["last_search"] is None
    with transaction() as session:
        session.add(Job(kind=report_search.JOB, status="failed"))
    assert client.get(f"{API}/report-finds").json()["last_search"]["state"] == "failed"
