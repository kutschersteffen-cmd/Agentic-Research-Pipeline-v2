"""Valuation figures from SEC company facts (spec 2026-12-27-valuation-foundation, AC-15 and AC-16), on an invented company."""
from __future__ import annotations

import pytest

from arp.core.valuation.company_value import value_company
from arp.core.valuation.request import ValueCompanyRequest
from arp.domains.data_hub.filing_figures import filing_figures

PRE_TAX = "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"
YEAR = {
    "Revenues": 1000, "OperatingIncomeLoss": 100, "DepreciationDepletionAndAmortization": 50, PRE_TAX: 80, "IncomeTaxExpenseBenefit": 20,
    "NetIncomeLoss": 60, "InterestExpense": 20, "PaymentsToAcquirePropertyPlantAndEquipment": 55,
}  # fmt: skip
BALANCE = {
    "AssetsCurrent": 400, "LiabilitiesCurrent": 250, "CashAndCashEquivalentsAtCarryingValue": 70, "ShortTermInvestments": 30, "DebtCurrent": 40,
    "LongTermDebtNoncurrent": 300, "FinanceLeaseLiability": 10, "OperatingLeaseLiability": 90,
}  # fmt: skip


def _row(value: float, *, start: str | None = "2025-01-01", end: str = "2025-12-31") -> dict:
    row = {"val": value, "end": end, "form": "10-K", "fp": "FY", "fy": 2025, "filed": "2026-02-10", "accn": "0000000000-26-000001"}
    return row | {"start": start} if start else row


def _facts(**changes: float | None) -> dict:
    """The invented company's facts in full dollars; a change of None takes the tag away."""
    tagged = {t: {"USD": [_row(v * 1e6)]} for t, v in (YEAR | {k: v for k, v in changes.items() if k in YEAR}).items() if v is not None}
    balances = BALANCE | {k: v for k, v in changes.items() if k not in YEAR and k != "shares"}
    tagged |= {t: {"USD": [_row(v * 1e6, start=None)]} for t, v in balances.items() if v is not None}
    tagged["EarningsPerShareDiluted"] = {"USD/shares": [_row(2.0)]}
    tagged["WeightedAverageNumberOfDilutedSharesOutstanding"] = {"shares": [_row(changes.get("shares", 30e6))]}
    return {"facts": {"us-gaap": {t: {"units": units} for t, units in tagged.items()}}}


def test_figures_match_the_calculation_by_hand_and_can_be_valued():
    found = filing_figures(_facts(), 2025)
    assert found.missing == [] and found.notes == [] and found.period_end == "2025-12-31"
    figures = found.figures
    assert figures.model_dump(exclude_none=True) == {
        "unit": "USD m", "revenue": 1000, "other_cost": 850, "other_cost_variable_pct": 0, "depreciation": 50, "capex": 55,
        "working_capital": (400 - 70 - 30) - (250 - 40), "tax_rate_pct": 25, "net_debt": 300 + 40 + 10 - 70 - 30, "shares": 30,
    }  # fmt: skip
    assert "OperatingLeaseLiability" not in {f.tag for f in found.facts}  # its rent is already an operating cost
    # free cash flow 1000 - 850 - 25 tax - 55 = 70 in the forecast
    valued = value_company(ValueCompanyRequest(figures=figures, revenue_growth_pct=[0], wacc_pct=8))
    assert valued.before.years[0].free_cash_flow == pytest.approx(70)


@pytest.mark.parametrize(("changes", "missing", "note"), [
    ({PRE_TAX: -10}, "tax_rate_pct", "made a loss"),
    ({"IncomeTaxExpenseBenefit": 60}, "tax_rate_pct", "one-off"),
    ({"ShortTermBorrowings": 10, "LongTermDebtCurrent": 15}, "working_capital", "as the sum of its parts"),
    ({"ShortTermInvestments": None, "AvailableForSaleSecuritiesDebtSecurities": 120}, "working_capital", "how many are short-term"),
])  # fmt: skip
def test_an_unsafe_required_input_is_missing_with_its_reason(changes, missing, note):
    found = filing_figures(_facts(**changes), 2025)
    assert found.figures is None and missing in found.missing
    assert any(note in n for n in found.notes)


def test_shares_stated_in_millions_leave_the_company_value_possible():
    found = filing_figures(_facts(shares=30), 2025)
    assert found.missing == ["shares"] and found.figures.shares is None
    assert "earnings per share" in found.notes[0]


def test_operating_income_is_replaced_with_a_note():
    found = filing_figures(_facts(OperatingIncomeLoss=None), 2025)
    assert found.figures.other_cost == 1000 - (80 + 20) - 50
    assert "contains other income" in found.notes[0]


def test_a_detail_under_the_first_depreciation_tag_is_not_taken_for_the_whole():
    facts = _facts(DepreciationDepletionAndAmortization=10)
    facts["facts"]["us-gaap"]["DepreciationAndAmortization"] = {"units": {"USD": [_row(50e6)]}}
    assert filing_figures(facts, 2025).figures.depreciation == 50


def test_debt_that_already_contains_leases_does_not_count_them_again():
    found = filing_figures(_facts(LongTermDebtNoncurrent=None, LongTermDebtAndCapitalLeaseObligations=310), 2025)
    assert found.figures.net_debt == 250


def test_a_balance_of_another_day_in_the_same_filing_is_ignored():
    facts = _facts()
    facts["facts"]["us-gaap"]["AssetsCurrent"]["units"]["USD"].insert(0, _row(5e6, start=None, end="2025-06-30"))
    assert filing_figures(facts, 2025).figures.working_capital == 90


@pytest.mark.parametrize("tag", ["AssetsCurrent", "PaymentsToAcquirePropertyPlantAndEquipment", "DepreciationDepletionAndAmortization"])
def test_no_figures_without_a_required_input(tag):
    found = filing_figures(_facts(**{tag: None}), 2025)
    assert found.figures is None and found.missing


def test_a_year_without_revenue_has_no_figures():
    assert filing_figures(_facts(), 2019).missing == ["revenue"]
