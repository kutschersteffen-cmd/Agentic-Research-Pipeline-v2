"""design-studio-redesign slice 3, the Portfolio analytics API (rows AC-50..63): holdings of two portfolios through the
real app, Postgres, and the semantic layer's holdings adapter."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from arp.api import deps
from arp.api.auth import current_user
from arp.api.main import app
from arp.core.auth import Principal
from tests.test_semantic_query import DEV, _company, _datapoint, _portfolio, engine, portfolio_store  # noqa: F401

URL = "/api/design-studio"
ANALYST = Principal(user_id="analyst1", name="analyst1", role="analyst", roles=["holdings_reader"])
APPROVER = Principal(user_id="approver1", name="approver1", role="approver", roles=["holdings_reader"])
NO_GRANT = Principal(user_id="analyst2", name="analyst2", role="analyst")


@pytest.fixture
def world(pg, engine):  # noqa: F811
    """P1 'Fund One' holds Alpha (100) and Beta (50) at 2026-06-30; P2 holds Alpha (20) and Gamma (30), same date."""
    ids = {n: _company(pg, f"comp_{n}", n.title() + " Co") for n in ("a", "b", "g")}
    _portfolio(engine, "P1", [("SEC_A1", "comp_a", 100.0), ("SEC_B", "comp_b", 50.0)])
    _portfolio(engine, "P2", [("SEC_A2", "comp_a", 20.0), ("SEC_G", "comp_g", 30.0)])
    return ids


@pytest.fixture
def api(pg, engine, world):  # noqa: F811
    app.dependency_overrides[deps.get_portfolio_store] = lambda: engine
    app.dependency_overrides[current_user] = lambda: DEV
    yield TestClient(app)
    app.dependency_overrides.pop(deps.get_portfolio_store, None)


def _as(principal: Principal) -> None:
    app.dependency_overrides[current_user] = lambda: principal


def _analytics(api, **body):
    return api.post(f"{URL}/analytics", json={"metric_ids": ["market_value_eur"], "group_by": "company_id", **body})


def test_rows_are_labelled_and_sorted_by_the_first_measure(api, world):
    body = _analytics(api).json()
    assert [(r["label"], r["values"]["market_value_eur"]) for r in body["rows"]] == [
        ("A Co", 120.0), ("B Co", 50.0), ("G Co", 30.0)]
    assert body["rows"][0]["key"] == world["a"] and body["as_of"] is None
    metric = body["metrics"][0]
    assert (metric["metric_id"], metric["name"], metric["aggregation"]) == ("market_value_eur", "Market value", "sum")


def test_a_portfolio_scope_narrows_rows_and_a_second_measure_joins_by_key(api):
    body = _analytics(api, portfolio_ids=["P1"], metric_ids=["portfolio_weight_pct", "holding_count"]).json()
    assert [(r["label"], round(r["values"]["portfolio_weight_pct"], 2), r["values"]["holding_count"]) for r in body["rows"]] == [
        ("A Co", 66.67, 1.0), ("B Co", 33.33, 1.0)]


def test_portfolio_weight_is_of_the_whole_picked_scope_so_the_rows_add_up_to_100(api):
    rows = _analytics(api, metric_ids=["portfolio_weight_pct"]).json()["rows"]
    assert [(r["label"], r["values"]["portfolio_weight_pct"]) for r in rows] == [("A Co", 60.0), ("B Co", 25.0), ("G Co", 15.0)]
    own = _analytics(api, metric_ids=["portfolio_weight_pct"], group_by="portfolio_id").json()["rows"]
    assert [(r["label"], round(r["values"]["portfolio_weight_pct"], 2)) for r in own] == [("P1", 100.0), ("P2", 100.0)]


def test_group_by_portfolio_uses_the_portfolio_name_and_as_of_picks_a_snapshot(api):
    assert [r["label"] for r in _analytics(api, group_by="portfolio_id").json()["rows"]] == ["P1", "P2"]
    early = _analytics(api, group_by="portfolio_id", as_of="2026-01-31").json()
    assert early["rows"] == [] and early["as_of"] == "2026-01-31"


def test_unresolved_holdings_get_a_label(pg, engine, api):  # noqa: F811
    _portfolio(engine, "P3", [("SEC_X", None, 5.0)])
    row = _analytics(api, portfolio_ids=["P3"]).json()["rows"][0]
    assert (row["key"], row["label"]) == ("(unresolved)", "Unresolved")


@pytest.mark.parametrize("body", [{"metric_ids": []}, {"metric_ids": ["market_value_eur"] * 7}, {"group_by": "isin"}])
def test_bad_shapes_are_422(api, body):
    assert _analytics(api, **body).status_code == 422


def test_unknown_metric_is_422_and_no_grant_is_403(api):
    resp = _analytics(api, metric_ids=["nope"])
    assert (resp.status_code, resp.json()["detail"]) == (422, "unknown field or metric: nope")
    _as(NO_GRANT)
    resp = _analytics(api)
    assert (resp.status_code, resp.json()["detail"]) == (403, "Requires role 'holdings_reader'")


def test_series_has_a_value_per_portfolio_per_month_end(api):
    resp = api.post(f"{URL}/analytics/series", json={"metric_id": "market_value_eur", "months": 3, "end": "2026-09-15"})
    body = resp.json()
    assert [p["as_of"] for p in body["points"]] == ["2026-07-31", "2026-08-31", "2026-09-30"]
    assert body["labels"] == {"P1": "P1", "P2": "P2"} and body["unit"] == "EUR"
    assert all(p["values"] == {"P1": 150.0, "P2": 50.0} for p in body["points"])
    early = api.post(f"{URL}/analytics/series", json={"metric_id": "market_value_eur", "months": 2, "end": "2026-06-10"}).json()
    assert [p["values"] for p in early["points"]] == [{"P1": None, "P2": None}, {"P1": 150.0, "P2": 50.0}]


def test_series_months_across_a_year_boundary_and_limits(api):
    body = api.post(f"{URL}/analytics/series", json={"metric_id": "market_value_eur", "months": 3, "end": "2027-01-05"}).json()
    assert [p["as_of"] for p in body["points"]] == ["2026-11-30", "2026-12-31", "2027-01-31"]
    for months in (1, 25):
        assert api.post(f"{URL}/analytics/series", json={"metric_id": "market_value_eur", "months": months}).status_code == 422


def test_views_start_with_the_built_in_one_and_save_list_and_delete(api):
    views = api.get(f"{URL}/analytics-views").json()["views"]
    assert views[0] == {"view_id": "standard", "name": "Financed emissions", "show": "table", "author": None, "created_at": None,
                        "metric_ids": ["financed_emissions_pcaf", "waci", "portfolio_weight_pct"], "group_by": "company_id"}
    _as(ANALYST)
    made = api.post(f"{URL}/analytics-views", json={"name": "Zeta", "metric_ids": ["waci"], "group_by": "sector", "show": "bars"})
    assert made.status_code == 201 and made.json()["author"] == "analyst1" and made.json()["view_id"].startswith("aview_")
    names = [v["name"] for v in api.get(f"{URL}/analytics-views").json()["views"]]
    assert names == ["Financed emissions", "Zeta"]
    _as(APPROVER)
    other = api.delete(f"{URL}/analytics-views/{made.json()['view_id']}")
    assert (other.status_code, other.json()["detail"]) == (403, "Only the author can delete this view.")
    _as(ANALYST)
    assert api.delete(f"{URL}/analytics-views/{made.json()['view_id']}").status_code == 204
    assert [v["view_id"] for v in api.get(f"{URL}/analytics-views").json()["views"]] == ["standard"]


def test_view_rules(api):
    _as(ANALYST)
    one = {"metric_ids": ["waci"], "group_by": "sector"}
    clash = api.post(f"{URL}/analytics-views", json={**one, "name": "financed EMISSIONS", "show": "table"})
    assert (clash.status_code, clash.json()["detail"]) == (409, "A view with this name exists.")
    assert api.post(f"{URL}/analytics-views", json={**one, "name": "x", "show": "scatter"}).status_code == 422
    assert api.post(f"{URL}/analytics-views", json={**one, "metric_ids": ["a", "b"], "name": "x", "show": "series"}).status_code == 422
    assert api.post(f"{URL}/analytics-views", json={**one, "name": "  ", "show": "table"}).status_code == 422
    built_in = api.delete(f"{URL}/analytics-views/standard")
    assert (built_in.status_code, built_in.json()["detail"]) == (409, "The built-in view cannot be deleted.")
    assert api.delete(f"{URL}/analytics-views/aview_000000000000").status_code == 404


def test_a_fact_backed_measure_works_with_as_of_and_over_time(api, engine):  # noqa: F811
    _datapoint(engine, "comp_a", "climate_carbon_intensity", 100.0, "internal_api")
    body = _analytics(api, metric_ids=["waci"], as_of="2026-07-31")
    assert body.status_code == 200
    assert {r["label"]: r["values"]["waci"] for r in body.json()["rows"]}["A Co"] == 100.0
    series = api.post(f"{URL}/analytics/series", json={"metric_id": "waci", "months": 2, "end": "2026-07-15"})
    assert series.status_code == 200 and series.json()["points"][-1]["values"]["P1"] is not None


def test_financed_emissions_without_data_is_null_not_zero(api):
    rows = _analytics(api, metric_ids=["financed_emissions_pcaf"]).json()["rows"]
    assert rows and all(r["values"]["financed_emissions_pcaf"] is None for r in rows)


def test_a_security_linked_to_a_company_without_a_universe_alias_still_groups_by_that_company(pg, engine, api):  # noqa: F811
    from arp.db.companies import resolve
    from arp.db.models import IdScheme
    from arp.db.session import transaction
    from arp.schemas.portfolio import Holding, Portfolio, SecurityRef

    with transaction(pg) as s:
        cid = str(resolve(s, [(IdScheme.ISIN, "DE000000ISO1")], name="Iso Co", allow_create=True).company_id)
    engine.save_portfolio(Portfolio(portfolio_id="P9", name="P9"))
    engine.save_security(SecurityRef(security_id="SEC_ISO", isin="DE000000ISO1", name="Iso", asset_class="equity", currency="EUR"))
    engine.save_snapshot("P9", "2026-06-30", [Holding(holder_id="P9", security_id="SEC_ISO", as_of_date="2026-06-30", market_value_eur=7.0)])
    rows = _analytics(api, portfolio_ids=["P9"]).json()["rows"]
    assert [(r["key"], r["label"], r["values"]["market_value_eur"]) for r in rows] == [(cid, "Iso Co", 7.0)]


# --- slice 6: save as a universe, hand off to a programme (AC-110..118) ---

def _house(monkeypatch, *universe_ids):
    from arp.api.routers import design_studio_send as send

    monkeypatch.setattr(send.stewardiq, "load_sample", lambda: {"issuers": [{"issuer_id": i, "name": i.title()} for i in universe_ids]})


def test_universe_maps_registry_ids_and_reports_the_ones_without_a_universe_id(api, world, monkeypatch):
    monkeypatch.setattr("arp.api.routers.design_studio_send.save_universe", lambda s, refs, name: {"path": f"/u/{name}", "company_count": len(refs)})
    stray = "00000000-0000-0000-0000-000000000001"
    ok = api.post(f"{URL}/universe", json={"company_ids": [world["a"], stray, world["b"]], "name": "mine"})
    assert (ok.status_code, ok.json()) == (201, {"path": "/u/mine", "company_count": 2, "skipped": [stray]})
    none = api.post(f"{URL}/universe", json={"company_ids": [stray], "name": "mine"})
    assert (none.status_code, none.json()["detail"]) == (422, "None of these companies has a universe id.")


def test_universe_keeps_a_named_company_that_the_portfolio_data_does_not_know(api, world, monkeypatch):
    kept: list = []
    monkeypatch.setattr("arp.api.routers.design_studio_send.save_universe", lambda s, refs, name: kept.extend(refs) or {"path": f"/u/{name}", "company_count": len(refs)})
    saved = api.post(f"{URL}/universe", json={"company_ids": [world["a"], "nel", "nameless"], "name": "mine", "names": {"nel": " Nel ASA ", "other": "Not sent"}})
    assert (saved.status_code, saved.json()) == (201, {"path": "/u/mine", "company_count": 2, "skipped": ["nameless"]})
    assert [(c.company_id, c.name) for c in kept][1:] == [("nel", "Nel ASA")]
    only = api.post(f"{URL}/universe", json={"company_ids": ["nel"], "name": "mine", "names": {"nel": "Nel ASA"}})
    assert only.status_code == 201 and only.json()["skipped"] == []


def test_a_saved_universe_carries_the_identifiers_the_register_holds_and_guesses_none(pg, api, monkeypatch):  # noqa: F811
    from arp.db.companies import resolve
    from arp.db.models import IdScheme
    from arp.db.session import transaction

    kept: list = []
    monkeypatch.setattr("arp.api.routers.design_studio_send.save_universe", lambda s, refs, name: kept.extend(refs) or {"path": f"/u/{name}", "company_count": len(refs)})
    with transaction(pg) as s:
        held = str(resolve(s, [(IdScheme.ISIN, "DE000000ISO1"), (IdScheme.LEI, "5299000000000000ISO1"), (IdScheme.CIK, "0000123456")], name="Iso Co", allow_create=True).company_id)
    saved = api.post(f"{URL}/universe", json={"company_ids": [held, "nel"], "name": "mine", "names": {held: "Iso Co", "nel": "Nel ASA"}})
    assert saved.status_code == 201
    by_name = {c.name: c for c in kept}
    assert (by_name["Iso Co"].isin, by_name["Iso Co"].lei, by_name["Iso Co"].cik) == ("DE000000ISO1", "5299000000000000ISO1", "123456")
    assert (by_name["Nel ASA"].isin, by_name["Nel ASA"].lei, by_name["Nel ASA"].cik) == (None, None, None)


def test_a_company_that_the_registry_does_not_know_is_sent_by_its_universe_id(api, world, monkeypatch):
    _house(monkeypatch, "comp_a", "comp_b")
    monkeypatch.setattr("arp.api.routers.design_studio_send.save_universe", lambda s, refs, name: {"path": f"/u/{name}", "company_count": len(refs)})
    ids = [world["a"], "comp_b", "comp_nope"]
    saved = api.post(f"{URL}/universe", json={"company_ids": ids, "name": "mine"}).json()
    assert (saved["company_count"], saved["skipped"]) == (2, ["comp_nope"])
    sent = api.post(f"{URL}/handoff", json={"company_ids": ids, "programme_name": "By universe id"}).json()
    assert (sent["added"], sent["skipped"]) == (["comp_a", "comp_b"], ["comp_nope"])


def test_handoff_proposes_members_once_and_reports_the_rest(api, world, monkeypatch):
    _house(monkeypatch, "comp_a", "comp_b")
    stray = "00000000-0000-0000-0000-000000000001"
    ids = [world["a"], world["g"], stray]
    first = api.post(f"{URL}/handoff", json={"company_ids": ids, "programme_name": "Coal exit"})
    assert first.status_code == 201
    body = first.json()
    assert (body["programme_name"], body["added"], body["already"], body["skipped"]) == ("Coal exit", ["comp_a"], [], [world["g"], stray])
    again = api.post(f"{URL}/handoff", json={"company_ids": ids, "programme_name": "coal EXIT"}).json()
    assert (again["programme_id"], again["added"], again["already"]) == (body["programme_id"], [], ["comp_a"])
    members = api.get(f"/api/stewardship/programmes/{body['programme_id']}").json()["members"]
    assert [(m["issuer_id"], m["status"]) for m in members] == [("comp_a", "proposed")]


def test_handoff_refusals(api, world, monkeypatch):
    _house(monkeypatch, "comp_a")
    ids = [world["a"]]
    res = api.post(f"{URL}/handoff", json={"company_ids": ids})
    assert res.status_code == 422
    res = api.post(f"{URL}/handoff", json={"company_ids": ids, "programme_id": "nope"})
    assert (res.status_code, res.json()["detail"]) == (404, "unknown programme nope")
    res = api.post(f"{URL}/handoff", json={"company_ids": [world["g"]], "programme_name": "Never made"})
    assert (res.status_code, res.json()["detail"]) == (422, "None of these companies is in the house universe.")
    assert "Never made" not in [p["name"] for p in api.get("/api/stewardship/programmes").json()["programmes"]]
    assert api.post(f"{URL}/handoff", json={"company_ids": []}).status_code == 422
