import csv
import re
from datetime import date
from pathlib import Path

import pytest

from arp.normalise import fx, usd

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
    assert len(keys) == len(set(keys)) == 119  # seventeen currencies, 2019 to 2025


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


def test_a_fiscal_year_takes_the_rates_of_its_own_months():
    got = usd.average_rate("JPY", date(2025, 4, 1), date(2026, 3, 31))
    assert got.ref == "ecb:JPY->USD:average:2025-04..2026-03" and got.rate == pytest.approx(1 / 150.7, rel=0.01)
    assert usd.average_rate("CAD", date(2024, 1, 1), date(2024, 12, 31)).rate == pytest.approx(fx.rate("CAD", "USD", 2024).rate, rel=0.001)


@pytest.mark.parametrize(("day", "month_end"), [(date(2024, 12, 29), "2024-12-31"), (date(2025, 1, 3), "2024-12-31"), (date(2024, 2, 29), "2024-02-29")])
def test_a_balance_takes_the_rate_of_the_nearest_month_end(day, month_end):
    assert usd.closing_rate("CHF", day).ref == f"ecb:CHF->USD:close:{month_end}"


def test_the_average_is_of_dollars_per_euro():  # as the Federal Reserve publishes it: 1.1306 for 2025; the inverse of the average of euros per dollar is 1.1271
    assert usd.average_rate("EUR", date(2025, 1, 1), date(2025, 12, 31)).rate == pytest.approx(fx.rate("EUR", "USD", 2025).rate, rel=0.001)


def test_a_month_the_table_does_not_have_gives_no_rate():
    assert usd.average_rate("CAD", date(2018, 6, 1), date(2019, 5, 31)) is None and usd.closing_rate("CLP", date(2024, 12, 31)) is None


def test_lira_amounts_restated_for_inflation_have_no_rate():  # Turkcell's revenue of 2020 is 2.4 times as high in its report for 2022
    assert usd.average_rate("TRY", date(2020, 1, 1), date(2020, 12, 31)) is None and usd.closing_rate("TRY", date(2020, 12, 31)) is None


def test_the_taiwan_dollar_comes_from_the_federal_reserve():
    got = usd.closing_rate("TWD", date(2024, 12, 31))
    assert got.ref == "fed:TWD->USD:close:2024-12-31" and got.rate == pytest.approx(1 / 32.8, rel=0.01)
