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
        "metric": "revenue", "fiscal_year": 2025, "period_start": "2025-01-01", "period_end": "2025-12-31", "value": 16937, "unit": "USD", "status": "found", "note": None,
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


def test_years_before_a_share_split_are_empty():  # Netflix: 10 for 1 in 2025; the 10-K for 2025 restates 2024 and 2023 only
    years = {y: (f"{y}-01-01", f"{y}-12-31") for y in range(2021, 2026)}
    def per(tag_unit, old, new):  # noqa: E306
        rows = [_row(years[y], old, filed=f"{y + 1}-02-01") for y in (2021, 2022, 2023, 2024)]
        return {tag_unit: rows + [_row(years[y], new, filed="2026-02-01") for y in (2023, 2024, 2025)]}

    facts = _facts({"Revenues": [_row(years[y], 9) for y in years], "EarningsPerShareDiluted": per("USD/shares", 10, 1),
                    "WeightedAverageNumberOfDilutedSharesOutstanding": per("shares", 43, 430)})  # fmt: skip
    found = {(f.metric, f.fiscal_year): (f.value, f.note) for f in figures(facts, ["eps_diluted", "diluted_shares"])}
    before = (None, "Stated before a share split")
    assert [found["eps_diluted", y] for y in years] == [before, before, (1, None), (1, None), (1, None)]
    assert found["diluted_shares", 2022] == before and found["diluted_shares", 2023] == (430, None)


def test_a_detail_under_the_first_tag_is_passed_over():  # Johnson & Johnson 2025, and Merck, whose two tags differ by acquired research
    rnd = ("ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost")
    tag = lambda *values: _one(_facts({t: [_row(Y25, v)] for t, v in zip(rnd, values, strict=True)}), "rnd").value  # noqa: E731
    assert (tag(109, 14665), tag(30531, 24000)) == (14665, 30531)
    parts = _facts({"DepreciationDepletionAndAmortization": [_row(Y25, 447)], "DepreciationAmortizationAndAccretionNet": [_row(Y25, 2097)]})
    assert _one(parts, "depreciation").value == 2097  # McDonald's 2024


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


NOW = (None, "2025-12-31")


def _found(tags, forms="10-K"):
    rows = {t: v if isinstance(v, list) else [_row(NOW if t in ("Assets", "Goodwill", "LiabilitiesAndStockholdersEquity") else Y25, v, form=forms)] for t, v in tags.items()}
    return {f.metric: f for f in figures(_facts(rows), years=[2025])}


def test_total_assets_are_those_that_equal_liabilities_and_equity():  # Devon 2022, which a later filing repeats with two digits swapped
    assets = [_row(NOW, 23721), _row(NOW, 23271, filed="2027-02-13")]
    assert _found({"Revenues": 9, "Assets": assets, "LiabilitiesAndStockholdersEquity": 23721})["total_assets"].value == 23721
    wrong = _found({"Revenues": 9, "Assets": 23271, "LiabilitiesAndStockholdersEquity": 23721})["total_assets"]
    assert (wrong.value, wrong.status, wrong.note) == (None, "implausible", "Total assets and total liabilities and equity differ")
    parts = _found({"Revenues": 9, "Assets": 500, "LiabilitiesAndStockholdersEquity": 500_000, "Goodwill": 90_000})  # assets in thousands
    assert (parts["total_assets"].status, parts["goodwill"].value) == ("implausible", 90_000)


def test_a_filing_that_states_a_figure_in_thousands_of_the_others_loses():
    revenue = [_row(Y25, 26_885e6), _row(Y25, 26_885e6, filed="2026-08-01"), _row(Y25, 26_885e3, filed="2027-02-13")]
    assert _found({"Revenues": revenue, "Assets": [_row(NOW, 60e9)]})["revenue"].value == 26_885e6


def test_a_year_stated_in_another_unit_than_the_others_is_empty():  # Universe Pharmaceuticals 2024
    years = {y: (f"{y}-01-01", f"{y}-12-31") for y in range(2021, 2026)}
    factor = dict.fromkeys(years, 1) | {2024: 1000}
    facts = _facts({"Revenues": [_row(p, 32e6 * factor[y]) for y, p in years.items()], "Assets": [_row((None, p[1]), 41e6 * factor[y]) for y, p in years.items()],
                    "Liabilities": [_row((None, p[1]), 13e6 * factor[y]) for y, p in years.items()]})  # fmt: skip
    found = figures(facts, ["revenue", "total_assets"])
    assert {f.fiscal_year for f in found if f.status == "implausible"} == {2024}
    assert len([f for f in found if f.value]) == 8


def test_shares_a_thousand_times_those_of_the_other_years_are_empty():  # New Peoples Bankshares 2022
    shares = [_row((f"{y}-01-01", f"{y}-12-31"), 23.9e9 if y == 2022 else 23.9e6) for y in range(2021, 2025)]
    facts = _facts({"Revenues": [_row((f"{y}-01-01", f"{y}-12-31"), 50e6) for y in range(2021, 2025)]} | {"WeightedAverageNumberOfDilutedSharesOutstanding": {"shares": shares}})  # fmt: skip
    assert [f.fiscal_year for f in figures(facts) if f.status == "implausible"] == [2022]


def test_net_income_is_the_shareholders_and_not_the_minorities():  # Freeport 2025
    tags = {"ProfitLoss": 4152, "NetIncomeLossAvailableToCommonStockholdersBasic": 2190}
    found = _found(tags | {"NetIncomeLossAttributableToNoncontrollingInterest": 1948})["net_income"]
    assert (found.value, found.tag) == (2204, "us-gaap:ProfitLoss - NetIncomeLossAttributableToNoncontrollingInterest")
    assert _found(tags)["net_income"].value == 2190
    assert _found(tags | {"NetIncomeLoss": 2205, "NetIncomeLossAttributableToNoncontrollingInterest": 1948})["net_income"].value == 2205


def test_revenue_far_above_total_assets_is_empty():  # Tigo Energy
    assert _found({"Revenues": 145e9, "Assets": [_row(NOW, 127e6)]})["revenue"].status == "implausible"


def test_an_answer_without_the_sec_number_gives_figures_without_a_link():  # ZeroStack
    facts = {k: v for k, v in _facts({"Revenues": [_row(Y25, 100)]}).items() if k != "cik"}
    assert (_one(facts, "revenue").value, _one(facts, "revenue").url) == (100, None)


@pytest.mark.parametrize(("eps", "shares", "empty"), [
    (11.95, 717e6, set()),
    (11.95, 717, {"diluted_shares"}),  # McDonald's: in millions
    (11.95, 717e12, {"diluted_shares"}),  # Nomura: multiplied by a million
    (1195, 717e6, {"eps_diluted"}),  # Wise: in cents
    (11.95, 12e3, {"eps_diluted", "diluted_shares"}),
])  # fmt: skip
def test_earnings_per_share_and_shares_must_give_the_net_income(eps, shares, empty):
    per_share = {"EarningsPerShareDiluted": {"USD/shares": [_row(Y25, eps)]}, "WeightedAverageNumberOfDilutedSharesOutstanding": {"shares": [_row(Y25, shares)]}}
    found = {f.metric: f for f in figures(_facts({"NetIncomeLoss": [_row(Y25, 8.568e9)]} | per_share), years=[2025])}
    assert {m for m in ("eps_diluted", "diluted_shares") if found[m].status == "implausible"} == empty


def test_a_figure_that_cannot_be_is_empty_and_so_is_what_is_worked_out_from_it():
    found = _found({"Revenues": 100, "GrossProfit": 130, "Goodwill": 900, "NetCashProvidedByUsedInOperatingActivities": 50,
                    "PaymentsToAcquirePropertyPlantAndEquipment": -20, "PaymentsOfDividends": -5})  # fmt: skip
    assert {m: f.note for m, f in found.items() if f.status == "implausible"} == {
        "gross_profit": "More than revenue", "goodwill": "More than total assets", "capex": "Negative", "dividends": "Negative"}
    assert (found["free_cash_flow"].value, found["free_cash_flow"].status) == (None, "not_reported")


def test_yearly_figures_of_an_announcement_count_only_without_an_annual_report():  # Canadian National tags them in a 6-K, not in its 40-F
    only = _facts({"Assets": [_row(NOW, 500, form="6-K")], "Revenues": [_row(Y25, 100, form="6-K")]})
    assert (_one(only, "revenue").value, _one(only, "revenue").form) == (100, "6-K")
    both = _facts({"Revenues": [_row(Y25, 100, form="20-F"), _row(Y25, 90, form="6-K", filed="2026-08-01")]})
    assert _one(both, "revenue").value == 100
