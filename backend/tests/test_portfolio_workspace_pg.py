"""The Portfolios workspace API (spec portfolios-workspace, slice 2) on the spec's Fixture P, signed in as real users."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import text

from arp.api.deps import settings_dep
from arp.api.main import app
from arp.config import Settings
from arp.db.session import transaction

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from seed_portfolios_fixture_p import FIXTURE_P_SQL, A, holding_sql, observation_sql  # noqa: E402

URL = "/api/portfolio"
NEW = "00000000-0000-0000-0000-0000000000f0"  # a company a test adds
STORED = Path(__file__).resolve().parents[2] / "frontend" / "tests" / "fixtures" / "portfolioFixtureP.json"
VIEWER, ANALYST, MONITOR = "tv" * 12, "ta" * 12, "tm" * 12
WIDGET = {"id": "w1", "title": "Weights", "group": "country", "measure": "weight", "show": "chart", "chart": "bar", "split_by": None, "width": 3}


@pytest.fixture
def client(pg, tmp_path):
    users = tmp_path / "users.json"
    users.write_text(json.dumps({"users": [
        {"token": VIEWER, "user_id": "viewer1", "name": "V", "role": "viewer"},
        {"token": ANALYST, "user_id": "analyst1", "name": "A", "role": "analyst"},
        {"token": MONITOR, "user_id": "monitor1", "name": "M", "role": "analyst", "roles": ["holdings_reader"]},
    ]}))  # fmt: skip
    run(pg, *FIXTURE_P_SQL)
    app.dependency_overrides.clear()  # an autouse fixture signs everyone in
    app.dependency_overrides[settings_dep] = lambda: Settings(
        auth_mode="local", users_file=users, postgres_dsn=pg, sandbox_shared_secret="s", runs_dir=tmp_path / "runs")
    yield TestClient(app)
    app.dependency_overrides.clear()


def run(dsn: str, *statements: str) -> None:
    with transaction(dsn) as session:
        for sql in statements:
            session.execute(text(sql))


def call(client, method: str, path: str, *, token: str = MONITOR, **kwargs):
    return client.request(method, f"{URL}{path}", headers={"Authorization": f"Bearer {token}"}, **kwargs)


def positions(client, portfolio_id: str) -> dict:
    response = call(client, "GET", f"/positions?portfolio_id={portfolio_id}")
    assert response.status_code == 200, response.text
    return response.json()


def held(client, portfolio_id: str) -> dict[str, dict]:
    return {p["name"]: p for p in positions(client, portfolio_id)["positions"]}


def test_positions_of_a_portfolio_with_the_facts_of_each_company(client):  # AC-3, AC-4
    body = positions(client, "P1")
    assert {k: v for k, v in body.items() if k != "positions"} == {
        "portfolio_id": "P1", "name": "Fund One", "legal_entity": "AM Deutschland GmbH", "style": "passive",
        "as_of": "2026-09-30", "simulated": False}  # fmt: skip
    alpha, beta, cash = body["positions"]
    assert [(p["name"], p["market_value_eur"]) for p in (alpha, beta, cash)] == [
        ("Alpha Power", 100_000_000), ("Beta Steel", 50_000_000), ("Cash, funds and derivatives", 10_000_000)]  # fmt: skip
    assert alpha == {
        "key": A, "company_id": A, "universe_keys": [A], "name": "Alpha Power", "sector": "Utilities", "country": "Germany",
        "region": "Europe ex UK", "market_value_eur": 100_000_000, "esg": 3, "esg_e": None, "esg_s": None, "esg_g": None, "controversy": 4,
        "norms_violation": False, "controversial_weapons": None, "transition_grade": "D", "coal": 0.1, "oil_gas": None,
        "tobacco": None, "weapons": None, "green": None, "intensity": 400, "financed_12": 100, "financed_3": 300,
        "simulated": False}  # fmt: skip
    assert (cash["key"], cash["company_id"], cash["sector"], cash["country"], cash["region"]) == (
        "cash", None, "Cash and other", "Not linked", "Not linked")  # fmt: skip


def test_a_company_without_scopes_has_no_financed_emissions(client):  # AC-5
    body = positions(client, "P2")
    assert (body["legal_entity"], body["style"]) == (None, None)
    gamma = body["positions"][0]
    assert (gamma["name"], gamma["financed_12"], gamma["region"]) == ("Gamma Soft", None, "North America")


def test_all_portfolios_add_up_per_company(client):  # AC-6
    assert [p["market_value_eur"] for p in positions(client, "all")["positions"]] == [120_000_000, 50_000_000, 30_000_000, 10_000_000]


def test_unknown_and_empty_portfolios(client):  # AC-7
    for path in ("/positions", "/emissions-history"):
        assert call(client, "GET", f"{path}?portfolio_id=NOPE").status_code == 404
    empty = positions(client, "P0")
    assert (empty["as_of"], empty["positions"]) == (None, [])
    assert call(client, "GET", "/emissions-history?portfolio_id=P0").json() == [{"portfolio_id": "P0", "name": "Empty Fund", "points": []}]


@pytest.mark.parametrize("path", ["/positions?portfolio_id=P1", "/summary", "/emissions-history?portfolio_id=P1"])
def test_figures_need_the_holdings_grant(client, path):  # AC-8
    response = call(client, "GET", path, token=ANALYST)
    assert (response.status_code, response.json()["detail"]) == (403, "Requires role 'holdings_reader'")


def test_summary_figures_per_portfolio(client):  # AC-9, AC-10, AC-11
    p1, p2, p0 = call(client, "GET", "/summary").json()
    figures = ("portfolio_id", "market_value_eur", "holdings", "esg", "waci", "financed_emissions_tco2e", "coverage", "financed_per_eur_m")
    assert [p1[f] for f in figures] == ["P1", 160_000_000, 2, 4, pytest.approx(333.33, abs=0.01), 12_500, 0.9375, pytest.approx(83.33, abs=0.01)]
    assert [p2[f] for f in figures] == ["P2", 50_000_000, 2, 6, 166, 2_000, 0.4, 100]
    assert [p0[f] for f in figures] == ["P0", 0, 0, None, None, None, None, None]
    assert p1["by_region"] == {"Europe ex UK": 150_000_000, "Not linked": 10_000_000}
    assert p1["by_sector"] == {"Utilities": 100_000_000, "Materials": 50_000_000, "Cash and other": 10_000_000}


def test_the_stored_file_the_browser_figures_are_tested_on_is_what_the_api_returns(client):  # AC-12, with frontend/tests/portfolioFigures.test.ts
    stored = json.loads(STORED.read_text())
    assert stored["positions"] == {pid: positions(client, pid)["positions"] for pid in ("P1", "P2")}
    assert stored["summary"] == call(client, "GET", "/summary").json()


def test_a_value_observed_after_the_snapshot_does_not_count(client, pg):  # AC-13
    run(pg, observation_sql(A, observed_at="2026-10-15", esg_score=9))
    assert held(client, "P1")["Alpha Power"]["esg"] == 3


def test_all_reads_facts_as_of_the_oldest_of_the_latest_snapshots(client, pg):  # AC-100
    run(pg, holding_sql("P2", "2026-10-31", {"A-BD": 20}), observation_sql(A, observed_at="2026-10-15", esg_score=9))
    assert positions(client, "all")["as_of"] == "2026-09-30"
    assert held(client, "all")["Alpha Power"]["esg"] == 3
    assert held(client, "P2")["Alpha Power"]["esg"] == 9


def test_simulated_is_said_only_where_a_simulated_value_is_used(client, pg):  # AC-14
    run(pg, f"INSERT INTO companies (id, name) VALUES ('{NEW}', 'Sim Corp')",
        f"INSERT INTO securities (security_id, name, asset_class, currency, company_id, company_uuid) VALUES ('S-EQ', 'S-EQ', 'equity', 'EUR', '{NEW}', '{NEW}')",
        holding_sql("P2", "2026-09-30", {"S-EQ": 1}), observation_sql(NEW, source="simulated", esg_score=5),
        observation_sql(A, source="simulated", esg_score=5))  # fmt: skip  # loses to Alpha's extracted value
    assert (positions(client, "P2")["simulated"], positions(client, "P1")["simulated"]) == (True, False)
    assert [name for name, p in held(client, "all").items() if p["simulated"]] == ["Sim Corp"]
    assert {r["portfolio_id"]: r["simulated"] for r in call(client, "GET", "/summary").json()} == {"P1": False, "P2": True, "P0": False}


def test_emissions_history_takes_the_last_snapshot_of_each_month(client, pg):  # AC-15
    run(pg, holding_sql("P1", "2026-08-15", {"A-EQ": 999}))
    [series] = call(client, "GET", "/emissions-history?portfolio_id=P1").json()
    assert series["points"] == [{"as_of": "2026-08-31", "financed_emissions_tco2e": 6_000}, {"as_of": "2026-09-30", "financed_emissions_tco2e": 12_500}]
    assert [s["portfolio_id"] for s in call(client, "GET", "/emissions-history?portfolio_id=all").json()] == ["P0", "P1", "P2"]


def test_emissions_history_keeps_the_newest_twelve_months(client, pg):
    run(pg, *(holding_sql("P2", f"2025-{month:02}-28", {"A-BD": 1}) for month in range(1, 13)))
    [series] = call(client, "GET", "/emissions-history?portfolio_id=P2").json()
    assert len(series["points"]) == 12
    assert (series["points"][0]["as_of"], series["points"][-1]["as_of"]) == ("2025-02-28", "2026-09-30")


def tags(client) -> dict[str, list[str]]:
    return {p["portfolio_id"]: p["tags"] for p in call(client, "GET", "/portfolios").json()}


def test_patch_sets_legal_entity_and_style_of_one_portfolio(client):  # AC-16
    response = call(client, "PATCH", "/portfolios/P2", json={"legal_entity": "AM Lux S.A.", "style": "active"})
    assert response.status_code == 200 and response.json()["name"] == "Fund Two"
    assert tags(client) == {"P0": [], "P1": ["entity:AM Deutschland GmbH", "style:passive"], "P2": ["entity:AM Lux S.A.", "style:active"]}


def test_patch_leaves_other_tags_and_fields_alone(client, pg):  # AC-17
    run(pg, "UPDATE portfolios SET tags = '{mandate:equity}' WHERE portfolio_id = 'P2'")
    call(client, "PATCH", "/portfolios/P2", json={"style": "active"})
    assert tags(client)["P2"] == ["mandate:equity", "style:active"]
    call(client, "PATCH", "/portfolios/P2", json={"style": None})
    assert tags(client)["P2"] == ["mandate:equity"]
    assert call(client, "PATCH", "/portfolios/P1", json={"name": " New ", "legal_entity": " "}).json() == {
        "portfolio_id": "P1", "name": "New", "tags": ["style:passive"]}  # fmt: skip


def test_patch_refuses_bad_values_unknown_ids_and_viewers(client):  # AC-18
    for body in ({"name": " "}, {"name": None}, {"style": "both"}):
        assert call(client, "PATCH", "/portfolios/P2", json=body).status_code == 422, body
    assert call(client, "PATCH", "/portfolios/NOPE", json={"style": "active"}).status_code == 404
    assert call(client, "PATCH", "/portfolios/P2", json={"style": "active"}, token=VIEWER).status_code == 403


DOCUMENTS = {
    "dashboards": {"name": "Mine", "widgets": [WIDGET]},
    "rule-sets": {"name": "Mine", "redistribute": "sector", "rules": [
        {"criterion": "sector", "value": "Energy"}, {"criterion": "coal_above", "value": 5.0}, {"criterion": "norms_violation", "value": True}]},
    "holdings-views": {"name": "Mine", "columns": ["name", "esg"]},
}  # fmt: skip


@pytest.mark.parametrize("kind", DOCUMENTS)
def test_documents_are_saved_listed_by_name_and_deleted(client, kind):  # AC-19, AC-21
    saved = call(client, "PUT", f"/workspace/{kind}/d1", json=DOCUMENTS[kind])
    assert (saved.status_code, saved.json()) == (200, {"id": "d1", **DOCUMENTS[kind]})
    call(client, "PUT", f"/workspace/{kind}/d2", json={**DOCUMENTS[kind], "name": "a first"})
    assert [d["id"] for d in call(client, "GET", f"/workspace/{kind}", token=VIEWER).json()] == ["d2", "d1"]
    assert [call(client, "DELETE", f"/workspace/{kind}/d1").status_code for _ in range(2)] == [204, 404]


@pytest.mark.parametrize("path, body", [
    ("dashboards/d", {"name": "D", "widgets": [{**WIDGET, "measure": "bogus"}]}),
    ("dashboards/d", {"name": "D", "widgets": [{**WIDGET, "extra": 1}]}),
    ("dashboards/d", {"name": "D", "widgets": [WIDGET] * 31}),
    ("bogus/d", DOCUMENTS["dashboards"]),
    ("dashboards/d", DOCUMENTS["rule-sets"]),
    ("dashboards/a.b", DOCUMENTS["dashboards"]),
    ("rule-sets/d", {"name": "R", "rules": [{"criterion": "coal_above", "value": "5"}]}),
    ("rule-sets/d", {"name": "R", "rules": [{"criterion": "coal_above"}]}),
    ("rule-sets/d", {"name": "R", "rules": [{"criterion": "sector", "value": 5}]}),
    ("rule-sets/d", {"name": "R", "rules": [{"criterion": "norms_violation", "value": False}]}),
])  # fmt: skip
def test_a_bad_document_is_refused_and_nothing_is_stored(client, path, body):  # AC-20
    assert call(client, "PUT", f"/workspace/{path}", json=body).status_code == 422
    assert [call(client, "GET", f"/workspace/{kind}").json() for kind in DOCUMENTS] == [[], [], []]


def test_viewers_cannot_write_documents(client):  # AC-101
    assert call(client, "PUT", "/workspace/rule-sets/x", json=DOCUMENTS["rule-sets"], token=VIEWER).status_code == 403
    assert call(client, "DELETE", "/workspace/rule-sets/x", token=VIEWER).status_code == 403


def export(client, fmt: str, rows: int, columns: int = 2, token: str = MONITOR):
    widget = {"title": "Holdings", "columns": [f"C{i}" for i in range(columns)], "rows": [["x"] * columns] * rows}
    return call(client, "POST", f"/export/{fmt}", json={"title": "Fund One", "widgets": [widget]}, token=token)


def test_xlsx_takes_5000_rows_and_24_columns(client):  # AC-22, AC-102
    response = export(client, "xlsx", 5000)
    assert response.status_code == 200, response.text
    assert load_workbook(io.BytesIO(response.content), read_only=True)["Holdings"].max_row == 5001
    assert [export(client, "xlsx", 5001).status_code, export(client, "xlsx", 1, 24).status_code, export(client, "xlsx", 1, 25).status_code] == [422, 200, 422]


def test_the_other_formats_keep_1000_rows_and_12_columns(client):  # AC-102
    assert "at most 1,000 rows" in export(client, "pptx", 1001).json()["detail"]
    assert [export(client, "pptx", 1, 13).status_code, export(client, "pptx", 1, 12).status_code] == [422, 200]
    assert [export(client, "pdf", 1001).status_code, export(client, "docx", 1).status_code] == [422, 422]


def test_export_needs_the_holdings_grant(client):  # AC-103
    assert export(client, "xlsx", 1, token=ANALYST).status_code == 403


def test_upload_refuses_the_ids_that_are_addresses(client):  # AC-23
    for holder_id in ("all", "alerts", "load"):
        response = client.post("/api/holdings/upload", headers={"Authorization": f"Bearer {MONITOR}"}, files={"file": ("x.csv", b"a")},
                               data={"holder_id": holder_id, "kind": "portfolio", "as_of": "2026-09-30"})  # fmt: skip
        assert response.status_code == 422 and holder_id in response.json()["detail"]["message"]


def test_a_security_whose_company_comes_from_its_resolution(client, pg):  # AC-98
    run(pg, f"INSERT INTO companies (id, name, sector, country) VALUES ('{NEW}', 'Delta', 'Energy', 'BR')",
        "INSERT INTO securities (security_id, name, asset_class, currency) VALUES ('D-EQ', 'D-EQ', 'equity', 'EUR')",
        "INSERT INTO security_resolutions (security_id, company_id, company_uuid, confidence, method, needs_review, resolved_at)"
        f" VALUES ('D-EQ', '{NEW}', '{NEW}', 1, 'manual', false, '2026-01-01')",
        holding_sql("P2", "2026-09-30", {"D-EQ": 5}), observation_sql(NEW, esg_score=7))  # fmt: skip
    delta = held(client, "P2")["Delta"]
    assert [delta[f] for f in ("key", "company_id", "sector", "country", "region", "esg")] == [
        NEW, NEW, "Energy", "Brazil", "Emerging markets", 7]  # fmt: skip


def test_an_unknown_security_is_its_own_position_and_funds_count_as_cash(client, pg):  # AC-99
    run(pg, "INSERT INTO securities (security_id, name, asset_class, currency) VALUES ('X1', 'Unknown 1', 'other', 'EUR'),"
        " ('X2', 'Unknown 2', 'other', 'EUR'), ('F1', 'Some fund', 'fund', 'EUR'), ('_CURRENCYUSD', 'USD', 'other', 'USD')",
        holding_sql("P2", "2026-09-30", {"X1": 5, "X2": 4, "F1": 2, "_CURRENCYUSD": 1}))  # fmt: skip
    p2 = held(client, "P2")
    unknown = p2["Unknown 1"]
    assert [unknown[f] for f in ("key", "company_id", "sector", "country", "region")] == ["security:X1", None, "Unclassified", "Not linked", "Not linked"]
    assert p2["Unknown 2"]["key"] == "security:X2"
    assert p2["Cash, funds and derivatives"]["market_value_eur"] == 3_000_000


def test_a_company_with_two_universe_keys_combines_their_facts(client, pg):
    """Intensity and financed emissions are weighted by market value; any other fact is the largest key's that has it."""
    run(pg, "UPDATE securities SET company_id = 'alpha2' WHERE security_id = 'A-BD'",
        observation_sql("alpha2", climate_scope1_tco2e=0, climate_scope2_tco2e=700, climate_evic_eur_m=1, climate_carbon_intensity=100,
                        esg_score=9, oil_revenue_pct=0.7, gas_revenue_pct=0.6))  # fmt: skip
    alpha = held(client, "all")["Alpha Power"]  # 100m of alpha and 20m of alpha2
    assert (alpha["market_value_eur"], alpha["sector"], alpha["esg"], alpha["oil_gas"]) == (120_000_000, "Utilities", 3, 1)
    assert (alpha["intensity"], alpha["financed_12"], alpha["financed_3"]) == (pytest.approx(350), pytest.approx(200), 300)


def test_cash_with_only_a_universe_company_is_cash_and_the_sector_unknown_is_unclassified(client, pg):
    """A cash line and a future may name a company; an index file calls its sector "Unknown"."""
    run(pg, f"INSERT INTO companies (id, name, sector, country) VALUES ('{NEW}', 'Epsilon', 'Unknown', 'Japan')",
        "INSERT INTO securities (security_id, name, asset_class, currency, company_id) VALUES ('_CURRENCYUSD', 'USD', 'cash', 'USD', 'usd'),"
        " ('FUT', 'Future', 'derivative', 'USD', 'eps')",
        "INSERT INTO securities (security_id, name, asset_class, currency, company_id, company_uuid)"
        f" VALUES ('E-EQ', 'E-EQ', 'equity', 'JPY', '{NEW}', '{NEW}')",
        "UPDATE securities SET asset_class = 'derivative' WHERE security_id = 'A-BD'",
        holding_sql("P2", "2026-09-30", {"_CURRENCYUSD": 2, "FUT": 1, "E-EQ": 4}), observation_sql("usd", esg_score=5))  # fmt: skip
    p2 = held(client, "P2")
    assert list(p2) == ["Gamma Soft", "Alpha Power", "Epsilon", "Cash, funds and derivatives"]  # Alpha has a registry company
    cash = p2["Cash, funds and derivatives"]
    assert (cash["market_value_eur"], cash["region"], cash["esg"]) == (3_000_000, "Not linked", None)
    assert (p2["Epsilon"]["market_value_eur"], p2["Epsilon"]["sector"], p2["Epsilon"]["region"]) == (4_000_000, "Unclassified", "Asia-Pacific dev.")


def emissions_alerts(client, above: float, **rule) -> dict[str, dict]:
    """The alerts of a new rule on financed emissions, by portfolio."""
    rule = {"name": "Emissions", "rule_type": "portfolio_aggregate_threshold", "field_id": "financed_emissions_tco2e",
            "comparator": "gt", "threshold_value": above, **rule}  # fmt: skip
    rule_id = call(client, "POST", "/monitoring/rules", json=rule).json()["rule_id"]
    assert call(client, "POST", "/monitoring/evaluate-now").status_code == 200
    return {a["portfolio_id"]: a for a in call(client, "GET", "/monitoring/alerts").json() if a["rule_id"] == rule_id}


def test_a_rule_on_financed_emissions_opens_one_alert_per_portfolio_above_the_limit(client):  # the backend of AC-66
    alerts = emissions_alerts(client, 10_000)
    assert [(p, a["observed_value"], a["status"], a["snapshot_date"]) for p, a in alerts.items()] == [("P1", 12_500.0, "open", "2026-09-30")]
    assert "Simulated" not in alerts["P1"]["rationale"]
    assert call(client, "POST", "/monitoring/evaluate-now").json()["threshold_alerts_raised"] == 0  # it is still open
    assert emissions_alerts(client, 12_500) == {}
    assert list(emissions_alerts(client, 1, portfolio_ids=["P2"])) == ["P2"]


def test_the_limit_is_compared_with_the_unrounded_figure(client):
    assert emissions_alerts(client, 12_499.96)["P1"]["observed_value"] == 12_500.0


@pytest.mark.parametrize("change", [
    pytest.param([holding_sql("P2", "2026-10-31", {"C-EQ": 30, "A-EQ": 20}),
                  observation_sql(A, observed_at="2026-10-15", climate_scope1_tco2e=1)], id="another portfolio has a newer snapshot"),
    pytest.param([f"UPDATE securities SET company_id = NULL WHERE company_id = '{A}'",
                  "INSERT INTO security_resolutions (security_id, company_id, confidence, method, needs_review, resolved_at)"
                  f" SELECT security_id, '{A}', 1, 'manual', false, '2026-01-01' FROM securities WHERE security_id LIKE 'A-%'"], id="linked by a resolution"),
    pytest.param(["UPDATE securities SET asset_class = 'derivative', company_uuid = NULL WHERE security_id = 'A-BD'"], id="cash-like"),
])  # fmt: skip
def test_the_alert_shows_the_figure_of_the_summary(client, pg, change):
    run(pg, *change)
    summary = {r["portfolio_id"]: r["financed_emissions_tco2e"] for r in call(client, "GET", "/summary").json()}
    alerts = emissions_alerts(client, 0)
    assert {p: a["observed_value"] for p, a in alerts.items()} == {p: pytest.approx(v, abs=0.05) for p, v in summary.items() if v}
    assert "P1" in alerts


def test_an_alert_on_simulated_values_says_so(client, pg):
    run(pg, f"UPDATE portfolio_observations SET source = 'simulated' WHERE company_id = '{A}'")
    assert "Simulated" in emissions_alerts(client, 0)["P1"]["rationale"]
