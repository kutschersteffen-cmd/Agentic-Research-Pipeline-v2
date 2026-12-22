"""Spec workbench-review-fixes, speed PR: the start-up fill, parallel reads and compressed responses."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from arp.api.deps import get_portfolio_store, get_run_store, get_stream_store
from arp.api.main import app
from arp.config import get_settings
from arp.db.runs import RunStore
from arp.schemas.common import CompanyRef, RunManifest
from arp.schemas.portfolio import DataPointObservation, Holding, Portfolio, SecurityRef
from arp.stewardship import universe
from arp.stewardship.config_store import StreamStore
from arp.stewardship.universe import HouseUniverseSetting
from arp.storage.portfolio_store_factory import build_portfolio_store
from tests.postgres_helpers import replace_results  # noqa: E402

SNAPSHOT = "2026-11-02"
COMPANIES = [f"C{n}" for n in range(6)]
FIELDS = ("transition_grade", "esg_score", "ghg_intensity", "climate_evic_eur_m")


def _obs(cid: str, fid: str, value, observed_at: str = "2026-11-01", source: str = "simulated") -> DataPointObservation:
    return DataPointObservation(company_id=cid, field_id=fid, field_name=fid, value=value, source=source, observed_at=observed_at)


def _fill_store(store) -> None:
    """One fund holding six companies, four observation fields each, read as of the snapshot."""
    store.save_portfolio(Portfolio(portfolio_id="P1", name="Fund P1"))
    for n, cid in enumerate(COMPANIES):
        store.save_company(CompanyRef(company_id=cid, name=f"Company {cid}", sector="Energy"))
        store.save_security(SecurityRef(security_id=f"{cid}-EQ", name=cid, asset_class="equity", currency="EUR", company_id=cid))
        for fid in FIELDS:
            store.append_observation(_obs(cid, fid, "BCDEFA"[n] if fid == "transition_grade" else float(n + 1)))
    store.save_snapshot("P1", SNAPSHOT, [
        Holding(holder_id="P1", security_id=f"{cid}-EQ", as_of_date=SNAPSHOT, market_value_eur=(n + 1) * 1e6) for n, cid in enumerate(COMPANIES)
    ])  # fmt: skip


def _forget_cache() -> None:
    """What a new server process starts with: no kept house build."""
    universe.clear_kept_build()


# --- through the API, on the portfolio universe ---


@pytest.fixture
def house(sample_house_universe, pg, monkeypatch, tmp_path):
    monkeypatch.setenv("ARP_ENGAGEMENTS_DIR", str(tmp_path / "engagements"))
    monkeypatch.setenv("ARP_PORTFOLIOS_DIR", str(tmp_path / "portfolios"))
    get_settings.cache_clear()
    get_portfolio_store.cache_clear()
    settings = get_settings()
    _fill_store(build_portfolio_store(settings))
    HouseUniverseSetting(settings.postgres_dsn).set("portfolio", "tests")
    app.dependency_overrides[get_stream_store] = lambda: StreamStore(settings.stewardship_streams_dir)
    yield settings
    app.dependency_overrides.pop(get_stream_store, None)
    get_portfolio_store.cache_clear()
    _forget_cache()


def _worklist(**headers) -> tuple[dict, float]:
    """The worklist of a freshly started server, and how long start-up and the request took."""
    start = time.perf_counter()
    with TestClient(app) as client:
        r = client.get("/api/stewardship/worklist", headers=headers)
        elapsed = time.perf_counter() - start
    assert r.status_code == 200, r.text
    return r.json(), elapsed


def test_the_worklist_is_sent_compressed(house):
    # AC-7 (holdout checks it on the showcase house)
    with TestClient(app) as client:
        plain = client.get("/api/stewardship/worklist", headers={"Accept-Encoding": "identity"})
        zipped = client.get("/api/stewardship/worklist", headers={"Accept-Encoding": "gzip"})
    assert "content-encoding" not in plain.headers and zipped.headers["content-encoding"] == "gzip"
    assert zipped.content == plain.content  # httpx unzips


class _HangingFill:
    """A fill flag that is never set, on a fake clock: `wait(timeout)` returns False at once and moves the clock on by
    `timeout`, so what the code waits for is recorded exactly and no real second passes."""

    def __init__(self) -> None:
        self.now, self.waits = 1000.0, []

    def wait(self, timeout=None) -> bool:
        assert timeout is not None, "waiting for a fill that never ends, without a limit"
        self.waits.append(timeout)
        self.now += timeout
        return False

    def is_set(self) -> bool:
        return False


@pytest.fixture
def hang_the_fill(monkeypatch):
    """Call it to make every fill from then on hang; returns the fake clock and flag."""

    def hang() -> _HangingFill:
        fill = _HangingFill()
        monkeypatch.setattr(universe, "_filled", fill)
        monkeypatch.setattr(universe, "_fill_started", fill.now)
        monkeypatch.setattr(universe, "time", SimpleNamespace(monotonic=lambda: fill.now, perf_counter=time.perf_counter))

        def start_fill(store) -> None:  # the fill starts and never finishes
            universe._fill_started = fill.now

        monkeypatch.setattr(universe, "start_fill", start_fill)
        return fill

    return hang


def test_a_request_waits_at_most_the_fill_limit(house, hang_the_fill):
    # AC-28: the start-up fill never finishes; a request waits FILL_WAIT_S at most, then reads the files itself
    expected, _ = _worklist()  # the normal read: the fill finishes
    _forget_cache()
    fill = hang_the_fill()
    with TestClient(app) as client:  # start-up waits the limit once, on the fake clock
        assert fill.waits == [universe.FILL_WAIT_S]
        fill.waits.clear()
        universe.start_fill(build_portfolio_store(house))  # a fill starts now; the request comes right after it
        r = client.get("/api/stewardship/worklist")
    assert r.status_code == 200, r.text
    assert r.json() == expected
    assert sum(fill.waits) == universe.FILL_WAIT_S and fill.waits[0] == universe.FILL_WAIT_S
    assert not universe._filled.is_set()


def test_start_up_waits_at_most_the_fill_limit(house, hang_the_fill):
    # AC-28: a hanging fill at start-up: the server still starts after FILL_WAIT_S and serves the same worklist
    expected, _ = _worklist()
    _forget_cache()
    fill = hang_the_fill()
    body, _ = _worklist()
    assert body == expected
    assert fill.waits and sum(fill.waits) == universe.FILL_WAIT_S and fill.waits[0] == universe.FILL_WAIT_S
    assert not universe._filled.is_set()


def test_csv_export_content_is_the_same_compressed(tmp_path, pg):
    # AC-27
    store = RunStore(pg, tmp_path)
    store.save_manifest(RunManifest(run_id="r1", run_type="extraction"))
    field = {"field_name": "x", "confidence": 0.9, "grounded": True, "value": 1.5, "unit": "USD", "value_state": "found"}
    replace_results(store, "r1", [{"company_id": f"c{n}", "ticker": "T", "name": "N", "needs_review": False, "fields": [field]} for n in range(200)])
    app.dependency_overrides[get_run_store] = lambda: store
    try:
        client = TestClient(app)
        plain = client.get("/api/runs/r1/export.csv", headers={"Accept-Encoding": "identity"})
        zipped = client.get("/api/runs/r1/export.csv", headers={"Accept-Encoding": "gzip"})
    finally:
        app.dependency_overrides.pop(get_run_store, None)
    assert plain.status_code == 200 and len(plain.content) > 1000
    assert zipped.headers["content-encoding"] == "gzip" and zipped.content == plain.content


