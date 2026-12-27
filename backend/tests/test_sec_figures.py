"""Key figures from SEC company facts: which filing, period, currency and tag counts, and what an empty one says (spec sec-company-data, slice 2)."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from arp.api.main import app
from arp.db.companies import resolve
from arp.db.session import transaction
from arp.domains.data_hub.sec_figures import METRICS, figures
from arp.platform import sec_client
from arp.standins import StandInSec

EX = "RevenueFromContractWithCustomerExcludingAssessedTax"
Y25, Y24 = ("2025-01-01", "2025-12-31"), ("2024-01-01", "2024-12-31")


def _row(span, value, *, form="10-K", filed="2026-02-13", accn="0000000123-26-000001"):
    start, end = span
    return {"start": start, "end": end, "val": value, "form": form, "filed": filed, "accn": accn} | ({} if start else {"start": None})


def _facts(us_gaap=None, ifrs=None, currency="USD"):
    def concepts(tags):
        return {tag: {"units": rows if isinstance(rows, dict) else {currency: rows}} for tag, rows in (tags or {}).items()}

    assets = {"Assets": [_row((None, "2025-12-31"), 500)]}
    us_gaap = assets | us_gaap if us_gaap is not None else None
    return {"cik": 123, "entityName": "Alpha", "facts": {"us-gaap": concepts(us_gaap), "ifrs-full": concepts(ifrs)}}


def _one(facts, metric, year=2025, **kw):
    [figure] = figures(facts, [metric], years=[year], **kw)
    return figure


def test_a_figure_names_its_tag_and_filing():
    figure = _one(_facts({"Revenues": [_row(Y25, 16937)], EX: [_row(Y25, 15202)]}), "revenue")
    assert figure.model_dump() == {
        "metric": "revenue", "fiscal_year": 2025, "period_start": "2025-01-01", "period_end": "2025-12-31", "value": 16937, "unit": "USD", "status": "found",
        "tag": "us-gaap:Revenues", "form": "10-K", "filed_at": "2026-02-13", "inputs": [],
        "url": "https://www.sec.gov/Archives/edgar/data/123/000000012326000001/0000000123-26-000001-index.htm"}  # fmt: skip


@pytest.mark.parametrize(("tags", "metric", "status"), [
    ({EX: 1657, "InterestIncomeExpenseNet": 6948}, "revenue", "contradictory"),
    ({"InterestIncomeExpenseNet": 6948}, "revenue", "not_reported"),
    ({"Revenues": 10}, "rnd", "not_reported"),
])  # fmt: skip
def test_an_empty_figure_says_why(tags, metric, status):
    figure = _one(_facts({t: [_row(Y25, v)] for t, v in tags.items()}), metric)
    assert (figure.status, figure.value, figure.tag, figure.url, figure.unit) == (status, None, None, None, "USD")


def test_a_detail_under_the_first_tag_is_passed_over():  # Johnson & Johnson 2025, and Merck, whose two tags differ by acquired research
    rnd = ("ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost")
    tag = lambda *values: _one(_facts({t: [_row(Y25, v)] for t, v in zip(rnd, values, strict=True)}), "rnd").value  # noqa: E731
    assert (tag(109, 14665), tag(30531, 24000)) == (14665, 30531)


@pytest.mark.parametrize(("tags", "value", "status"), [
    ({"RevenueFromContractsWithCustomers": 9590}, 9590, "found"),  # RELX
    ({"RevenueFromContractsWithCustomers": 11110, "InterestRevenueCalculatedUsingEffectiveInterestMethod": 36189}, None, "contradictory"),  # Barclays
    ({"RevenueFromContractsWithCustomers": 36, "RevenueFromSaleOfGoods": 1191}, None, "contradictory"),  # argenx
    ({"RevenueFromContractsWithCustomers": 36, "Revenue": 1191}, 1191, "found"),
    ({"RevenueFromSaleOfGoods": 1191}, None, "not_reported"),
])  # fmt: skip
def test_ifrs_contract_revenue_counts_only_as_the_whole(tags, value, status):
    figure = _one(_facts(ifrs={t: [_row(Y25, v, form="20-F")] for t, v in tags.items()}), "revenue")
    assert (figure.value, figure.status) == (value, status)


def test_free_cash_flow_needs_both_inputs():
    cash = "NetCashProvidedByUsedInOperatingActivities"
    facts = _facts({cash: [_row(Y25, 500), _row(Y24, 400)], "PaymentsToAcquirePropertyPlantAndEquipment": [_row(Y25, 120)]})
    new, old = figures(facts, ["free_cash_flow"])
    assert (new.value, new.status, new.inputs, new.form) == (380, "found", ["operating_cash_flow", "capex"], "10-K")
    assert (old.fiscal_year, old.value, old.status, old.url) == (2024, None, "not_reported", None)


def test_a_restated_year_shows_the_value_filed_last():
    facts = _facts({EX: [_row(Y24, 90, filed="2025-02-13", accn="0000000123-25-000001"), _row(Y24, 88), _row(Y25, 95)]})
    figure = _one(facts, "revenue", 2024)
    assert (figure.value, figure.filed_at) == (88, "2026-02-13") and "26-000001" in figure.url


def test_two_years_that_end_in_one_calendar_year():
    facts = _facts({EX: [_row(("2022-01-03", "2023-01-01"), 79990), _row(("2023-01-02", "2023-12-31"), 85159)]})
    assert [(f.fiscal_year, f.value) for f in figures(facts, ["revenue"])] == [(2023, 85159), (2022, 79990)]


def test_a_foreign_filer_is_shown_in_the_currency_it_reports_in():
    ifrs = {"Assets": {"EUR": [_row((None, "2025-12-31"), 700, form="20-F")], "USD": [_row((None, "2025-12-31"), 756, form="20-F")]},
            "Revenue": {"EUR": [_row(Y25, 100, form="20-F")], "USD": [_row(Y25, 108, form="20-F")]}}  # fmt: skip
    figure = _one(_facts(ifrs=ifrs), "revenue")
    assert (figure.value, figure.unit, figure.form, figure.tag) == (100, "EUR", "20-F", "ifrs-full:Revenue")
    without_assets = _facts(ifrs={"Revenue": ifrs["Revenue"]})
    assert _one(without_assets, "revenue").unit == "EUR"


def test_quarters_come_from_quarterly_reports_only():
    q = {"form": "10-Q", "filed": "2026-07-30"}
    quarter, half = ("2026-04-01", "2026-06-30"), ("2026-01-01", "2026-06-30")
    facts = _facts({EX: [_row(quarter, 25, **q), _row(half, 48, **q), _row(Y25, 95)],
                    "Assets": [_row((None, "2026-06-30"), 520, **q), _row((None, "2025-12-31"), 500, **q), _row((None, "2025-12-31"), 500)]})  # fmt: skip
    found = figures(facts, ["total_assets", "rnd", "revenue"], period="quarter")
    assert [(f.metric, f.period_end, f.value, f.status) for f in found] == [
        ("revenue", "2026-06-30", 25, "found"), ("rnd", "2026-06-30", None, "not_reported"), ("total_assets", "2026-06-30", 520, "found")]


def test_the_newest_five_years_are_listed():
    facts = _facts({EX: [_row((f"{y}-01-01", f"{y}-12-31"), y) for y in range(2018, 2026)]})
    assert [f.fiscal_year for f in figures(facts, ["revenue"])] == [2025, 2024, 2023, 2022, 2021]
    assert [f.fiscal_year for f in figures(facts, ["revenue"], years=[2018])] == [2018]


def test_a_company_without_usable_facts_has_no_figures():
    assert figures({"cik": 1, "facts": {"dei": {}}}) == []


@pytest.fixture
def get(pg, tmp_path):
    with transaction(pg) as s:
        resolve(s, [("CIK", "0000000123")], name="Alpha Inc", allow_create=True)
    sec_client.use_stand_in(StandInSec(tmp_path))

    def ask(query="", **answer):
        (tmp_path / "sec.json").write_text(json.dumps({"https://data.sec.gov/api/xbrl/companyfacts/CIK0000000123.json": answer} if answer else {}))
        return TestClient(app).get(f"/api/companies/CIK:0000000123/sec/figures{query}")

    yield ask
    sec_client.use_stand_in(None)


def test_the_endpoint(get):
    body = _facts({EX: [_row(Y25, 95)]})
    assert [f["metric"] for f in get(body=body).json()["figures"]] == list(METRICS)
    [figure] = get("?metric=revenue&year=2025", body=body).json()["figures"]
    assert (figure["value"], figure["unit"], figure["status"]) == (95, "USD", "found")
    assert get("?metric=ebitda", body=body).status_code == 422
    assert get().json() == {"cik": "123", "figures": []}  # SEC has nothing for the number
    assert [get(status=s).status_code for s in (403, 503)] == [502, 503]


def test_a_quarter_may_have_sixteen_weeks():  # Kroger
    facts = _facts({EX: [_row(("2026-02-01", "2026-05-23"), 46121, form="10-Q")]})
    assert [f.value for f in figures(facts, ["revenue"], period="quarter")] == [46121]
