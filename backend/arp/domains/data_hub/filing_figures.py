"""The figures a valuation starts from (`CompanyFigures`), worked out from one fiscal year of a company's SEC company facts.

An input the filing does not state safely is named in `missing` and never estimated; without all required ones there are no figures.
Everything that is a judgement (a fallback, a rate from one year, two statements that differ) is said in `notes`.
Banks and insurers state no current assets, so they come back without figures, which is right: this method does not fit them.

For a research folder these figures count, not the stored ones of `valuation_figures`: the stored ones lack debt and pre-tax income, which
a company value needs. When they hold both, this module goes."""

from __future__ import annotations

from datetime import date
from typing import NamedTuple

from pydantic import BaseModel

from arp.core.valuation.request import CompanyFigures
from arp.ingestion.xbrl import CAPEX_TAGS, XbrlFactSource
from arp.ingestion.xbrl_models import XbrlFact
from arp.ingestion.xbrl_revenue import annual_revenue

_MILLION = 1e6
_HIGHEST_TAX_RATE_PCT = 50  # above it a one-off tax charge or a very small profit sets the rate, not the tax system
_SAME_YEAR_END_DAYS = 7
_IMMATERIAL = 0.05

_PRE_TAX = (
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
)
_INTEREST = ("InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt")
_DEPRECIATION_AND_AMORTIZATION = ("DepreciationDepletionAndAmortization", "DepreciationAmortizationAndAccretionNet", "DepreciationAndAmortization")
_CASH = "CashAndCashEquivalentsAtCarryingValue"
_CASH_AND_SHORT_TERM_INVESTMENTS = "CashCashEquivalentsAndShortTermInvestments"
_CASH_WITH_RESTRICTED = "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
_SHORT_TERM_INVESTMENTS = (
    "ShortTermInvestments", "MarketableSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
    "DebtSecuritiesAvailableForSaleExcludingAccruedInterestCurrent", "OtherShortTermInvestments",
)  # fmt: skip
_SECURITIES_OF_ANY_TERM = "AvailableForSaleSecuritiesDebtSecurities"
_LONG_TERM_SECURITIES = ("MarketableSecuritiesNoncurrent", "AvailableForSaleSecuritiesDebtSecuritiesNoncurrent")
_DEBT_DUE_WITHIN_A_YEAR = (
    "LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent", "LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths",
)  # fmt: skip
_DEBT_WITH_LEASES = "LongTermDebtAndCapitalLeaseObligations"
_LOANS_TO_CUSTOMERS = "NotesAndLoansReceivableNetNoncurrent"


class FilingFigures(BaseModel):
    fiscal_year: int
    period_end: str | None = None
    figures: CompanyFigures | None = None  # in millions of US dollars
    missing: list[str] = []
    notes: list[str] = []
    facts: list[XbrlFact] = []  # every tagged value the figures rest on


class _Cash(NamedTuple):
    cash: float
    investments: float


class _Year:
    """One fiscal year's facts; remembers which of them were used and what a reader has to know about them."""

    def __init__(self, facts_json: dict, period_end: str, fiscal_year: int) -> None:
        self._facts_json, self._fiscal_year = _at_year_end(facts_json, period_end), fiscal_year
        self.notes: list[str] = []
        self.used: dict[str, XbrlFact] = {}

    def value(self, *tags: str) -> float | None:
        """The first tag with a value that is not a mere detail: McDonald's first depreciation tag holds only a part."""
        found = {t: f for t in tags if (f := XbrlFactSource.fact_for_tags(self._facts_json, [t], fiscal_year=self._fiscal_year))}
        largest = max((abs(f.value) for f in found.values()), default=0)
        tag = next((t for t, f in found.items() if abs(f.value) * 2 >= largest), None)
        if tag is None:
            return None
        self.used[tag] = found[tag]
        return found[tag].value


def filing_figures(facts_json: dict, fiscal_year: int) -> FilingFigures:
    """The valuation figures of the fiscal year that ends in `fiscal_year`, from the company's 10-K."""
    revenue = annual_revenue(facts_json, fiscal_year)
    if revenue is None or revenue.period_end is None or revenue.value <= 0:
        return FilingFigures(fiscal_year=fiscal_year, missing=["revenue"])
    year = _Year(facts_json, revenue.period_end, fiscal_year)
    year.used[revenue.tag] = revenue
    if loans := year.value(_LOANS_TO_CUSTOMERS):
        year.notes.append(f"The company lends to customers ({loans / _MILLION:,.0f} long-term): part of its debt belongs to that business.")
    cash, short_debt = _cash(year), _short_term_debt(year)
    depreciation = _depreciation(year)
    required = {
        "other_cost": _other_cost(year, revenue.value, depreciation),
        "depreciation": depreciation,
        "capex": year.value(*CAPEX_TAGS),
        "working_capital": _working_capital(year, cash, short_debt),
        "tax_rate_pct": _tax_rate_pct(year),
    }
    optional = {"net_debt": _net_debt(year, cash, short_debt), "shares": _shares(year)}
    missing = [name for name, value in (required | optional).items() if value is None]
    figures = None
    if not any(name in missing for name in required):
        amounts = {n: v / _MILLION for n, v in (required | optional).items() if v is not None and n != "tax_rate_pct"}
        figures = CompanyFigures(unit="USD m", revenue=revenue.value / _MILLION, tax_rate_pct=required["tax_rate_pct"], **amounts)
    return FilingFigures(fiscal_year=fiscal_year, period_end=revenue.period_end, figures=figures, missing=missing, notes=year.notes,
                         facts=list(year.used.values()))


def _at_year_end(facts_json: dict, period_end: str) -> dict:
    """The us-gaap facts that end with the fiscal year: a 10-K also states balances of other days, such as an acquisition's."""
    last = date.fromisoformat(period_end)
    def fits(row: dict) -> bool:
        return bool(row.get("end")) and abs((date.fromisoformat(row["end"]) - last).days) <= _SAME_YEAR_END_DAYS

    return {"facts": {"us-gaap": {
        tag: {"units": {unit: kept for unit, rows in concept.get("units", {}).items() if (kept := [r for r in rows if fits(r)])}}
        for tag, concept in facts_json.get("facts", {}).get("us-gaap", {}).items()
    }}}  # fmt: skip


def _pre_tax_income(year: _Year) -> float | None:
    if (stated := year.value(*_PRE_TAX)) is not None:
        return stated
    net, tax = year.value("ProfitLoss", "NetIncomeLoss"), year.value("IncomeTaxExpenseBenefit")
    if net is None or tax is None:
        return None
    year.notes.append("Income before tax is net income plus income tax; the filing tags no total.")
    return net + tax


def _tax_rate_pct(year: _Year) -> float | None:
    tax, income = year.value("IncomeTaxExpenseBenefit"), _pre_tax_income(year)
    if tax is None or income is None:
        return None
    if income <= 0:
        year.notes.append("No tax rate: the company made a loss before tax.")
        return None
    rate = tax / income * 100
    if not 0 <= rate <= _HIGHEST_TAX_RATE_PCT:
        year.notes.append(f"No tax rate: {rate:.0f} pct of income before tax is a one-off, not a rate to forecast with.")
        return None
    return rate


def _operating_income(year: _Year) -> float | None:
    if (stated := year.value("OperatingIncomeLoss")) is not None:
        return stated
    income, interest = _pre_tax_income(year), year.value(*_INTEREST)
    if income is None or interest is None:
        return None
    year.notes.append("Operating income is income before tax plus interest expense, so it contains other income; the filing tags no total.")
    return income + interest


def _depreciation(year: _Year) -> float | None:
    if (total := year.value(*_DEPRECIATION_AND_AMORTIZATION)) is not None:
        return total
    depreciation = year.value("Depreciation")
    return None if depreciation is None else depreciation + (year.value("AmortizationOfIntangibleAssets") or 0)


def _other_cost(year: _Year, revenue: float, depreciation: float | None) -> float | None:
    income = _operating_income(year)
    if income is None or depreciation is None:
        return None
    cost = revenue - income - depreciation
    return cost if cost >= 0 else None


def _cash(year: _Year) -> _Cash | None:
    cash = year.value(_CASH)
    if cash is None and (both := year.value(_CASH_AND_SHORT_TERM_INVESTMENTS)) is not None:
        return _Cash(both, 0)
    if cash is None and (cash := year.value(_CASH_WITH_RESTRICTED)) is not None:
        year.notes.append("Cash contains restricted cash; the filing tags no other total.")
    investments = _short_term_investments(year)
    return None if cash is None or investments is None else _Cash(cash, investments)


def _short_term_investments(year: _Year) -> float | None:
    """Zero when none are tagged; None when the filing holds securities but does not tag how many are short-term (NVIDIA)."""
    if (stated := year.value(*_SHORT_TERM_INVESTMENTS)) is not None:
        return stated
    held, current_assets = year.value(_SECURITIES_OF_ANY_TERM), year.value("AssetsCurrent")
    if held and current_assets and held > _IMMATERIAL * current_assets:
        year.notes.append(f"Securities of {held / _MILLION:,.0f} are held, but the filing does not tag how many are short-term.")
        return None
    return 0


def _short_term_debt(year: _Year) -> float | None:
    """Zero when none is tagged; None when the total contradicts its parts (Chevron tags debt it shows as long-term in the total)."""
    borrowings, due, total = year.value("ShortTermBorrowings", "CommercialPaper"), year.value(*_DEBT_DUE_WITHIN_A_YEAR), year.value("DebtCurrent")
    parts = (borrowings or 0) + (due or 0)
    if total is None:
        if due is None:
            year.notes.append("No long-term debt due within a year is tagged; it counts as zero.")
        return parts
    # some tag their whole short-term debt as borrowings (Johnson & Johnson)
    if borrowings is None or due is None or any(abs(total - v) <= _IMMATERIAL * total for v in (parts, borrowings)):
        return total
    year.notes.append(f"Short-term debt is {total / _MILLION:,.0f} as a total and {parts / _MILLION:,.0f} as the sum of its parts.")
    return None


def _working_capital(year: _Year, cash: _Cash | None, short_debt: float | None) -> float | None:
    assets, liabilities = year.value("AssetsCurrent"), year.value("LiabilitiesCurrent")
    if assets is None or liabilities is None or cash is None or short_debt is None:
        return None
    return (assets - cash.cash - cash.investments) - (liabilities - short_debt)


def _net_debt(year: _Year, cash: _Cash | None, short_debt: float | None) -> float | None:
    """Operating leases stay out: under US GAAP their rent is an operating cost, so the cash flows already carry them."""
    long_debt = year.value("LongTermDebtNoncurrent")
    leases = 0.0
    if long_debt is None:
        long_debt = year.value(_DEBT_WITH_LEASES)
    else:
        leases = year.value("FinanceLeaseLiability") or 0
    if long_debt is None or cash is None or short_debt is None:
        return None
    if held := year.value(*_LONG_TERM_SECURITIES):
        year.notes.append(f"Long-term securities of {held / _MILLION:,.0f} are not taken off the debt.")
    return long_debt + short_debt + leases - cash.cash - cash.investments


def _shares(year: _Year) -> float | None:
    """Diluted average shares (basic ones when a company tags no others), only when they agree with earnings per share: McDonald's states them in millions."""
    shares = year.value("WeightedAverageNumberOfDilutedSharesOutstanding", "WeightedAverageNumberOfSharesOutstandingBasic")
    earnings_per_share, income = year.value("EarningsPerShareDiluted"), year.value("NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic")
    if not shares or not earnings_per_share or not income:
        return None
    if not 0.8 < earnings_per_share * shares / income < 1.25:
        year.notes.append("No share count: earnings per share times shares is not the net income.")
        return None
    return shares
