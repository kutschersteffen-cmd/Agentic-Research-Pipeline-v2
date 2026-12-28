"""Green Bonds in the database and over the API: import, versions, dated lists, saved calculations. Invented data."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from arp.db.green_bond_models import ImpactCalculation, ImpactFigure
from arp.db.postgres_models import SecurityModel
from arp.db.session import transaction
from arp.domains.argus.green_bonds import service
from arp.domains.argus.green_bonds.package import Package
from arp.domains.argus.projects.store import Conflict, Invalid
from tests.test_argus_projects_api import _company, client, run_store, settings  # noqa: F401 - fixtures

API = "/api/argus/green-bonds"
ALPHA, BETA = "XS9990000010", "XS9990000028"
DAY, NEXT_DAY = "2026-06-30", "2026-12-31"


def _package(value: float = 1000, nominal: float = 10e6) -> Package:
    return Package.model_validate({
        "bonds": [{"isin": ALPHA, "name": "Alpha 2030", "issuer": "Alpha", "currency": "EUR", "coupon_pct": 4, "issue_size": 100e6}],
        "pools": [{"pool_id": "alpha-1", "issuer": "Alpha", "name": "Alpha report", "level": "bond", "bonds": [{"isin": ALPHA}]}],
        "figures": [{"ref": "alpha-1-1", "pool_id": "alpha-1", "field": "ghg_avoided", "value": value, "unit": "tCO2e", "yearly": True, "whole_project": False,
                     "allocated_amount": 100e6, "reference_amount": 100e6, "reference_currency": "EUR", "document": "alpha.pdf", "page": 7, "quote": "1,000 t"}],
        "lists": [{"portfolio_id": "P", "portfolio": "Fund P", "as_of_date": DAY, "volume_eur": 20e6, "positions": [{"isin": ALPHA, "nominal": nominal, "market_value_eur": 10e6}]}]})


def _avoided(client, day: str = DAY) -> float:
    return client.get(f"{API}/impact", params={"portfolio_id": "P", "as_of_date": day}).json()["totals"]["ghg_avoided"]["amount"]


def _upload(client, rows: str, day: str = NEXT_DAY):
    head = "ISIN;Name;Issuer;Currency;Nominal;Market value EUR\n"
    return client.post(f"{API}/lists", data={"portfolio": "Fund P", "portfolio_id": "P", "as_of_date": day, "volume_eur": "30000000"},
                       files={"file": ("list.csv", (head + rows).encode(), "text/csv")})


def test_a_package_brings_bonds_issuers_and_a_result_and_the_second_time_nothing(client):
    first = service.import_package(_package(), "ana")
    assert first.model_dump() == {"issuers": 1, "bonds": 1, "pools": 1, "figures": 1, "documents": 0, "lists": 1}
    assert set(service.import_package(_package(), "ana").model_dump().values()) == {0}
    assert _avoided(client) == 100
    (portfolio,) = client.get(f"{API}/portfolios").json()["portfolios"]
    assert (portfolio["name"], [d["as_of_date"] for d in portfolio["dates"]]) == ("Fund P", [DAY])


def test_a_known_issuer_and_a_known_bond_are_used_again(client):
    company = _company("ALPHA")
    with transaction() as s:
        s.add(SecurityModel(security_id="own-id", isin=ALPHA, name="Alpha bond", asset_class="corporate_bond", currency="EUR"))
    written = service.import_package(_package(), "ana")
    assert (written.issuers, written.bonds) == (0, 0)
    assert client.get(f"{API}/bonds/own-id").json()["pools"][0]["figures"][0]["page"] == 7
    assert company


def test_a_corrected_figure_is_a_new_version_and_the_old_one_cannot_be_changed(client):
    service.import_package(_package(), "ana")
    service.import_package(_package(value=2000), "ben")
    with transaction() as s:
        assert [(f.version, f.value, f.added_by) for f in s.scalars(select(ImpactFigure).order_by(ImpactFigure.version))] == [(1, 1000, "ana"), (2, 2000, "ben")]
    assert _avoided(client) == 200
    with pytest.raises(DBAPIError, match="only takes new rows"), transaction() as s:
        s.execute(text("UPDATE impact_figures SET value = 1"))


def test_a_stored_list_is_never_changed(client):
    service.import_package(_package(), "ana")
    with pytest.raises(Conflict, match="never changed"):
        service.import_package(_package(nominal=11e6), "ana")


def test_a_list_with_an_unknown_bond_is_refused_whole(client):
    package = _package()
    package.lists[0].positions[0].isin = BETA
    with pytest.raises(Invalid, match=BETA):
        service.import_package(package, "ana")
    assert client.get(f"{API}/portfolios").json() == {"portfolios": []}


def test_a_saved_calculation_stays_the_same_after_a_correction(client):
    service.import_package(_package(), "ana")
    saved = client.post(f"{API}/calculations", json={"portfolio_id": "P", "as_of_date": DAY})
    assert saved.status_code == 201
    service.import_package(_package(value=2000), "ana")
    again = client.get(f"{API}/calculations/{saved.json()['calculation_id']}").json()
    assert (again["same_again"], again["avoided"], _avoided(client)) == (True, 100, 200)
    assert len(client.get(f"{API}/calculations", params={"portfolio_id": "P"}).json()["calculations"]) == 1


def test_a_calculation_saved_before_the_lines_beside_the_total_had_kinds_still_opens(client):
    service.import_package(_package(), "ana")
    saved = client.post(f"{API}/calculations", json={"portfolio_id": "P", "as_of_date": DAY}).json()["calculation_id"]
    with transaction() as session:
        row = session.get(ImpactCalculation, uuid.UUID(saved))
        row.result = {**row.result, "derived": [{"security_id": "x", "ref": "f", "years": 4}]}
    again = client.get(f"{API}/calculations/{saved}")
    assert again.status_code == 200 and again.json()["same_again"]
    assert client.get(f"{API}/calculations/{saved}/release").json()["missing"]


def test_the_doubts_of_a_saved_calculation_follow_todays_checks(client):
    service.import_package(_package(), "ana")
    saved = client.post(f"{API}/calculations", json={"portfolio_id": "P", "as_of_date": DAY}).json()["calculation_id"]
    with transaction() as session:
        row = session.get(ImpactCalculation, uuid.UUID(saved))
        row.result = {**row.result, "bonds": [{**b, "doubtful": 1} for b in row.result["bonds"]]}
    again = client.get(f"{API}/calculations/{saved}").json()
    assert again["same_again"] and again["result"]["bonds"][0]["doubtful"] == 0


def test_a_calculation_saved_before_the_stages_existed_still_opens(client):
    service.import_package(_package(), "ana")
    saved = client.post(f"{API}/calculations", json={"portfolio_id": "P", "as_of_date": DAY}).json()["calculation_id"]
    now = client.get(f"{API}/calculations/{saved}").json()
    assert now["same_again"] and [s["stage"] for s in now["result"]["stages"]] == ["open"]
    with transaction() as session:
        row = session.get(ImpactCalculation, uuid.UUID(saved))
        row.inputs = {**row.inputs, "rules": {k: v for k, v in row.inputs["rules"].items() if k != "stages"}}
        row.result = {**{k: v for k, v in row.result.items() if k != "stages"}, "rules": row.inputs["rules"]}
    before = client.get(f"{API}/calculations/{saved}").json()
    assert before["same_again"] and before["result"]["stages"] == []


def test_a_bond_shows_the_stage_of_each_co2_figure_and_not_the_statement_itself(client):
    package = _package()
    said = package.figures[0].model_copy(update={"ref": "said", "field": "impact_stage", "category": package.figures[0].ref, "value": None, "value_text": "modelled", "label": "Energy labels", "page": 9})
    package.figures = [*package.figures, said]
    service.import_package(package, "ana")
    bond = next(b for b in client.get(f"{API}/impact", params={"portfolio_id": "P", "as_of_date": DAY}).json()["bonds"] if b["pool_id"])
    figures = client.get(f"{API}/bonds/{bond['security_id']}").json()["pools"][0]["figures"]
    assert [(f["field"], f["stages"][0]["stage"], f["stages"][0]["page"]) for f in figures] == [("ghg_avoided", "modelled", 9)]


def test_a_calculation_saved_before_the_goals_existed_still_opens(client):
    """Without the rule in its inputs a saved calculation keeps its states and shows no goals."""
    package = _package()
    package.figures = [package.figures[0].model_copy(update={"ref": "use", "field": "use_of_proceeds", "category": "Circular Economy", "value": 100, "unit": "pct"})]
    service.import_package(package, "ana")
    saved = client.post(f"{API}/calculations", json={"portfolio_id": "P", "as_of_date": DAY}).json()["calculation_id"]
    now = client.get(f"{API}/calculations/{saved}").json()
    assert now["same_again"] and now["result"]["bonds"][0]["state"] == "other_goal" and now["result"]["goals"][0]["goal"] == "circular_economy"
    with transaction() as session:
        row = session.get(ImpactCalculation, uuid.UUID(saved))
        row.inputs = {**row.inputs, "rules": {k: v for k, v in row.inputs["rules"].items() if k != "goals"}}
        old = {k: v for k, v in row.result.items() if k not in ("goals", "goal_figures")}
        old["rules"] = row.inputs["rules"]
        old["bonds"] = [{**{k: v for k, v in b.items() if k not in ("goals", "main_goal")}, "state": "not_reported"} for b in old["bonds"]]
        old["by_state"] = [{**s, "state": "not_reported"} for s in old["by_state"]]
        row.result = old
    before = client.get(f"{API}/calculations/{saved}").json()
    assert before["same_again"] and before["result"]["bonds"][0]["state"] == "not_reported" and before["result"]["goals"] == []


def test_an_uploaded_list_adds_new_bonds_and_shows_the_changes(client):
    service.import_package(_package(), "ana")
    answer = _upload(client, f"{ALPHA};Alpha 2030;Alpha;EUR;20,000,000;20000000\n{BETA};Beta 2031;Beta;EUR;5000000;5000000\n")
    assert answer.status_code == 201, answer.text
    assert (answer.json()["new_bonds"], answer.json()["new_issuers"]) == (1, 1)
    found = client.get(f"{API}/changes", params={"portfolio_id": "P", "before": DAY, "after": NEXT_DAY}).json()
    assert {b["isin"]: (b["change"], b["avoided_after"], b["state"]) for b in found["bonds"]} == {ALPHA: ("changed", 200, "counted"), BETA: ("new", None, "not_read")}
    assert (found["to_read"], _avoided(client), _avoided(client, NEXT_DAY)) == (1, 100, 200)


def test_a_wrong_file_or_an_unknown_day_says_so(client):
    service.import_package(_package(), "ana")
    assert "wrong check digit" in _upload(client, "XS9990000011;A;A;EUR;1;1\n").json()["detail"]
    assert "nominal" in _upload(client, f"{ALPHA};A;A;EUR;1,5;1\n").json()["detail"], "1,5 could mean 1.5 or 15"
    assert "worth more than the whole portfolio" in _upload(client, f"{ALPHA};A;A;EUR;31000000;31000000\n").json()["detail"]
    assert client.get(f"{API}/impact", params={"portfolio_id": "P", "as_of_date": "2020-01-01"}).status_code == 404
    assert client.get(f"{API}/bonds/nope").status_code == 404
