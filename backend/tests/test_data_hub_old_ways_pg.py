"""The uploads, pulls and commands from before the Data Hub kept states (spec `data-hub`, decisions 14 to 16)."""

from __future__ import annotations

import asyncio

import httpx
import pytest
from typer.testing import CliRunner

from arp.cli import app as cli
from arp.config import get_settings
from arp.db.session import transaction
from arp.domains.data_hub.states import pulls
from arp.domains.data_hub.states.matching import match, set_aside
from arp.domains.data_hub.states.store import LOAD_IT_IN_THE_HUB
from arp.portfolio.monitoring import scheduler as monitoring
from arp.portfolio.monitoring.scheduler import PortfolioMonitoringScheduler
from arp.schemas.portfolio_monitoring import PortfolioMonitoringScheduleConfig
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore
from tests.data_hub_helpers import APPROVER, FUND, NEW, SAP, SIEMENS, data_hub, esg_file, holdings_file, isin

FILE = f"ISIN,Name,Weight (%),Market value,Currency\n{SIEMENS},Siemens,50,50,EUR\n{FUND},Fund,20,20,EUR\n{isin(5)},Private,30,30,EUR\n".encode()
OLD_WAYS = {
    "/api/holdings/upload": {"data": {"holder_id": "P1", "kind": "portfolio", "as_of": NEW}, "files": {"file": ("p1.csv", FILE)}},
    "/api/portfolio/esg/upload": {"data": {"month": "2026-11"}, "files": {"file": ("esg.csv", esg_file(c_siemens=5))}},
    "/api/security-master/upload": {"files": {"file": ("master.csv", f"issuer_id,isin\nc_siemens,{SIEMENS}\n".encode())}},
}


@pytest.fixture
def hub(pg):
    with data_hub(pg) as hub:
        yield hub


def release_something(hub) -> str:
    rows = [(SIEMENS, "Siemens", 60), (SAP, "SAP", 40)]
    hub.load(holdings_file(P1=rows, P2=rows))
    return hub.release()


def go_back(hub, state_id: str) -> None:
    hub.step(state_id, "go-back", reason="Wrong")
    hub.step(state_id, "go-back/approve", APPROVER)
    assert hub.state()["in_use"]["state_id"] == "start"


def test_the_old_ways_end_with_the_first_release(hub):
    hub.act_as(APPROVER)
    for path, request in OLD_WAYS.items():
        assert hub.client.post(path, **request).status_code == 200, path
    rows = [(SIEMENS, "Siemens", 60), (SAP, "SAP", 40)]
    hub.load(holdings_file(P1=rows, P2=rows), as_of="2026-12-01")
    hub.release()
    before = hub.in_use()
    hub.act_as(APPROVER)
    for path, request in {**OLD_WAYS, "/api/feeds/esg/pull": {}, "/api/portfolio/demo/seed": {}}.items():
        answer = hub.client.post(path, **request)
        assert (answer.status_code, answer.json()["detail"]) == (409, LOAD_IT_IN_THE_HUB), path
    assert hub.in_use() == before


def test_the_old_ways_stay_closed_after_going_back_from_the_first_release(hub):  # AC-119
    go_back(hub, release_something(hub))
    before = hub.in_use()
    hub.act_as(APPROVER)
    for path, request in {**OLD_WAYS, "/api/feeds/esg/pull": {}, "/api/portfolio/demo/seed": {}}.items():
        answer = hub.client.post(path, **request)
        assert (answer.status_code, answer.json()["detail"]) == (409, LOAD_IT_IN_THE_HUB), path
    assert hub.in_use() == before


def test_the_old_commands_end_too(hub, tmp_path, monkeypatch):
    monkeypatch.setenv("ARP_POSTGRES_DSN", hub.dsn)
    monkeypatch.setattr("arp.cli.holdings.cli_principal", lambda settings: APPROVER)
    get_settings.cache_clear()
    file = tmp_path / "p1.csv"
    file.write_bytes(FILE)
    holdings = ["holdings", "import", "--file", str(file), "--holder", "P1", "--as-of", NEW]
    result = CliRunner().invoke(cli, holdings)
    assert result.exit_code == 0, result.output
    release_something(hub)
    for command in (holdings, ["portfolio", "import-constituents", str(file)]):
        result = CliRunner().invoke(cli, command)
        assert result.exit_code == 1 and LOAD_IT_IN_THE_HUB in result.output


def test_an_old_upload_keeps_what_a_person_decided(hub):
    with transaction(hub.dsn) as s:
        match(s, isin(5), hub.sap, "Ann")
        set_aside(s, [FUND], "Ann")
    answer = hub.client.post("/api/holdings/upload", **OLD_WAYS["/api/holdings/upload"]).json()
    assert answer["unresolved"] == [SIEMENS]  # not in the Security Master, as before
    stored = {row[0]: row for row in hub.in_use()["securities"]}
    assert (stored[isin(5)][1], str(stored[isin(5)][2])) == ("c_sap", hub.sap)
    assert hub.point("unmatched") is None


@pytest.fixture
def esg_api(hub, monkeypatch):
    hub.settings = hub.settings.model_copy(update={"esg_api_base_url": "http://esg.test", "esg_api_token": "secret"})
    monkeypatch.setattr(pulls, "fetch_esg", lambda settings, month, provider: esg_file(c_siemens=5))
    return hub


def test_esg_values_are_pulled_into_the_new_state(esg_api, monkeypatch):
    hub = esg_api
    pulled = hub.client.post("/api/data-hub/feeds/esg/pull", params={"month": "2026-11"})
    assert pulled.status_code == 201, pulled.text
    [load] = pulled.json()["loads"]
    assert (load["feed"], load["source_id"], load["as_of"], load["status"]) == ("esg", "default", NEW, "new")
    assert hub.client.post("/api/data-hub/feeds/esg/pull", params={"month": "2026-11"}).status_code == 409
    assert hub.client.post("/api/data-hub/feeds/esg/pull", params={"month": "11"}).status_code == 422

    def unreachable(*_):
        raise httpx.ConnectError("secret")

    monkeypatch.setattr(pulls, "fetch_esg", unreachable)
    failed = hub.client.post("/api/data-hub/feeds/esg/pull", params={"month": "2026-10"})
    assert (failed.status_code, failed.json()["detail"]) == (502, "ESG pull failed: ConnectError")
    assert next(f for f in hub.state()["feeds"] if f["feed"] == "esg")["status_text"] == "Last pull failed"
    hub.settings = hub.settings.model_copy(update={"esg_api_token": None})
    assert hub.client.post("/api/data-hub/feeds/esg/pull").status_code == 503


@pytest.mark.parametrize("gone_back", [False, True])
def test_the_scheduled_pull_goes_into_the_new_state_once(esg_api, monkeypatch, gone_back):
    hub, at_once = esg_api, []
    monkeypatch.setattr(monitoring, "pull_esg", lambda *a: at_once.append(a))
    monkeypatch.setattr(monitoring, "run_month", lambda *a, **k: pytest.fail("the monthly run waits for the release") if at_once else _Blocked())
    scheduler = PortfolioMonitoringScheduler(hub.settings, PostgresPortfolioStore(hub.dsn), config_store=None, hub_pull=pulls.scheduled_esg_pull)
    released = release_something(hub)
    if gone_back:
        go_back(hub, released)
    before = hub.in_use()["values"]
    for _ in range(2):
        asyncio.run(scheduler._run(PortfolioMonitoringScheduleConfig(enabled=True, interval_hours=1, news_min_severity="high")))
    loads = hub.state()["new"]["loads"]
    assert [load["loaded_by"] for load in loads if load["feed"] == "esg"] == ["ARP"] and (gone_back or len(loads) == 1)
    assert hub.in_use()["values"] == before and not at_once
    assert not hub.get("/loads", feed="esg")["loads"][1:]


class _Blocked:
    status, blocked_reasons = "blocked", ["no ESG data"]
