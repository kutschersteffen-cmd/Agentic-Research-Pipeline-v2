"""Files of the Data Hub (spec `data-hub`, decisions 10 to 12): checked, loaded into the new state, replaced, taken out again."""

from __future__ import annotations

import json
from datetime import date

import pytest

from arp.db.source_loads import LoadRecord, record_load
from arp.domains.data_hub.states.feeds import SIMULATED, _status
from arp.domains.data_hub.states.views import HubLoad
from arp.schemas.portfolio import DataPointObservation
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore
from tests.data_hub_helpers import APPROVER, NEW, OLD, SAP, SIEMENS, data_hub, esg_file, holdings_file, isin

BOTH = [(SIEMENS, "Siemens", 50), (SAP, "SAP", 50)]
MASTER_HEADER = "issuer_id,issuer_name,isin\n"


@pytest.fixture
def hub(pg):
    with data_hub(pg) as hub:
        yield hub


def _made_up(status: str, source_id: str = SIMULATED) -> HubLoad:
    return HubLoad(load_id="l", state_id=None, feed="esg", source_id=source_id, name="n", as_of=None, file_name=None, rows=0, status=status, loaded_by=None, loaded_at="2026-12-01T00:00:00")  # type: ignore[arg-type]


def test_a_feed_with_only_simulated_loads_says_how_many():  # spec nine-medium-ux-findings, AC-45 to AC-47
    today = date(2026, 12, 31)
    status = lambda *loads: _status("esg", None, None, list(loads), today)  # noqa: E731
    assert status(_made_up("in_use"), _made_up("earlier"), _made_up("earlier")) == ("empty", "3 simulated loads, no file loaded yet")
    assert status(_made_up("earlier")) == ("empty", "1 simulated load, no file loaded yet")
    assert status() == ("empty", "Not loaded yet")
    assert status(_made_up("earlier", "default")) == ("empty", "Not loaded yet")  # a real file is not a simulated load
    assert status(_made_up("waiting"), _made_up("earlier")) == ("waiting", "Waits for release")


def test_a_file_for_two_portfolios_counts_only_in_the_new_state(hub):
    before = hub.state()
    assert (before["in_use"]["name"], before["in_use"]["as_of"], before["new"]) == ("Data loaded before the first release", OLD, None)
    loads = hub.load(holdings_file(P1=BOTH, P2=BOTH))
    assert [(load["source_id"], load["rows"], load["status"], load["loaded_by"]) for load in loads] == [("P1", 2, "new", "Ann"), ("P2", 2, "new", "Ann")]
    after = hub.state()
    assert (after["new"]["as_of"], after["new"]["name"], after["new"]["counts"]["portfolios"]) == (NEW, "State of 30 Nov 2026", 2)
    assert after["in_use"] == before["in_use"]
    assert PostgresPortfolioStore(hub.dsn).all_snapshot_dates() == [OLD]


def test_a_wrong_row_refuses_the_file_and_says_what_was_probably_meant(hub):
    wrong = SAP[:-1] + str((int(SAP[-1]) + 1) % 10)
    response = hub.upload("/loads", holdings_file(P1=[(SIEMENS, "Siemens", 50), (wrong, "SAP", 50)]))
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["message"] == "The file was not loaded: 1 rows have errors."
    assert detail["errors"] == [{"row": 3, "column": "isin", "value": wrong, "message": "ISIN check digit fails", "fix": f"Probably {SAP}, SAP"}]
    assert hub.state()["new"] is None
    history = hub.get("/loads")["loads"]
    assert [(load["status"], load["loaded_by"]) for load in history if load["state_id"] is None and load["loaded_by"]] == [("rejected", "Ann")]
    assert next(f for f in hub.state()["feeds"] if f["feed"] == "holdings")["status"] == "failed"


def test_a_taken_slot_needs_replace(hub):
    first = hub.load(holdings_file(P1=BOTH))[0]
    refused = hub.upload("/loads", holdings_file(P1=BOTH, P2=BOTH))
    assert (refused.status_code, refused.json()["detail"]) == (409, "P1 already has holdings for 30 Nov 2026.")
    assert [load["load_id"] for load in hub.state()["new"]["loads"]] == [first["load_id"]]
    second = hub.load(holdings_file(P1=BOTH), replace="true")[0]
    assert [load["load_id"] for load in hub.state()["new"]["loads"]] == [second["load_id"]]
    assert hub.get(f"/loads/{first['load_id']}")["status"] == "replaced"


def test_an_unknown_needed_column_is_asked_for_once(hub):
    data = holdings_file(P1=BOTH).replace(b"Weight (%)", b"Anteil")
    asked = hub.upload("/loads/check", data).json()
    assert asked["needs_columns"] and {"header": "Anteil", "example": "50", "field": None, "known": False} in asked["columns"]
    columns = json.dumps({"Anteil": "weight"})
    answered = hub.upload("/loads/check", data, columns=columns).json()
    assert (answered["needs_columns"], answered["errors"]) == (False, [])
    hub.load(data, columns=columns, remember="true")
    again = hub.upload("/loads/check", data).json()
    assert not again["needs_columns"] and {"header": "Anteil", "example": "50", "field": "weight", "known": True} in again["columns"]


def test_the_column_names_the_load_page_asks_for_are_known(hub):
    """`Needed columns: ISIN, Weight, Market value in local currency, Currency` (frontend `hub/columns.ts`)."""
    data = holdings_file(P1=BOTH).replace(b"Weight (%)", b"Weight").replace(b"Market value", b"Market value in local currency")
    asked = hub.upload("/loads/check", data).json()
    assert (asked["needs_columns"], asked["errors"]) == (False, [])
    master = b"Company id,Company name,ISIN,NACE revision\nc_new,New,,2.1\n"
    known = {c["header"]: c["field"] for c in hub.upload("/loads/check", master, feed="security_master").json()["columns"]}
    assert known == {"Company id": "issuer_id", "Company name": "issuer_name", "ISIN": "isin", "NACE revision": "nace_rev"}


def test_cash_rows_of_one_currency_are_one_position_without_a_company(hub):
    load = hub.load(holdings_file(P1=[(SIEMENS, "Siemens", 97), ("", "cash", 1), ("", "cash", 2)]))[0]
    assert load["rows"] == 2
    rows = hub.client.get(f"/api/data-hub/loads/{load['load_id']}.csv").text
    assert "_CURRENCYEUR,_CURRENCYEUR,,Cash EUR,cash,3.0,,,3000.0,EUR" in rows
    assert hub.point("unmatched") is None


def test_the_check_compares_with_the_snapshot_in_use_and_stores_nothing(hub):
    check = hub.upload("/loads/check", holdings_file(P1=[(SIEMENS, "Siemens", 50), (isin(5), "Unknown", 50)])).json()
    part = check["parts"][0]
    assert (part["value_eur"], part["value_before"], part["sum_pct"], part["unmatched"], part["same_slot"]) == (100_000, 100_000, 100, 1, None)
    assert part["changes"] == [{"name": "Unknown", "before_pct": None, "now_pct": 50}, {"name": "SAP", "before_pct": 40, "now_pct": None},
                               {"name": "Siemens", "before_pct": 60, "now_pct": 50}]  # fmt: skip
    assert hub.state()["new"] is None


@pytest.mark.parametrize("feed", ["holdings", "index"])
def test_a_new_one_gets_its_id_from_its_name_and_keeps_the_name(hub, feed):
    data = f"ISIN,Weight (%),Market value (local),Currency\n{SIEMENS},70,70000,EUR\n{SAP},30,30000,EUR\n".encode()
    load = hub.load(data, feed, source_id="Zeta Fund (A)")[0]
    assert (load["source_id"], load["name"]) == ("Zeta_Fund_A", "Zeta Fund (A)")
    assert hub.upload("/loads/check", data, feed, source_id="Zeta Fund A").status_code == 422  # not a file for the one that waits
    assert "at least one letter" in hub.upload("/loads/check", data, feed, source_id="基金").json()["detail"]
    hub.release()
    again = hub.upload("/loads/check", data, feed, source_id="zeta fund (a)").json()["parts"][0]
    assert (again["source_id"], again["name"]) == ("Zeta_Fund_A", "Zeta Fund (A)")
    refused = hub.upload("/loads/check", data, feed, source_id="Zeta Fund A")
    assert (refused.status_code, refused.json()["detail"]) == (422, "'Zeta Fund A' is too close to 'Zeta Fund (A)', which ARP has already. Choose another name.")


def test_a_file_without_names_shows_the_names_in_use(hub):
    data = f"ISIN,Weight (%),Market value (local),Currency\n{SIEMENS},70,70000,EUR\n{SAP},30,30000,EUR\n".encode()
    part = hub.upload("/loads/check", data, source_id="P1").json()["parts"][0]
    assert {(change["name"], change["now_pct"]) for change in part["changes"]} == {("Siemens", 70), ("SAP", 30)}


def test_a_value_that_jumped_is_asked_about(hub):
    PostgresPortfolioStore(hub.dsn).append_observation(DataPointObservation(
        company_id="c_sap", field_id="climate_scope1_tco2e", field_name="Scope 1", value=18.2, unit="tCO2e", period="2026-10", source="internal_api"))  # fmt: skip
    load = hub.load(esg_file(c_sap=1.8), "esg", as_of="2026-11")[0]
    assert load["as_of"] == NEW
    jump = hub.get(f"/loads/{load['load_id']}")["jumps"][0]
    assert (jump["name"], jump["before"], jump["now"], jump["keep"]) == ("SAP", 18.2, 1.8, None)
    assert hub.point("esg_jump")["title"] == "1 ESG value changed a lot"
    decided = hub.post(f"/loads/{load['load_id']}/jumps", company_id="c_sap", field_id="climate_scope1_tco2e", keep=False).json()
    assert decided["jumps"][0]["keep"] is False and hub.point("esg_jump") is None


def test_a_security_master_file_shows_what_changes_and_needs_an_approver(hub):
    data = (MASTER_HEADER + f"M1,Siemens AG,{SIEMENS}\nM2,Newcomer,{isin(7)}\n").encode()
    check = hub.upload("/loads/check", data, "security_master", as_of=None).json()
    assert (check["master"]["companies"], check["master"]["new"], check["master"]["gone"]) == (2, 2, 0)
    assert hub.upload("/loads", data, "security_master", as_of=None).status_code == 403
    hub.act_as(APPROVER).load(data, "security_master", as_of=None)
    # an issuer only the file knows is a company for the file's own state
    hub.load(holdings_file(P1=[(SIEMENS, "Siemens", 50), (isin(7), "Newcomer", 50)]))
    assert hub.point("unmatched") is None


def test_undoing_the_only_load_leaves_no_new_state(hub):
    load = hub.load(holdings_file(P1=BOTH))[0]
    assert hub.post(f"/loads/{load['load_id']}/undo").json()["status"] == "undone"
    assert hub.state()["new"] is None
    assert hub.post(f"/loads/{load['load_id']}/undo").status_code == 409


@pytest.mark.parametrize(("form", "message"), [
    ({"as_of": "30.11.2026"}, "Choose a date (YYYY-MM-DD)."),
    ({"as_of": None}, "Choose a date (YYYY-MM-DD)."),
])  # fmt: skip
def test_a_load_needs_its_date(hub, form, message):
    response = hub.upload("/loads/check", holdings_file(P1=BOTH), **form)
    assert (response.status_code, response.json()["detail"]) == (422, message)


def test_the_data_before_the_first_release_shows_only_the_loads_it_came_from(hub):
    store = PostgresPortfolioStore(hub.dsn)
    for kind, source_id, month in (("holdings", "P1", "2026-09"), ("holdings", "P2", OLD[:7]), ("esg", "default", OLD[:7])):  # as an import records them: without rows
        record_load(store, LoadRecord(kind=kind, source_id=source_id, month=month, status="ok", content_hash="demo"))
    hub.hold("P2", BOTH, as_of="2026-10-12")
    record_load(store, LoadRecord(kind="holdings", source_id="P3", month=OLD[:7], status="ok", content_hash="demo"))  # its holdings are gone
    shown = [(load["feed"], load["source_id"], load["as_of"], load["rows"]) for load in hub.state()["in_use"]["loads"]]
    assert sorted(shown) == [("holdings", "P1", OLD, 2), ("holdings", "P2", OLD, 2)]


def test_an_earlier_load_shows_the_positions_of_its_month(hub):
    store = PostgresPortfolioStore(hub.dsn)
    hub.hold("P1", [(SAP, "SAP", 100)], as_of="2026-09-30")
    for month in ("2026-08", "2026-09", OLD[:7]):
        record_load(store, LoadRecord(kind="holdings", source_id="P1", month=month, status="ok", content_hash="demo"))
    shown = {(load["as_of"], load["rows"]) for load in hub.get("/loads")["loads"]}
    assert shown == {(OLD, 2), ("2026-09-30", 1), ("2026-08-31", 0)}


def test_a_recorded_esg_load_is_in_use_once_a_company_has_a_value(hub):
    """An old record can lack its rows. The feed read "In use" above a list where every load was "Earlier", also without any value."""
    store = PostgresPortfolioStore(hub.dsn)
    for source_id in ("simulated", "default"):
        for month in ("2026-09", OLD[:7]):
            record_load(store, LoadRecord(kind="esg", source_id=source_id, month=month, status="ok", content_hash="demo"))

    def shown() -> tuple:
        feed = next(f for f in hub.state()["feeds"] if f["feed"] == "esg")
        loads = {(load["name"], load["as_of"]) for load in hub.get("/loads", feed="esg")["loads"] if load["status"] == "in_use"}
        return feed["in_use_as_of"], feed["status_text"], loads

    assert shown() == (None, "2 simulated loads, no file loaded yet", set())
    store.append_observation(DataPointObservation(company_id="c_sap", field_id="climate_scope1_tco2e", field_name="Scope 1", value=3, period=OLD[:7], source="simulated"))
    assert shown() == (None, "2 simulated loads, no file loaded yet", set())  # made-up values are no data
    store.append_observation(DataPointObservation(company_id="c_sap", field_id="climate_scope1_tco2e", field_name="Scope 1", value=3, period=OLD[:7], source="internal_api"))
    in_use, _, loads = shown()
    assert (in_use, loads) == (OLD, {("ESG data", OLD)})
    assert "Simulated ESG data" in {load["name"] for load in hub.get("/loads", feed="esg")["loads"]}
