"""Total debt, its short-term part and net debt from the tags of one balance sheet (spec key-figures). Filers tag debt in many ways, so the parts are added only
where the tags say what they cover; anything else gives no figure and a reason, never an estimate. Operating leases are not debt: under US
GAAP their rent is an operating cost."""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

Value = Callable[[str], float | None]  # a tag's value at the balance sheet date

_SAME = 0.05  # two statements of one amount that differ by no more than this agree
_ONE_LINE = 0.01  # one line of the balance sheet under two tags
_DISCOUNT = 0.2  # so much may the principal in the maturity table be above the carried amount (Microsoft: 16 %)

# us-gaap: debt due after one year, and all long-term debt with the part due within one
_LONG = ("LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations")
_LONG_WITH_CURRENT = ("LongTermDebt", "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities")
_DUE = ("LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent")
_BORROWED_SHORT = ("ShortTermBorrowings", "CommercialPaper")
_SHORT_TOTAL = "DebtCurrent"
# From the notes, not the balance sheet: the maturity table, the first line due within a year; and what all loans are carried at.
_MATURITIES = tuple(f"LongTermDebtMaturitiesRepaymentsOfPrincipal{when}" for when in
                    ("InNextTwelveMonths", "InYearTwo", "InYearThree", "InYearFour", "InYearFive", "AfterYearFive"))
_CARRIED = "DebtInstrumentCarryingAmount"
_NOTES = ("NotesPayableCurrent", "NotesPayable")  # commercial paper at some (Con Edison), all long-term notes at others (Lowe's)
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
_IFRS_BONDS = (  # part of the borrowings at some, a line of their own at others
    ("BondsIssued",), ("NoncurrentPortionOfNoncurrentBondsIssued", "CurrentBondsIssuedAndCurrentPortionOfNoncurrentBondsIssued"), ("NotesAndDebenturesIssued",),
    ("NoncurrentPortionOfNoncurrentNotesAndDebenturesIssued", "CurrentNotesAndDebenturesIssuedAndCurrentPortionOfNoncurrentNotesAndDebenturesIssued"),
)  # fmt: skip
_IFRS_SHORT_INVESTMENTS = ("ShorttermDepositsNotClassifiedAsCashEquivalents", "CurrentInvestments")

BALANCE_TAGS: dict[str, tuple[str, ...]] = {
    "us-gaap": (*_LONG, *_LONG_WITH_CURRENT, *_DUE, *_BORROWED_SHORT, _SHORT_TOTAL, *_MATURITIES, _CARRIED, *_NOTES, _ALL, *_SHORT_INVESTMENTS, _SECURITIES_OF_ANY_TERM),
    "ifrs-full": (_IFRS_ALL, *_IFRS_LONG, _IFRS_SHORT_TOTAL, *_IFRS_SHORT, *(t for tags in _IFRS_BONDS for t in tags), *_IFRS_SHORT_INVESTMENTS),
}


class Amount(NamedTuple):
    value: float | None
    tags: tuple[str, ...] = ()  # what it is added up from
    note: str | None = None  # why there is none


def _first(value: Value, tags: tuple[str, ...]) -> tuple[str, float] | None:
    """The first tag with a value; a zero gives way to a later tag that states more."""
    found = [(t, v) for t in tags if (v := value(t)) is not None]
    return next((f for f in found if f[1]), found[0] if found else None)


def total_debt(taxonomy: str, value: Value) -> Amount:
    return _ifrs_debt(value) if taxonomy == "ifrs-full" else _us_gaap_debt(value)


def _sum(*parts: tuple[str, float] | None) -> Amount:
    found = [p for p in parts if p]
    return Amount(sum(v for _, v in found), tuple(t for t, _ in found))


def _us_gaap_debt(value: Value) -> Amount:
    long, whole = _first(value, _LONG), _first(value, _LONG_WITH_CURRENT)
    if long and whole and whole[1] < long[1] * (1 - _SAME):
        whole = None  # Arthur J. Gallagher tags one small loan as its long-term debt
    if long and (whole is None or value(_SHORT_TOTAL) is not None or _due(value)):
        debt = _long_and_short(value, long, whole)
    elif whole:
        debt = _with_current_part(value, whole)
    else:
        debt = Amount(None) if (all_debt := value(_ALL)) is None else Amount(all_debt, (_ALL,))
    return debt if debt.value is None or (doubt := _too_low(value, debt)) is None else Amount(None, note=doubt)


def _due(value: Value) -> tuple[str, float] | None:
    """The part of long-term debt due within a year: the larger of two tags."""
    return max(((t, v) for t in _DUE if (v := value(t)) is not None), key=lambda f: f[1], default=None)


def _borrowed(value: Value) -> tuple[str, float] | None:
    """Short-term borrowings, unless they are the part due within a year tagged a second time (Intercontinental Exchange)."""
    due, borrowed = _due(value), _first(value, _BORROWED_SHORT)
    return None if _one_line(due, borrowed) else borrowed


def _one_line(due: tuple[str, float] | None, borrowed: tuple[str, float] | None) -> bool:
    return bool(due and borrowed and borrowed[1]) and abs(due[1] - borrowed[1]) <= _ONE_LINE * borrowed[1]


def _long_and_short(value: Value, long: tuple[str, float], whole: tuple[str, float] | None) -> Amount:
    """Debt due after one year plus what is due within one."""
    due, borrowed, short = _due(value), _borrowed(value), value(_SHORT_TOTAL)
    if due and borrowed and whole and long[1] + due[1] > whole[1] * (1 + _SAME):
        return Amount(None, note="The part due within a year may hold the borrowings")  # Parker-Hannifin
    if due and not borrowed and short is not None and short < due[1] * (1 - _SAME):
        short = None  # Dollar Tree states no short-term debt beside a billion due
    if short is not None:
        parts = sum(v for _, v in filter(None, (due, borrowed)))
        # some tag their whole short-term debt as borrowings (Johnson & Johnson); Chevron's total holds debt it shows as long-term
        if due and borrowed and not any(_agree(short, v) for v in (parts, borrowed[1])):
            return Amount(None, note="Short-term debt differs from the sum of its parts")
    debt = _sum(long, due, borrowed) if short is None else _sum(long, (_SHORT_TOTAL, short))
    if short is None and not due and (value(_MATURITIES[0]) or 0) > _SAME * debt.value:
        return Amount(None, note="Only the notes say how much long-term debt is due within a year")  # Caterpillar
    if whole and whole[1] > (long[1] + (due[1] if due else short or 0)) * (1 + _SAME):
        return Amount(None, note="Long-term debt is more than the sum of its parts")  # Lyft
    return debt


def _with_current_part(value: Value, whole: tuple[str, float]) -> Amount:
    """All long-term debt plus borrowings. Some leave the part due within a year out of it (Tesla, Adobe): where that part is large, the notes
    must show that it is in."""
    due, borrowed, short = _due(value), _borrowed(value), value(_SHORT_TOTAL)
    rest = (short or 0) - (borrowed[1] if borrowed else 0)
    part = max(due[1] if due else 0, value(_MATURITIES[0]) or 0, rest)
    if part > _SAME * whole[1] and not _holds(value, whole[1], part):
        return Amount(None, note="Whether long-term debt holds the part due within a year is not said")
    long = _first(value, _LONG)
    held = long and not due and _one_line((long[0], whole[1] - long[1]), borrowed)  # T-Mobile US: the borrowings are what is due within a year
    return _sum(whole, None if held else borrowed)


def _table(value: Value) -> float | None:
    """The sum of the maturity table where every line is tagged."""
    lines = [value(t) for t in _MATURITIES]
    return None if None in lines else sum(lines)


def _holds(value: Value, whole: float, part: float) -> bool:
    """Whether the notes' total of all long-term debt is nearer to `whole` than to `whole` and `part`."""
    totals = [t for t in (_table(value), value(_CARRIED)) if t]
    return bool(totals) and all(_agree(whole, t) and abs(whole - t) < abs(whole + part - t) for t in totals)


def _too_low(value: Value, debt: Amount) -> str | None:
    if (value(_ALL) or 0) > debt.value * (1 + _SAME):
        return "Another tag for all debt states more"
    if (_table(value) or 0) > debt.value * (1 + _DISCOUNT):
        return "The maturity table adds up to more"
    short_known = value(_SHORT_TOTAL) is not None or _first(value, _BORROWED_SHORT)
    notes, due = _first(value, _NOTES), _due(value)
    if not short_known and notes and _SAME * debt.value < notes[1] < debt.value / 2 and not (due and _agree(notes[1], due[1])):
        return "Notes payable may be further short-term debt"  # Con Edison
    return None


def _ifrs_debt(value: Value) -> Amount:
    parts = _ifrs_parts(value)
    debt = parts if (borrowings := value(_IFRS_ALL)) is None else Amount(borrowings, (_IFRS_ALL,))
    if debt.value is None:
        return debt
    if (parts.value or 0) > debt.value * (1 + _SAME):
        return Amount(None, note="Long-term and short-term borrowings add up to more")  # GSK, Diageo
    if any(sum(value(t) or 0 for t in tags) > debt.value for tags in _IFRS_BONDS):
        return Amount(None, note="Bonds are stated beside the borrowings")  # TSMC, Telefonica
    return debt


def _ifrs_parts(value: Value) -> Amount:
    long, short = _first(value, _IFRS_LONG), value(_IFRS_SHORT_TOTAL)
    if not long:
        return Amount(None)
    if short is not None:
        return _sum(long, (_IFRS_SHORT_TOTAL, short))
    borrowed, due = ((t, v) if (v := value(t)) is not None else None for t in _IFRS_SHORT)
    return _sum(long, borrowed, None if _one_line(due, borrowed) else due)


def short_term_debt(taxonomy: str, value: Value, debt: Amount) -> Amount:
    """The part of `debt` due within a year: what is left without the long-term part, else what is tagged as short-term."""
    ifrs = taxonomy == "ifrs-full"
    if debt.value is None:
        return Amount(None)
    if ifrs and (short := value(_IFRS_SHORT_TOTAL)) is not None:
        return Amount(short, (_IFRS_SHORT_TOTAL,))  # Korea Electric Power tags only its loans as long-term, not its bonds
    if long := _first(value, _IFRS_LONG if ifrs else _LONG):
        short = debt.value - long[1]
        return Amount(short, tuple(dict.fromkeys((*debt.tags, long[0])))) if short >= 0 else Amount(None, note="Long-term debt is more than total debt")
    if not ifrs and (short := value(_SHORT_TOTAL)) is not None:
        return Amount(short, (_SHORT_TOTAL,))
    due, borrowed = _first(value, _IFRS_SHORT[1:]) if ifrs else _due(value), _first(value, _IFRS_SHORT[:1] if ifrs else _BORROWED_SHORT)
    return _sum(due, None if _one_line(due, borrowed) else borrowed) if due else Amount(None)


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
