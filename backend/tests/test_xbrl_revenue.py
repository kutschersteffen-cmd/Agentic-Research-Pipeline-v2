"""Total revenue from company facts: which tag holds it, and which fiscal year a period belongs to. The figures are the real ones of
the named company, in millions of dollars, from its 10-K for 2025 unless the name says otherwise."""

from __future__ import annotations

import pytest

from arp.domains.stewardiq import vote_figures, vote_filings
from arp.ingestion.xbrl import XbrlFactSource
from arp.ingestion.xbrl_models import fiscal_year_of
from arp.ingestion.xbrl_revenue import annual_revenue, quarter_revenue, total_tag
from arp.storage.xbrl_models import FactRow
from arp.xbrl_pipeline.esef_json import dimensional_facts, flatten_xbrl_json
from arp.xbrl_pipeline.required import resolve_required, resolve_required_esef
from arp.xbrl_pipeline.segments import build_segments

EX = "RevenueFromContractWithCustomerExcludingAssessedTax"
INC = "RevenueFromContractWithCustomerIncludingAssessedTax"
NET = "RevenuesNetOfInterestExpense"
REGULATED = "RegulatedAndUnregulatedOperatingRevenue"


@pytest.mark.parametrize(("company", "values", "tag"), [
    ("Kinder Morgan: commodity sales and leases are no contract revenue", {"Revenues": 16937, EX: 15202}, "Revenues"),
    ("Humana: contract revenue is the small part beside premiums", {"Revenues": 129664, EX: 5833}, "Revenues"),
    ("Apple: contract revenue only", {EX: 416161}, EX),
    ("NextEra: the tag of utilities", {REGULATED: 27412, EX: 25800}, REGULATED),
    ("American Express: net of interest expense", {NET: 72229, EX: 41304}, NET),
    ("Jefferies: gross and net revenue, the net one counts", {"Revenues": 10823, NET: 7343, EX: 5546}, NET),
    ("BNSF: `Revenues` holds a detail", {"Revenues": 105, EX: 23421}, EX),
    ("Flowserve: `Revenues` is zero", {"Revenues": 0, EX: 4729}, EX),
    ("Constellation Brands: net sales, without excise tax", {EX: 9139, INC: 9755}, EX),
    ("Molson Coors: has the two tags the other way round", {EX: 13040, INC: 11140}, INC),
    ("Williams: less than the contracts, but revenue - costs = operating income",
     {"Revenues": 11950, EX: 14899, "CostsAndExpenses": 7754, "OperatingIncomeLoss": 4196}, "Revenues"),
    ("NetApp: the tags contradict each other", {"Revenues": 6237, EX: 6925, "OperatingIncomeLoss": 1674}, None),
    ("NetApp, if its costs did not add up either", {"Revenues": 6237, EX: 6925, "CostsAndExpenses": 9, "OperatingIncomeLoss": 1674}, None),
    ("NetApp, with its cost of sales and gross profit: the contract tag adds up",
     {"Revenues": 6237, EX: 6925, "OperatingIncomeLoss": 1674, "OperatingExpenses": 3225, "GrossProfit": 4899, "CostOfGoodsAndServicesSold": 2026}, EX),
    ("BlackRock 2024: expenses + operating income = the contract tag", {"Revenues": 12794, EX: 20407, "OperatingIncomeLoss": 7574, "OperatingExpenses": 12833}, EX),
    ("Con Edison, first quarter of 2026: the same sum confirms `Revenues`",
     {"Revenues": 5095, EX: 5231, "OperatingIncomeLoss": 1177, "OperatingExpenses": 3918}, "Revenues"),
    ("Zions: `Revenues` holds the fees only", {"Revenues": 662, EX: 529, "InterestIncomeExpenseNet": 2627}, None),
    ("Zions 2023: net of interest expense", {NET: 3115, "Revenues": 620, EX: 503, "InterestIncomeExpenseNet": 2438}, NET),
    ("M&T Bank: contract revenue is fees only", {EX: 1657, "InterestIncomeExpenseNet": 6948}, None),
    ("Camden: contract revenue without the rents", {EX: 13, "OperatingLeaseLeaseIncome": 1573}, None),
    ("a company with some rent beside its contracts", {EX: 16081, "OperatingLeaseLeaseIncome": 562}, EX),
    ("a bank without any revenue tag", {"InterestIncomeExpenseNet": 18466}, None),
    ("no figures", {}, None),
])  # fmt: skip
def test_the_tag_that_holds_total_revenue(company, values, tag):
    assert total_tag(values) == tag, company


def _year(value, start, end, fy, filed="2026-02-13", form="10-K", fp="FY"):
    return {"start": start, "end": end, "val": value, "fy": fy, "fp": fp, "form": form, "filed": filed}


def _facts(**tags):
    return {"facts": {"us-gaap": {t: {"units": {"USD": rows}} for t, rows in tags.items()}}}


KINDER_MORGAN = _facts(**{
    "Revenues": [_year(15100, "2024-01-01", "2024-12-31", 2025), _year(16937, "2025-01-01", "2025-12-31", 2025),
                 _year(4241, "2025-01-01", "2025-03-31", 2026, "2026-04-24", "10-Q", "Q1"), _year(4828, "2026-01-01", "2026-03-31", 2026, "2026-04-24", "10-Q", "Q1")],
    EX: [_year(13483, "2024-01-01", "2024-12-31", 2025), _year(15202, "2025-01-01", "2025-12-31", 2025),
         _year(3862, "2025-01-01", "2025-03-31", 2026, "2026-04-24", "10-Q", "Q1"), _year(4451, "2026-01-01", "2026-03-31", 2026, "2026-04-24", "10-Q", "Q1")],
})  # fmt: skip


def test_the_proxy_desk_and_the_company_store_read_the_total():
    figures = vote_figures.financials(KINDER_MORGAN, 2025, "2026-03-31")
    assert (figures["revenue"], figures["revenue_before"]) == (16937, 15100)
    assert figures["quarter"] == {"end": "2026-03-31", "revenue": 4828, "revenue_before": 4241}
    rows = [r for r in resolve_required(KINDER_MORGAN, company_id="kmi", cik="0001506307") if r.metric == "revenue"]
    assert [(r.fiscal_year, r.value, r.concept) for r in rows] == [(2024, 15100, "us-gaap:Revenues"), (2025, 16937, "us-gaap:Revenues")]


def test_contradicting_tags_give_no_revenue_anywhere():
    facts = _facts(**{"Revenues": [_year(6237, "2025-04-26", "2026-04-24", 2026)], EX: [_year(6925, "2025-04-26", "2026-04-24", 2026)]})
    assert annual_revenue(facts, 2026) is None and quarter_revenue(facts, "2026-04-24") is None
    assert vote_figures.financials(facts, 2026, None)["revenue"] is None
    assert [r.status for r in resolve_required(facts, company_id="ntap", cik="1")] == ["not_found", "not_found"]


@pytest.mark.parametrize(("end", "year"), [("2025-12-31", 2025), ("2023-01-01", 2022), ("2026-01-03", 2025), ("2026-01-31", 2026), ("2025-09-27", 2025)])
def test_the_fiscal_year_of_a_period(end, year):
    assert fiscal_year_of(end) == year


def test_a_year_that_ends_on_the_first_of_january_is_the_year_before():
    """Johnson & Johnson: two of its years end in the calendar year 2023."""
    facts = _facts(**{EX: [_year(79990, "2022-01-03", "2023-01-01", 2023, "2024-02-16"), _year(85159, "2023-01-02", "2023-12-31", 2023, "2024-02-16")]})
    assert [XbrlFactSource.fact_for_tags(facts, [EX], fiscal_year=y).value for y in (2022, 2023)] == [79990, 85159]
    assert vote_filings._period_year({"title": "J&J 10-K (period 2023-01-01)"}) == 2022


def test_the_pay_table_keeps_two_years_that_end_in_one_calendar_year_apart():
    ends = ("2022-01-02", "2023-01-01", "2023-12-31")
    html = "".join(f'<xbrli:context id="c{i}"><xbrli:period><xbrli:endDate>{end}</xbrli:endDate></xbrli:period></xbrli:context>'
                   f'<ix:nonFraction name="{vote_figures.PAY}" contextRef="c{i}">{i + 1}</ix:nonFraction>' for i, end in enumerate(ends))  # fmt: skip
    assert [(y["year"], y["ceo_pay"]) for y in vote_figures.series_of(html)] == [(2021, 1), (2022, 2), (2023, 3)]


def test_an_esef_report_keeps_two_years_that_end_in_one_calendar_year_apart():
    row = dict(company_id="x", cik="lei", taxonomy="ifrs-full", concept="Revenue", unit="EUR", form="ESEF", market="esef", source_sha="s",
               fiscal_year=2023, fiscal_period="FY", filed=None, accession=None)
    rows = [FactRow(**row, value=v, period_start=s, period_end=e) for v, s, e in ((1.0, "2022-01-03", "2023-01-01"), (2.0, "2023-01-02", "2023-12-31"))]
    found = [(r.fiscal_year, r.value) for r in resolve_required_esef(rows, company_id="x", lei="lei") if r.metric == "revenue"]
    assert found == [(2022, 1.0), (2023, 2.0)]


def test_esef_segments_find_the_total_of_a_year_that_ends_on_the_first_of_january():
    base = {"concept": "ifrs-full:Revenue", "entity": "scheme:lei", "period": "2022-01-03T00:00:00/2023-01-02T00:00:00", "unit": "iso4217:EUR"}
    axis = "ifrs-full:SegmentsAxis"
    parts = [(100, {}), (60, {axis: "x:NorthMember"}), (40, {axis: "x:SouthMember"})]
    doc = {"facts": {f"f{i}": {"value": str(v), "decimals": 0, "dimensions": base | dims} for i, (v, dims) in enumerate(parts)}}
    rows, _ = flatten_xbrl_json(doc, company_id="x", lei="lei", source_sha="s", filing={})
    totals = {(r.tag_id, r.fiscal_year): r.value for r in rows}
    segments = build_segments(dimensional_facts(doc)[0], totals, market="esef", company_id="x", accession=None)
    assert [(s.fiscal_year, s.member, s.value, s.sum_matches_total) for s in segments] == [(2022, "x:NorthMember", 60, True), (2022, "x:SouthMember", 40, True)]
