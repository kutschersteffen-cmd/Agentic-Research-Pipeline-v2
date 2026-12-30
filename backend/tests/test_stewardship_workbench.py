"""Spec stewardship-priority-worklist, PR 2 (backend workbench): scopes, selection per scope, `held_in`,
`selected_elsewhere`, the always-shown fields, Equity held and Ownership share, notes and the vote ledger per company.
Fixture W is the synthetic sample universe; the fund tests load two small funds into the portfolio store."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.api.deps import get_portfolio_store, get_stream_store
from arp.api.main import app
from arp.config import get_settings
from arp.db.engine import get_engine
from arp.db.postgres_models import AppLogRowModel
from arp.schemas.common import CompanyRef
from arp.schemas.engagement import CorrespondenceEntry, EngagementIssue, EngagementRecord
from arp.schemas.portfolio import DataPointObservation, Holding, Portfolio, SecurityRef, SecurityResolution
from arp.stewardship import worklist
from arp.stewardship.config_store import StreamStore
from arp.stewardship.intake import intake_engagements
from arp.stewardship.notes import NoteLog
from arp.stewardship.sample import load_sample
from arp.stewardship.universe import HouseUniverseSetting
from arp.storage.portfolio_store_factory import build_portfolio_store
from tests.postgres_helpers import registry_id

pytestmark = pytest.mark.usefixtures("sample_house_universe", "pg")
Q = worklist.cycle_of(datetime.now(UTC).date())


@pytest.fixture
def root():
    return get_settings().stewardship_streams_dir


@pytest.fixture
def client(root, monkeypatch, tmp_path):
    monkeypatch.setenv("ARP_ENGAGEMENTS_DIR", str(tmp_path / "engagements"))
    monkeypatch.setenv("ARP_PORTFOLIOS_DIR", str(tmp_path / "portfolios"))
    get_settings.cache_clear()
    get_portfolio_store.cache_clear()  # cached by the groups routes
    app.dependency_overrides[get_stream_store] = lambda: StreamStore(root)
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.pop(get_stream_store, None)
    get_portfolio_store.cache_clear()


def _rows(client, scope: str = "house") -> dict[str, dict]:
    r = client.get("/api/stewardship/worklist", params={"scope": scope})
    assert r.status_code == 200, r.text
    return {row["issuer_id"]: row for row in r.json()["rows"]}


def _group(client, kind: str, members: list[str], name: str = "g") -> str:
    r = client.post("/api/portfolio/groups", json={"name": name, "kind": kind, "members": members})
    assert r.status_code == 200, r.text
    return r.json()["group_id"]


def test_always_shown_fields_under_fixture_w(client):
    # AC-107
    row = _rows(client)["SYN03"]
    assert (row["identifier"], row["engaged"], row["last_topics"]) == ("SYN03", {"yes": False, "last": None}, [])
    assert row["norms_violation"] is None and row["ownership_pct"] is None and row["esg_extra"] == {}
    assert (row["equity_held_eur_m"], row["held_in"], row["selected_elsewhere"]) == (0.0, [], [])
    assert row["notes"] == {"count": 0, "latest": None}


def test_engaged_from_intake_activity(client, pg):
    # AC-108, AC-109
    assert client.post("/api/engagement/records", json={"company_id": "SYN06", "name": "SYN06"}).status_code == 200
    batch = {  # the fewest columns intake takes: the activity has no summary, the engagement no start
        "engagements": [{"external_id": "e1", "company_id": "SYN06", "theme": "board_governance"}],
        "activities": [{"external_id": "a1", "engagement_external_id": "e1", "occurred_at": "2026-09-12T10:00:00Z"}],
    }
    assert intake_engagements(batch, pg, "api").rejected == []
    row = _rows(client)["SYN06"]
    assert row["engaged"] == {"yes": True, "last": "2026-09-12"} and row["last_topics"] == ["board_governance"]


def test_engaged_and_topics_rules():
    def issue(theme, opened, *dates, fir=None):
        return EngagementIssue(theme=theme, opened_at=opened, fir_theme=fir,
                               correspondence=[CorrespondenceEntry(date=d, type="letter", summary="s") for d in dates])  # fmt: skip

    record = EngagementRecord(company_id="C", name="C", issues=[
        issue("a", "2026-01-01T00:00:00Z", "2026-03-01T23:30:00-02:00"),  # 2 Mar in UTC
        issue("b", "2026-06-01T00:00:00Z", fir="climate_mitigation"),
        issue("c", "2026-02-01T00:00:00Z"),
        issue("a", "2026-01-15T00:00:00Z"),
        issue("d", "2025-01-01T00:00:00Z"),
    ])  # fmt: skip
    engaged, topics = worklist.engaged(record)
    # last: the latest correspondence, not the newer opened_at of an issue without correspondence
    assert engaged == {"yes": True, "last": "2026-03-02"}
    assert topics == ["Climate Mitigation & Paris Alignment", "a", "c"]
    assert worklist.engaged(EngagementRecord(company_id="C", name="C", issues=[issue("x", "2026-04-05T08:00:00Z")]))[0]["last"] == "2026-04-05"
    assert worklist.engaged(EngagementRecord(company_id="C", name="C"))[0] == {"yes": False, "last": None}


def test_fund_scopes_need_the_portfolio_universe(client):
    # AC-67, AC-72
    r = client.get("/api/stewardship/worklist", params={"scope": "portfolio:anything"})
    assert (r.status_code, r.json()["detail"]) == (422, "Fund scopes need the portfolio universe")
    funds = _group(client, "portfolios", ["p1"])
    assert client.get("/api/stewardship/worklist", params={"scope": f"group:{funds}"}).json()["detail"] == "Fund scopes need the portfolio universe"
    sec = _group(client, "securities", ["s1"])
    r = client.get("/api/stewardship/worklist", params={"scope": f"group:{sec}"})
    assert (r.status_code, r.json()["detail"]) == (422, "Groups of securities are not a workbench scope")
    assert client.get("/api/stewardship/worklist", params={"scope": "group:nope"}).status_code == 404
    assert client.get("/api/stewardship/worklist", params={"scope": "nope"}).status_code == 422


def test_selection_per_scope(client, pg):
    # AC-71, AC-73, AC-74, AC-97, AC-75, AC-76
    g = _group(client, "companies", ["SYN01", "SYN02"])
    assert set(_rows(client, f"group:{g}")) == {"SYN01", "SYN02"}
    log, today = worklist.SelectionLog(pg), datetime.now(UTC).date()
    names = {i["issuer_id"]: i["name"] for i in load_sample()["issuers"]}
    scope, members = f"group:{g}", {"SYN01", "SYN02"}
    with pytest.raises(ValueError, match=f"not in scope group:{g}: SYN05"):
        log.change(Q, today, names, ["SYN05"], [], "Test", 0, scope, members)
    log.change(Q, today, names, ["SYN01"], [], "Test", 0, scope, members)
    syn01 = _rows(client)["SYN01"]
    assert syn01["selected_elsewhere"] == [{"scope": f"group:{g}", "label": "g", "status": "proposed"}]
    assert syn01["selection"] is None
    assert _rows(client, f"group:{g}")["SYN01"]["selection"]["status"] == "proposed"
    log.change(Q, today, names, ["SYN02"], [], "Test", 0)
    # stewardship-decisions-round-2 supersedes AC-75's body: `dropped` lists rows whose company left the scope
    assert log.confirm(Q, today, "Test", 0) == (1, [])
    assert [(r["issuer_id"], r["status"]) for r in log.rows(Q, scope)] == [("SYN01", "proposed")]
    assert _rows(client, f"group:{g}")["SYN02"]["selected_elsewhere"] == [{"scope": "house", "label": "All house holdings", "status": "confirmed"}]


def test_notes(client, pg):
    # AC-77 to AC-83, AC-98, AC-101
    before = {k: r["score"] for k, r in _rows(client).items()}
    log = NoteLog(pg)
    note = log.add("SYN04", "  Board change expected  ", "Test", "house")
    assert (note["text"], note["by"], note["scope"]) == ("Board change expected", "Test", "house")
    for text in ("   ", "x" * 2001):
        with pytest.raises(ValueError, match="A note needs 1 to 2,000 characters"):
            log.add("SYN04", text, "Test", "house")
    log.add("SYN04", "x" * 2000, "Test", "house")
    log.add("SYN04", "second", "Test", "house")
    assert [n["text"] for n in log.notes("SYN04")] == ["second", "x" * 2000, "Board change expected"]
    row = _rows(client)["SYN04"]
    assert row["notes"]["count"] == 3 and row["notes"]["latest"]["text"] == "second"
    assert {k: r["score"] for k, r in _rows(client).items()} == before
    log.add("SYN05", "y" * 300, "Test", "house")
    assert _rows(client)["SYN05"]["notes"]["latest"]["text"] == "y" * 120


@pytest.fixture
def funds(client, pg):
    """Two funds on the portfolio universe: P1 holds A (equity 30 m + bond 20 m) and B (equity 50 m); P2 holds B
    (equity 100 m). EVIC of A is 10,000 m (simulated). A's securities are resolved; B's security only names its
    company and has no resolution, as `arp showcase load` writes them."""
    settings = get_settings()
    store = build_portfolio_store(settings)
    for cid in ("A", "B"):
        store.save_company(CompanyRef(company_id=cid, name=f"Company {cid}", sector="Energy"))
    for sid, cid, cls in (("A-EQ", "A", "equity"), ("A-BD", "A", "corporate_bond"), ("B-EQ", "B", "equity")):
        store.save_security(SecurityRef(security_id=sid, name=sid, asset_class=cls, currency="EUR", company_id=cid))
        if cid == "A":
            store.save_resolution(SecurityResolution(security_id=sid, company_id=cid, confidence=1.0))
    for pid, held in (("P1", (("A-EQ", 30e6), ("A-BD", 20e6), ("B-EQ", 50e6))), ("P2", (("B-EQ", 100e6),))):
        store.save_portfolio(Portfolio(portfolio_id=pid, name=f"Fund {pid}"))
        store.save_snapshot(pid, "2026-11-02", [Holding(holder_id=pid, security_id=s, as_of_date="2026-11-02", market_value_eur=v) for s, v in held])
    for fid, value in (("climate_evic_eur_m", 10000.0), ("norms_violation", True), ("coal_revenue_pct", 0.1)):  # read as of the snapshot
        store.append_observation(DataPointObservation(company_id="A", field_id=fid, field_name=fid, value=value, source="simulated", observed_at="2026-11-01"))
    HouseUniverseSetting(settings.postgres_dsn).set("portfolio", "tests")
    return store


def test_funds_are_ordered_by_portfolio_id_whatever_order_the_store_returns(funds, monkeypatch):
    rows = sorted(funds.load_holdings_as_of("2026-11-02"), key=lambda h: h.holder_id, reverse=True)
    monkeypatch.setattr(funds, "load_holdings_as_of", lambda *args, **kwargs: rows)
    assert list(worklist.fund_holdings(funds)) == ["P1", "P2"]


def test_fund_scopes(client, funds, pg):
    # AC-66, AC-68, AC-69, AC-70, AC-111, AC-112 (on two small funds)
    a_id, b_id = registry_id(pg, "A"), registry_id(pg, "B")
    p1 = _rows(client, "portfolio:P1")
    assert sum(r["holdings_weight_pct"] for r in p1.values()) == pytest.approx(100, abs=0.1)
    assert all("P1" in [h["portfolio_id"] for h in r["held_in"]] for r in p1.values())
    a = p1[a_id]
    assert (a["aum_held_eur_m"], a["equity_held_eur_m"], a["holdings_weight_pct"]) == (50.0, 30.0, 50.0)
    assert a["ownership_pct"] == {"value": 0.5, "simulated": True}
    assert a["norms_violation"] == {"value": True, "simulated": True}
    assert a["esg_extra"] == {"coal_revenue_pct": {"value": 0.1, "simulated": True}}
    house = _rows(client)
    assert (house[b_id]["aum_held_eur_m"], house[b_id]["equity_held_eur_m"]) == (150.0, 150.0)
    assert house[b_id]["held_in"] == [
        {"portfolio_id": "P1", "name": "Fund P1", "weight_pct": 50.0, "market_value_eur_m": 50.0, "selection_status": None},
        {"portfolio_id": "P2", "name": "Fund P2", "weight_pct": 100.0, "market_value_eur_m": 100.0, "selection_status": None},
    ]
    for cid in ("open_triggers", "overdue_commitments", "escalated", "transition_grade"):
        assert [p for p in p1[b_id]["parts"] if p["id"] == cid][0]["normalised"] == [p for p in house[b_id]["parts"] if p["id"] == cid][0]["normalised"]
    # a fund selection shows in held_in and selected_elsewhere of every other scope
    log, today, names = worklist.SelectionLog(pg), datetime.now(UTC).date(), {a_id: "A", b_id: "B"}
    with pytest.raises(ValueError, match=f"not in scope portfolio:P2: {a_id}"):
        log.change(Q, today, names, [a_id], [], "Test", 0, "portfolio:P2", {b_id})
    log.change(Q, today, names, [b_id], [], "Test", 0, "portfolio:P2", {b_id})
    b = _rows(client)[b_id]
    assert [h["selection_status"] for h in b["held_in"]] == [None, "proposed"]
    assert b["selected_elsewhere"] == [{"scope": "portfolio:P2", "label": "Fund P2", "status": "proposed"}]
    g = _group(client, "portfolios", ["P2"], name="Only P2")
    assert set(_rows(client, f"group:{g}")) == {b_id}
    assert client.get("/api/stewardship/worklist", params={"scope": "portfolio:P9"}).status_code == 404


def test_ownership_and_equity_in_build(tmp_path):
    # AC-111, AC-112 (unit): C held for EUR 50 m (equity 30 m, a bond 20 m), EVIC 10,000 m
    sample = {"source": "portfolio", "note": None, "issuers": [{"issuer_id": "C", "name": "C", "region": "EU", "sector": "x", "fields": {}, "holding": {}}]}
    funds = {"P": {"name": "P", "companies": {"C": [50e6, 30e6]}}}
    evic = {"C": {"climate_evic_eur_m": DataPointObservation(company_id="C", field_id="climate_evic_eur_m", field_name="e", value=10000.0, source="extracted")}}
    scope = {"key": "portfolio:P", "label": "P", "kind": "portfolio", "members": None, "portfolios": ["P"]}
    row = worklist.build(tmp_path, sample, [], observations=evic, today=date(2026, 11, 15), scope=scope, funds=funds, dsn=get_settings().postgres_dsn)["rows"][0]
    assert (row["equity_held_eur_m"], row["aum_held_eur_m"]) == (30.0, 50.0)
    assert row["ownership_pct"] == {"value": 0.5, "simulated": False}
    # the share divides the unrounded value: EUR 1.04 m of 10,000 m is 0.0104 %, not 1.0 m's 0.0100 %
    small = {"P": {"name": "P", "companies": {"C": [1.04e6, 0.0]}}}
    row = worklist.build(tmp_path, sample, [], observations=evic, today=date(2026, 11, 15), scope=scope, funds=small, dsn=get_settings().postgres_dsn)["rows"][0]
    assert (row["aum_held_eur_m"], row["ownership_pct"]["value"]) == (1.0, 0.0104)


def test_selection_of_an_odd_group_id_stays_in_the_cycle(pg):
    log = worklist.SelectionLog(pg)
    today = date(2026, 11, 15)
    log.change("2026-Q4", today, {"C": "C"}, ["C"], [], "u", 0, scope="group:../../x")
    with Session(get_engine(pg)) as s:
        assert s.scalars(select(AppLogRowModel.scope).where(AppLogRowModel.log == "stewardship_selection")).all() == ["2026-Q4/group__..%2F..%2Fx"]
    assert list(log.all_rows("2026-Q4")) == ["group:../../x"]
