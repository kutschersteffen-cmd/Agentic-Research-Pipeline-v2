"""Open points of the Data Hub (spec `data-hub`, decisions 9 and 16 to 20): what stops a release and what is accepted."""

from __future__ import annotations

import time
from uuid import UUID

import pytest

from arp.db.models import Company, CompanyIdentifier
from arp.db.postgres_models import CompanyModel
from arp.db.session import transaction
from arp.domains.data_hub.states import matching
from arp.domains.data_hub.states.held import held_securities
from arp.schemas.portfolio import DataPointObservation
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore
from tests.data_hub_helpers import ANALYST, APPROVER, FUND, NEW, SAP, SIEMENS, data_hub, esg_file, holdings_file, isin

BOTH = [(SIEMENS, "Siemens", 50), (SAP, "SAP", 50)]


@pytest.fixture
def hub(pg):
    with data_hub(pg) as hub:
        yield hub


def _off(weight: float) -> bytes:
    return holdings_file(P1=[(SIEMENS, "Siemens", 50), (SAP, "SAP", weight - 50)], P2=BOTH)


def test_a_portfolio_without_a_file_stops_the_release_until_accepted(hub):
    hub.load(holdings_file(P1=BOTH))
    point = hub.point("missing_holdings")
    assert (point["point_id"], point["title"], point["effect"]) == ("missing_holdings:P2", "P2 has no holdings for 30 Nov 2026", "stops")
    assert hub.state()["steps"]["load"] == {"status": "now", "text": "1 of 2 portfolios"}
    after = hub.post("/points/accept", point_ids=["missing_holdings:P2"], reason="Comes next month").json()
    assert [(a["title"], a["reason"], a["by"]) for a in after["accepted"]] == [("P2 has no holdings for 30 Nov 2026", "Comes next month", "Ann")]
    assert after["steps"]["load"]["status"] == "done"
    reopened = hub.post("/points/reopen", point_id="missing_holdings:P2").json()
    assert not reopened["accepted"] and "missing_holdings:P2" in [p["point_id"] for p in reopened["points"]]


def test_an_acceptance_for_this_state_ends_when_the_sum_changes(hub):
    hub.load(_off(99.8))
    assert hub.point("sum_off")["title"] == "P1 adds up to 99.8 %"
    hub.post("/points/accept", point_ids=["sum_off:P1"], reason="Rounding")
    assert hub.point("sum_off") is None
    hub.load(_off(99.7), replace="true")
    assert hub.point("sum_off")["title"] == "P1 adds up to 99.7 %"


@pytest.mark.parametrize(("weight", "stays"), [(99.7, True), (99.6, False)])
def test_a_standing_acceptance_holds_up_to_its_limit(hub, weight, stays):
    hub.load(_off(99.8))
    assert hub.post("/points/accept", point_ids=["sum_off:P1"], reason="Rounding", valid="standing", limit_pct=0.3).status_code == 200
    hub.load(_off(weight), replace="true")
    assert (hub.point("sum_off") is None) is stays


def test_a_security_without_a_company_is_solved_by_a_match_not_by_accepting(hub):
    hub.load(holdings_file(P1=[(SIEMENS, "Siemens", 60), (FUND, "Money fund", 40)], P2=BOTH))
    point = hub.point("unmatched")
    assert (point["title"], point["facts"], point["weight_pct"]) == ("1 security has no company", [{"label": "Money fund", "value": "P1"}], 20.0)
    refused = hub.post("/points/accept", point_ids=["unmatched:-"], reason="Fine")
    assert (refused.status_code, refused.json()["detail"]) == (409, "This point has to be solved.")
    with transaction(hub.dsn) as s:
        found = {h.security_id: h for h in held_securities(s)}
        assert found[FUND].unmatched and [(h.holder_id, h.value_eur) for h in found[FUND].held_in] == [("P1", 40_000)]
        assert found[SIEMENS].company_id == UUID(hub.siemens)
        matching.set_aside(s, [FUND], "Ann")
    assert hub.point("unmatched") is None


def test_accepting_needs_a_reason_and_an_open_point(hub):
    hub.load(holdings_file(P1=BOTH))
    blank = hub.post("/points/accept", point_ids=["missing_holdings:P2"], reason=" ")
    assert (blank.status_code, blank.json()["detail"]) == (422, "Give a reason.")
    assert hub.post("/points/accept", point_ids=["sum_off:P1"], reason="x").status_code == 409
    assert hub.post("/points/accept", point_ids=["missing_holdings:P2"], reason="x", valid="standing").status_code == 422


def test_what_is_accepted_without_a_new_state_goes_into_the_next_one(hub):
    assert hub.point("no_esg")["title"] == "2 companies have no ESG data"
    hub.post("/points/accept", point_ids=["no_esg:-"], reason="Provider is late", valid="standing")
    assert hub.point("no_esg") is None
    hub.load(holdings_file(P1=BOTH, P2=BOTH))
    assert [a["kind"] for a in hub.state()["accepted"]] == ["no_esg"]
    hub.load(esg_file(c_sap=5), "esg", as_of=NEW)
    assert hub.point("no_esg")["title"] == "1 company has no ESG data"


def test_the_companies_without_esg_data_are_listed(hub):
    PostgresPortfolioStore(hub.dsn).append_observation(DataPointObservation(
        company_id="c_sap", field_id="climate_scope1_tco2e", field_name="Scope 1", value=3, period="2026-10", source="simulated"))  # fmt: skip
    rows = hub.get("/points/no_esg/companies")["companies"]
    assert [(r["name"], r["portfolios"], r["weight_pct"], r["simulated"]) for r in rows] == [("Siemens", ["P1", "P2"], 60, False), ("SAP", ["P1", "P2"], 40, True)]
    assert hub.point("no_esg")["detail"] == "1 of them has only simulated values"
    assert f'{hub.sap},SAP,"P1, P2",40.0,True' in hub.client.get("/api/data-hub/points/no_esg/companies.csv").text


def test_an_issuer_is_the_company_the_registry_knows_by_another_of_its_isins(hub):
    """As the release will find it: before it, no company is counted that will not be there afterwards."""
    second = isin(77)
    hub.act_as(APPROVER).load(f"issuer_id,issuer_name,isin\nSIE,Siemens AG,{SIEMENS}\nSIE,Siemens AG,{second}\n".encode(), "security_master", as_of=None)
    hub.act_as(ANALYST).load(holdings_file(P1=[(second, "Siemens pref", 100)], P2=[(second, "Siemens pref", 100)]))
    assert [row["company_id"] for row in hub.get("/points/no_esg/companies")["companies"]] == [hub.siemens]


def test_two_companies_of_one_name_are_one_point(hub):
    hub.add_company("Siemens AG", "c_siemens_2")
    assert hub.point("listed_twice")["title"] == "1 company name is listed twice"


def test_the_steps_go_from_loading_to_the_release(hub):
    assert {s["status"] for s in hub.state()["steps"].values()} == {"later"}
    hub.load(holdings_file(P1=BOTH, P2=BOTH))
    assert hub.state()["steps"]["check"] == {"status": "now", "text": "1 to decide"}
    hub.load(esg_file(c_sap=5, c_siemens=5), "esg", as_of=NEW)
    steps = hub.state()["steps"]
    assert {name: step["status"] for name, step in steps.items()} == {"load": "done", "match": "done", "check": "done", "release": "now"}
    assert [step["text"] for step in steps.values()] == ["2 of 2 portfolios", "All matched", "Nothing to decide", "Now"]


def test_the_overview_of_a_large_state_is_fast(hub):
    """AC-49: 7 portfolios, 3,600 positions, 2,500 companies."""
    securities = [isin(10_000 + n) for n in range(2_500)]
    with transaction(hub.dsn) as s:
        companies = [Company(name=f"Company {n}") for n in range(2_500)]
        s.add_all([*companies, *(CompanyModel(company_id=f"c{n}", name=f"Company {n}") for n in range(2_500))])
        s.flush()
        for n, company in enumerate(companies):
            s.add_all([CompanyIdentifier(company_id=company.id, scheme="ISIN", value=securities[n]),
                       CompanyIdentifier(company_id=company.id, scheme="UNIVERSE", value=f"C{n}")])  # fmt: skip
    size = 3_600 // 7
    held = {f"B{p}": [(securities[(p * 400 + n) % 2_500], f"Company {n}", round(100 / size, 6)) for n in range(size)] for p in range(7)}
    hub.load(holdings_file(**held))
    hub.load(esg_file(**{f"c{n}": n + 1 for n in range(2_500)}), "esg", as_of=NEW)
    times = []
    for _ in range(5):
        started = time.perf_counter()
        hub.state()
        times.append(time.perf_counter() - started)
    assert sorted(times)[2] < 1.5
