"""US dollar rates for the figures of one fiscal year, from the ECB's daily euro reference rates (`tables/usd_monthly.csv`, built by
`scripts/build_usd_rates.py`): amounts of a period at its average rate, balances at the rate of its last day, as accounting standards do.
The averages are of dollars per unit: the inverse of an average of units per dollar is lower (0.3 % for the euro in 2025).
`fx.py` holds calendar-year averages instead, which fit a year to March badly. The Taiwan dollar, which the ECB does not publish, comes from the
Federal Reserve (H.10)."""

from __future__ import annotations

import csv
from calendar import monthrange
from datetime import date, timedelta
from functools import cache
from pathlib import Path

from arp.normalise.fx import FxRate

HYPERINFLATION = {"TRY"}  # filings restate the years before in later purchasing power (Turkcell 2020 in 2023), which no rate of the time fits


@cache
def _table() -> dict[tuple[str, str], tuple[float, float]]:
    with (Path(__file__).parent / "tables" / "usd_monthly.csv").open(encoding="utf-8", newline="") as f:
        return {(r["currency"], r["month"]): (float(r["average"]), float(r["month_end"])) for r in csv.DictReader(f)
                if r["currency"] not in HYPERINFLATION}


def _source(currency: str) -> str:
    return "fed" if currency == "TWD" else "ecb"


def average_rate(currency: str, start: date, end: date) -> FxRate | None:
    """US dollars per unit of `currency`, averaged over the months that lie mostly in the period; None when one of them is not in the table."""
    months, middle = [], date(start.year, start.month, 15)
    while middle <= end:
        if middle >= start:
            months.append(f"{middle:%Y-%m}")
        middle = (middle + timedelta(days=31)).replace(day=15)
    rows = [_table().get((currency, month)) for month in months]
    if not rows or None in rows:
        return None
    return FxRate(sum(r[0] for r in rows) / len(rows), f"{_source(currency)}:{currency}->USD:average:{months[0]}..{months[-1]}")


def closing_rate(currency: str, day: date) -> FxRate | None:
    """US dollars per unit of `currency` at the month end nearest to `day`."""
    if day.day < 15:
        day = day.replace(day=1) - timedelta(days=1)
    row = _table().get((currency, f"{day:%Y-%m}"))
    return row and FxRate(row[1], f"{_source(currency)}:{currency}->USD:close:{day.year}-{day.month:02}-{monthrange(day.year, day.month)[1]}")
