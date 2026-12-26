import csv
import re
from pathlib import Path

import pytest

from arp.normalise import fx

CSV = Path(__file__).parent.parent / "arp" / "normalise" / "tables" / "fx_v2.csv"
with open(CSV, encoding="utf8", newline="") as _f:
    ROWS = list(csv.DictReader(_f))


@pytest.mark.parametrize("row", ROWS, ids=lambda r: f"{r['currency']}{r['year']}")
def test_every_fx_row(row):
    assert re.fullmatch("[A-Z]{3}", row["currency"])
    assert 2019 <= int(row["year"]) <= 2025
    assert float(row["units_per_eur"]) > 0
    assert row["source"] == f"EXR.A.{row['currency']}.EUR.SP00.A"
    got = fx.rate("EUR", row["currency"], int(row["year"]))
    assert got.rate == float(row["units_per_eur"])
    assert got.ref == f"fx_v2:EUR->{row['currency']}:{row['year']}"


def test_no_duplicate_rows():
    keys = [(r["currency"], r["year"]) for r in ROWS]
    assert len(keys) == len(set(keys)) == 112  # sixteen currencies, 2019 to 2025


def test_the_rates_agree_with_the_federal_reserve_table():
    """Two central banks average nearly the same market: a wrong column or an inverted rate would be far off."""
    with open(CSV.parent / "fx_v1.csv", encoding="utf8", newline="") as f:
        for r in csv.DictReader(f):
            assert fx.rate(r["currency"], "USD", int(r["year"])).rate == pytest.approx(float(r["usd_per_unit"]), rel=0.01)


def test_cross_rate_via_eur(monkeypatch):
    monkeypatch.setattr(fx, "_units_per_eur", lambda: {("USD", 2024): 1.08, ("GBP", 2024): 0.85})
    assert fx.rate("GBP", "USD", 2024).rate == 1.08 / 0.85
    assert fx.rate("USD", "EUR", 2024).rate == 1 / 1.08
    assert fx.convert_amount(100.0, "EUR", "USD", 2024)[0] == pytest.approx(108.0)


def test_missing_rate_is_none(monkeypatch):
    monkeypatch.setattr(fx, "_units_per_eur", lambda: {("USD", 2024): 1.08})
    assert fx.rate("EUR", "GBP", 2024) is None
    assert fx.rate("EUR", "USD", 1999) is None
    assert fx.convert_amount(1.0, "EUR", "GBP", 2024) == (None, None)
