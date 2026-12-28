"""Total debt and net debt from the tags of one balance sheet (spec key-figures). Filers tag debt in many ways, so the parts are added only
where the tags say what they cover; anything else gives no figure and a reason, never an estimate. Operating leases are not debt: under US
GAAP their rent is an operating cost."""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

Value = Callable[[str], float | None]  # a tag's value at the balance sheet date

_SAME = 0.05  # two statements of one amount that differ by no more than this agree

# us-gaap: debt due after one year, and all long-term debt with the part due within one
_LONG = ("LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations")
_LONG_WITH_CURRENT = ("LongTermDebt", "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities")
_DUE = ("LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent")
_BORROWED_SHORT = ("ShortTermBorrowings", "CommercialPaper")
_SHORT_TOTAL = "DebtCurrent"
_ALL = "DebtLongtermAndShorttermCombinedAmount"
_SHORT_INVESTMENTS = (
    "ShortTermInvestments", "MarketableSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
    "DebtSecuritiesAvailableForSaleExcludingAccruedInterestCurrent", "OtherShortTermInvestments",
)  # fmt: skip
_SECURITIES_OF_ANY_TERM = "AvailableForSaleSecuritiesDebtSecurities"

_IFRS_ALL = "Borrowings"
_IFRS_LONG = ("LongtermBorrowings", "NoncurrentPortionOfNoncurrentBorrowings")
_IFRS_SHORT_TOTAL = "CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings"
_IFRS_SHORT = ("ShorttermBorrowings", "CurrentPortionOfLongtermBorrowings")
_IFRS_SHORT_INVESTMENTS = ("ShorttermDepositsNotClassifiedAsCashEquivalents", "CurrentInvestments")

BALANCE_TAGS: dict[str, tuple[str, ...]] = {
    "us-gaap": (*_LONG, *_LONG_WITH_CURRENT, *_DUE, *_BORROWED_SHORT, _SHORT_TOTAL, _ALL, *_SHORT_INVESTMENTS, _SECURITIES_OF_ANY_TERM),
    "ifrs-full": (_IFRS_ALL, *_IFRS_LONG, _IFRS_SHORT_TOTAL, *_IFRS_SHORT, *_IFRS_SHORT_INVESTMENTS),
}


class Amount(NamedTuple):
    value: float | None
    tags: tuple[str, ...] = ()  # what it is added up from
    note: str | None = None  # why there is none


def _first(value: Value, tags: tuple[str, ...]) -> tuple[str, float] | None:
    return next(((t, v) for t in tags if (v := value(t)) is not None), None)


def total_debt(taxonomy: str, value: Value) -> Amount:
    return _ifrs_debt(value) if taxonomy == "ifrs-full" else _us_gaap_debt(value)


def _sum(*parts: tuple[str, float] | None) -> Amount:
    found = [p for p in parts if p]
    return Amount(sum(v for _, v in found), tuple(t for t, _ in found))


def _us_gaap_debt(value: Value) -> Amount:
    long, due, borrowed = _first(value, _LONG), _first(value, _DUE), _first(value, _BORROWED_SHORT)
    whole, short = _first(value, _LONG_WITH_CURRENT), value(_SHORT_TOTAL)
    if long and short is not None:
        parts = sum(v for _, v in filter(None, (due, borrowed)))
        # some tag their whole short-term debt as borrowings (Johnson & Johnson); Chevron's total holds debt it shows as long-term
        if due and borrowed and not any(_agree(short, v) for v in (parts, borrowed[1])):
            return Amount(None, note="Short-term debt differs from the sum of its parts")
        return _sum(long, (_SHORT_TOTAL, short))
    if long and (due or not whole):
        return _sum(long, due, borrowed)
    if whole:
        return _sum(whole, borrowed)
    return Amount(None) if (all_debt := value(_ALL)) is None else Amount(all_debt, (_ALL,))


def _ifrs_debt(value: Value) -> Amount:
    if (borrowings := value(_IFRS_ALL)) is not None:
        return Amount(borrowings, (_IFRS_ALL,))
    long, short = _first(value, _IFRS_LONG), value(_IFRS_SHORT_TOTAL)
    if not long:
        return Amount(None)
    if short is not None:
        return _sum(long, (_IFRS_SHORT_TOTAL, short))
    return _sum(long, *((t, v) for t in _IFRS_SHORT if (v := value(t)) is not None))


def short_term_investments(taxonomy: str, value: Value, current_assets: float | None) -> Amount:
    """Zero when the filing tags none; no figure when it holds securities without a tag for how many are short-term (NVIDIA)."""
    if stated := _first(value, _SHORT_INVESTMENTS if taxonomy == "us-gaap" else _IFRS_SHORT_INVESTMENTS):
        return _sum(stated)
    held = value(_SECURITIES_OF_ANY_TERM) if taxonomy == "us-gaap" else None
    if held and current_assets and held > _SAME * current_assets:
        return Amount(None, note="The filing does not tag how many of its securities are short-term")
    return Amount(0.0)


def _agree(a: float, b: float) -> bool:
    return abs(a - b) <= _SAME * abs(a)
