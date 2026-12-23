"""Annual-average FX rates of the ECB, crossed through EUR.

``tables/fx_v2.csv`` holds ``units_per_eur`` (units of the currency per one euro): the ECB's annual averages of its
euro reference rates, series ``EXR.A.<currency>.EUR.SP00.A``. An annual average is the mean of the year's daily
reference rates, and the table was built that way from the ECB's daily file (``eurofxref-hist.csv``).

``tables/fx_v1.csv`` (Federal Reserve G.5A, ``usd_per_unit``) is no longer read. It stays so a stored
``fx_v1:...`` reference can still be looked up.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from functools import cache
from pathlib import Path

FX_TABLE = "fx_v2"
FX_POLICY = "annual_average_of_period_end_year"


@dataclass(frozen=True)
class FxRate:
    rate: float
    ref: str


@cache
def _units_per_eur() -> dict[tuple[str, int], float]:
    path = Path(__file__).parent / "tables" / f"{FX_TABLE}.csv"
    with open(path, encoding="utf8", newline="") as f:
        return {(r["currency"], int(r["year"])): float(r["units_per_eur"]) for r in csv.DictReader(f)}


def rate(from_ccy: str, to_ccy: str, year: int) -> FxRate | None:
    table = _units_per_eur()
    src = 1.0 if from_ccy == "EUR" else table.get((from_ccy, year))
    dst = 1.0 if to_ccy == "EUR" else table.get((to_ccy, year))
    if src is None or dst is None:
        return None
    return FxRate(dst / src, f"{FX_TABLE}:{from_ccy}->{to_ccy}:{year}")


def convert_amount(value: float, from_ccy: str, to_ccy: str, year: int) -> tuple[float | None, FxRate | None]:
    fx = rate(from_ccy, to_ccy, year)
    return (None, None) if fx is None else (value * fx.rate, fx)
