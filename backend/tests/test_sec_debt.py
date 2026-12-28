"""Total debt, net debt and interest expense from SEC company facts (spec key-figures). The cases are real balance sheets, in USD million."""

from __future__ import annotations

import pytest

from arp.domains.data_hub.sec_debt import short_term_debt, short_term_investments, total_debt
from arp.domains.data_hub.sec_figures import figures

Y25 = {"start": "2025-01-01", "end": "2025-12-31"}
FILED = {"form": "10-K", "filed": "2026-02-13", "accn": "0000000123-26-000001"}


def _found(metric, balances, flows=()):
    concepts = {t: {"units": {"USD": [{"end": Y25["end"], "val": v} | FILED]}} for t, v in {"Assets": 500, **balances}.items()}
    concepts |= {t: {"units": {"USD": [Y25 | {"val": v} | FILED]}} for t, v in {"Revenues": 300, **dict(flows)}.items()}
    [figure] = figures({"cik": 123, "entityName": "Alpha", "facts": {"us-gaap": concepts}}, [metric], years=[2025])
    return figure


@pytest.mark.parametrize(("tags", "debt"), [
    ({"LongTermDebtNoncurrent": 80, "LongTermDebtCurrent": 10, "CommercialPaper": 5}, 95),
    ({"LongTermDebtNoncurrent": 80, "DebtCurrent": 15}, 95),
    ({"LongTermDebtNoncurrent": 80, "DebtCurrent": 15, "LongTermDebtCurrent": 10, "ShortTermBorrowings": 5}, 95),
    ({"LongTermDebt": 90, "ShortTermBorrowings": 5}, 95),
    ({"LongTermDebt": 783, "LongTermDebtNoncurrent": 742, "ShortTermBorrowings": 41}, 783),  # T-Mobile US: they are the part due within a year
    ({"LongTermDebt": 800, "LongTermDebtNoncurrent": 740, "ShortTermBorrowings": 65}, 865),  # RTX: two amounts
    ({"LongTermDebt": 90, "LongTermDebtNoncurrent": 80, "LongTermDebtCurrent": 10}, 90),
    ({"LongTermDebt": 90, "LongTermDebtNoncurrent": 80}, 90),  # the total holds the part due within a year
    ({"DebtLongtermAndShorttermCombinedAmount": 95}, 95),
    ({"LongTermDebtNoncurrent": 24, "LongTermDebtCurrent": 10, "DebtCurrent": 0, "LongTermDebt": 34}, 34),  # Dollar Tree
    ({"LongTermDebt": 90, "LongTermDebtCurrent": 10, "ShortTermBorrowings": 5, "DebtInstrumentCarryingAmount": 91}, 95),  # the notes show it is in
    ({"LongTermDebtNoncurrent": 173, "LongTermDebtCurrent": 30, "ShortTermBorrowings": 30, "LongTermDebt": 203}, 203),  # Intercontinental Exchange
    ({"LongTermDebtNoncurrent": 127, "LongTermDebt": 2}, 127),  # Arthur J. Gallagher: one small loan
    ({"LongTermDebtNoncurrent": 38, "LongTermDebtCurrent": 0, "LongTermDebtAndCapitalLeaseObligationsCurrent": 12}, 50),  # Domino's
    ({"LongTermDebtNoncurrent": 80, "LongTermDebtCurrent": 10, "ShortTermBorrowings": 0, "CommercialPaper": 5}, 95),
    ({"LongTermDebtNoncurrent": 80, "LongTermDebtCurrent": 10, "NotesPayable": 85}, 90),  # Lowe's: all its notes
    ({"LongTermDebtNoncurrent": 80, "LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths": 4}, 80),
    ({"ShortTermBorrowings": 5}, None),  # how much is due later is not said
    ({}, None),
])  # fmt: skip
def test_debt_is_added_up_once(tags, debt):
    assert total_debt("us-gaap", tags.get).value == debt


def test_short_term_debt_that_contradicts_its_parts_gives_no_total():
    tags = {"LongTermDebtNoncurrent": 80, "DebtCurrent": 40, "LongTermDebtCurrent": 10, "ShortTermBorrowings": 5}
    assert total_debt("us-gaap", tags.get) == (None, (), "Short-term debt differs from the sum of its parts")


@pytest.mark.parametrize(("tags", "note"), [
    ({"LongTermDebt": 66, "DebtCurrent": 16}, "Whether long-term debt holds the part due within a year is not said"),  # Tesla
    ({"LongTermDebtNoncurrent": 307, "ShortTermBorrowings": 55, "LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths": 71},
     "Only the notes say how much long-term debt is due within a year"),  # Caterpillar
    ({"LongTermDebtNoncurrent": 57, "LongTermDebtCurrent": 4, "LongTermDebt": 100}, "Long-term debt is more than the sum of its parts"),  # Lyft
    ({"LongTermDebtNoncurrent": 68, "LongTermDebtCurrent": 18, "CommercialPaper": 10, "LongTermDebt": 75},
     "The part due within a year may hold the borrowings"),  # Parker-Hannifin
    ({"LongTermDebt": 41, "LongTermDebtCurrent": 15, "DebtCurrent": 15, "DebtInstrumentCarryingAmount": 56},
     "Whether long-term debt holds the part due within a year is not said"),  # Adobe
    ({"LongTermDebtNoncurrent": 80, "LongTermDebtCurrent": 10, "DebtLongtermAndShorttermCombinedAmount": 100}, "Another tag for all debt states more"),
    ({"LongTermDebtNoncurrent": 80, "LongTermDebtCurrent": 10} | {f"LongTermDebtMaturitiesRepaymentsOfPrincipal{y}": 20 for y in
      ("InNextTwelveMonths", "InYearTwo", "InYearThree", "InYearFour", "InYearFive", "AfterYearFive")}, "The maturity table adds up to more"),
    ({"LongTermDebtNoncurrent": 80, "LongTermDebtCurrent": 10, "NotesPayable": 8}, "Notes payable may be further short-term debt"),  # Con Edison
])  # fmt: skip
def test_debt_that_is_not_fully_said_gives_no_total(tags, note):
    assert total_debt("us-gaap", tags.get) == (None, (), note)


@pytest.mark.parametrize(("tags", "debt"), [
    ({"Borrowings": 95, "LongtermBorrowings": 80}, 95),
    ({"LongtermBorrowings": 80, "CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings": 15}, 95),
    ({"LongtermBorrowings": 80, "ShorttermBorrowings": 5, "CurrentPortionOfLongtermBorrowings": 10}, 95),
    ({"LongtermBorrowings": 119, "ShorttermBorrowings": 12, "CurrentPortionOfLongtermBorrowings": 12}, 131),  # one line tagged twice
    ({"Borrowings": 301, "BondsIssued": 233}, 301),  # Equinor: part of it
    ({"Borrowings": 145, "LongtermBorrowings": 147, "ShorttermBorrowings": 30}, None),  # GSK: less cash
    ({"LongtermBorrowings": 32, "CurrentPortionOfLongtermBorrowings": 60, "NoncurrentPortionOfNoncurrentBondsIssued": 927}, None),  # TSMC
    ({"LongtermBorrowings": 10, "CurrentPortionOfLongtermBorrowings": 2, "NotesAndDebenturesIssued": 310}, None),  # Telefonica
    ({"ShorttermBorrowings": 5}, None),
])  # fmt: skip
def test_ifrs_borrowings(tags, debt):
    assert total_debt("ifrs-full", tags.get).value == debt


def test_securities_without_a_term_give_no_net_debt():  # NVIDIA
    assert short_term_investments("us-gaap", {"MarketableSecuritiesCurrent": 30}.get, 100).value == 30
    assert short_term_investments("us-gaap", {}.get, 100).value == 0
    assert short_term_investments("us-gaap", {"AvailableForSaleSecuritiesDebtSecurities": 50}.get, 100).value is None
    assert short_term_investments("us-gaap", {"AvailableForSaleSecuritiesDebtSecurities": 4}.get, 100).value == 0  # too few to change the figure


DEBT = {"LongTermDebtNoncurrent": 80, "LongTermDebtCurrent": 10}


def test_net_debt_takes_off_cash_and_short_term_investments():
    held = {**DEBT, "CashAndCashEquivalentsAtCarryingValue": 40, "MarketableSecuritiesCurrent": 70}
    net = _found("net_debt", held)
    assert (net.value, net.status, net.inputs, net.period_end) == (-20, "found", ["total_debt", "cash"], "2025-12-31")
    assert (_found("total_debt", held).value, _found("total_debt", held).tag) == (90, "us-gaap:LongTermDebtNoncurrent + LongTermDebtCurrent")
    assert _found("net_debt", DEBT).value is None  # no cash stated


def test_debt_above_all_liabilities_is_no_debt():
    figure = _found("total_debt", {**DEBT, "Liabilities": 60})
    assert (figure.value, figure.status, figure.note) == (None, "implausible", "More than total liabilities")


@pytest.mark.parametrize(("interest", "value"), [(4, 4), (0.1, None), (-4, None)])  # TSMC tags the interest on its leases only
def test_interest_that_cannot_be_the_interest_on_the_debt_is_left_out(interest, value):
    assert _found("interest_expense", DEBT, {"InterestExpense": interest}).value == value


def test_interest_is_checked_against_debt_without_a_sure_total():  # TSMC: interest on its leases, bonds beside the loans
    unsure = {"LongTermDebt": 66, "DebtCurrent": 16}
    assert [_found("interest_expense", unsure, {"InterestExpense": i}).value for i in (3, 0.1)] == [3, None]
    table_too_high = {"LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths": 9000}  # Abbott 2020: more than its total assets of 500
    assert _found("interest_expense", table_too_high, {"InterestExpense": 3}).value == 3


def test_depreciation_and_amortization_are_added_where_no_total_is_tagged():  # Nucor
    parts = {"Depreciation": 11, "AmortizationOfIntangibleAssets": 2}
    figure = _found("depreciation", {}, parts)
    assert (figure.value, figure.tag) == (13, "us-gaap:Depreciation + AmortizationOfIntangibleAssets")
    assert _found("depreciation", {}, parts | {"DepreciationDepletionAndAmortization": 14}).value == 14
    assert _found("depreciation", {}, {"Depreciation": 11}).value is None


def test_a_note_on_depreciation_or_interest_adds_no_fiscal_year():  # reAlpha 2023, which changed the end of its year
    tags = {"Revenues": ("2025-01-01", "2025-12-31", 300)} | {t: ("2023-09-01", "2024-08-31", 5) for t in ("Depreciation", "InterestExpense")}
    concepts = {t: {"units": {"USD": [{"start": s, "end": e, "val": v} | FILED]}} for t, (s, e, v) in tags.items()}
    assert [f.fiscal_year for f in figures({"cik": 1, "facts": {"us-gaap": concepts}}, ["revenue"])] == [2025]


@pytest.mark.parametrize(("tags", "short"), [
    ({"LongTermDebtNoncurrent": 80, "LongTermDebtCurrent": 10, "CommercialPaper": 5}, 15),
    ({"LongTermDebtAndCapitalLeaseObligations": 80, "DebtCurrent": 15}, 15),
    ({"LongTermDebt": 90, "LongTermDebtNoncurrent": 80}, 10),
    ({"LongTermDebtNoncurrent": 80}, 0),
    ({"LongTermDebt": 90, "LongTermDebtCurrent": 10, "ShortTermBorrowings": 5, "DebtInstrumentCarryingAmount": 91}, 15),
    ({"LongTermDebt": 90}, None),  # how much of it is due within a year is not said
    ({}, None),
])  # fmt: skip
def test_short_term_debt_is_the_part_due_within_a_year(tags, short):
    assert short_term_debt("us-gaap", tags.get, total_debt("us-gaap", tags.get)).value == short


def test_ifrs_short_term_debt():
    tags = {"Borrowings": 95, "LongtermBorrowings": 80}
    assert short_term_debt("ifrs-full", tags.get, total_debt("ifrs-full", tags.get)).value == 15
    twice = {"Borrowings": 95, "ShorttermBorrowings": 12, "CurrentPortionOfLongtermBorrowings": 12}  # one line tagged twice
    assert short_term_debt("ifrs-full", twice.get, total_debt("ifrs-full", twice.get)).value == 12
    loans = {"Borrowings": 1325, "LongtermBorrowings": 31, "CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings": 175}  # Korea Electric Power
    assert short_term_debt("ifrs-full", loans.get, total_debt("ifrs-full", loans.get)).value == 175
    above = _found("short_term_debt", {**DEBT, "LiabilitiesCurrent": 9})
    assert (above.value, above.note) == (None, "More than current liabilities")
    two = {"LongTermDebtAndCapitalLeaseObligationsCurrent": 543, "LongTermDebtCurrent": 17, "LongTermDebt": 18000}  # CarMax: the larger of the two
    assert short_term_debt("us-gaap", two.get, total_debt("us-gaap", two.get)).value == 543
    figure = _found("short_term_debt", DEBT)
    assert (figure.value, figure.tag) == (10, "us-gaap:LongTermDebtNoncurrent + LongTermDebtCurrent")
