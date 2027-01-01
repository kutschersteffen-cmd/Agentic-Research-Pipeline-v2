"""The amounts of a screen, in millions of their currency (spec nine-medium-ux-findings AC-67 to AC-70); the frontend's fieldValue.test.ts holds the same examples."""

from __future__ import annotations

import pytest

from arp.core.amounts import amount_text, currency_of, needs_country


@pytest.mark.parametrize(
    ("value", "unit", "read", "country", "text"),
    [
        (30734, "$ In millions", "USD", None, "30,734 USD m"),  # AC-67
        (257, "$ millions", None, "US", "257 USD m"),  # AC-68
        (257, "$ millions", None, "United States", "257 USD m"),
        (257, "$ millions", None, "CA", "257 $ m"),  # AC-69
        (257, "$ millions", None, None, "257 $ m"),
        (257, "$ millions", "CAD", "US", "257 CAD m"),  # the read currency beats the country
        (8.5, "€ billion", None, None, "8,500 EUR m"),
        (3, "EUR m", "USD", None, "3 EUR m"),  # a currency in the unit wins
        (30734, "in millions", "USD", None, "30,734 USD m"),
        (30734, "in millions", None, "US", None),  # AC-70: nothing names a currency
        (30734, "€ million; %", "EUR", None, None),  # a unit that names more than an amount
        (30734, "%", "USD", "US", None),
        (30734, "tCO2e", "USD", "US", None),
        ("n/a", "$ millions", "USD", None, None),
        (True, "$ millions", "USD", None, None),
        (0.01, "€ million", None, None, None),  # too small to read in millions
    ],
)
def test_an_amount_reads_in_millions_with_its_currency(value, unit, read, country, text):
    assert amount_text(value, unit, currency_of(unit, read, country)) == text


def test_only_a_bare_dollar_without_a_read_currency_needs_the_country():
    assert needs_country("$ millions", None) and needs_country("$ millions", "")
    assert not needs_country("$ millions", "USD")
    assert not needs_country("€ million", None)
    assert not needs_country("%", None)
