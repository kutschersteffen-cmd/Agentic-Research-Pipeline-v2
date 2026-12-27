"""Rebuilds `arp/normalise/tables/usd_monthly.csv` from the ECB's daily euro reference rates, and the Taiwan dollar from the
Federal Reserve: US dollars per unit of each currency, the average of the month's days and its last day. Run it when `arp db companies load-sec` says that a period has no exchange rate yet.

    python scripts/build_usd_rates.py
"""

from __future__ import annotations

import csv
import io
import zipfile
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import httpx

URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip"
TABLE = Path(__file__).parent.parent / "arp" / "normalise" / "tables" / "usd_monthly.csv"
TAIWAN = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DEXTAUS&cosd=2019-01-01"
FIRST = "2019-01"


def monthly(daily: str, taiwan: str) -> list[tuple[str, str, str, str]]:
    """Currency, month, average and last rate, for whole months only."""
    days = sorted(csv.DictReader(io.StringIO(daily)), key=lambda r: r["Date"])
    running = (date.fromisoformat(days[-1]["Date"]) + timedelta(days=4)).isoformat()[:7]  # the last whole month ends on a weekend at most
    rates: dict[tuple[str, str], list[float]] = defaultdict(list)
    for day in days:
        month = day["Date"][:7]
        if FIRST <= month < running:
            usd = float(day["USD"])
            for currency, per_eur in day.items():
                if currency and currency not in ("Date", "USD") and per_eur not in ("N/A", ""):
                    rates[currency, month].append(usd / float(per_eur))
            rates["EUR", month].append(usd)
    for day, rate in list(csv.reader(io.StringIO(taiwan)))[1:]:
        if day[:7] < running and rate not in ("", "."):
            rates["TWD", day[:7]].append(1 / float(rate))
    return [(currency, month, f"{sum(r) / len(r):.8g}", f"{r[-1]:.8g}") for (currency, month), r in sorted(rates.items())]


def main() -> None:
    with zipfile.ZipFile(io.BytesIO(httpx.get(URL, timeout=60).raise_for_status().content)) as z:
        rows = monthly(z.read("eurofxref-hist.csv").decode(), httpx.get(TAIWAN, timeout=60).raise_for_status().text)
    with TABLE.open("w", newline="", encoding="utf-8") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(("currency", "month", "average", "month_end"))
        out.writerows(rows)
    print(f"{len(rows)} rows up to {max(r[1] for r in rows)}")


if __name__ == "__main__":
    main()
