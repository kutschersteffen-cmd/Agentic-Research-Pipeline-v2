"""An amount as a screen shows it (spec nine-medium-ux-findings, slice 6): in millions of its currency, `8.5 € billion` as `8,500 EUR m`.
The frontend's `valueLabel` (`lib/fieldValue.ts`) does the same; the two have to agree, and their tests share the examples."""

from __future__ import annotations

import math
import re
from decimal import Decimal

from arp.core.regions import country_code

CURRENCIES = {"€": "EUR", "eur": "EUR", "euro": "EUR", "us$": "USD", "usd": "USD", "£": "GBP", "gbp": "GBP", "chf": "CHF", "cad": "CAD", "aud": "AUD",
              "sek": "SEK", "nok": "NOK", "dkk": "DKK"}
BARE_DOLLAR = "$"  # USD, CAD or AUD: the unit alone does not say
MILLIONS = {"thousand": 0.001, "thousands": 0.001, "k": 0.001, "m": 1, "mn": 1, "mio": 1, "million": 1, "millions": 1, "bn": 1000, "billion": 1000, "billions": 1000}


def _either(words: object) -> str:
    return "|".join(re.escape(w) for w in words)


_CURRENCY, _SCALE = _either([*CURRENCIES, BARE_DOLLAR]), _either(MILLIONS)
# currency then scale, scale then currency, or a scale alone ("in millions")
_UNIT = re.compile(rf"^(?:in )?(?:(?P<c1>{_CURRENCY}) ?(?:in )?(?P<s1>{_SCALE})|(?P<s2>{_SCALE}) (?P<c2>{_CURRENCY})|(?P<s3>{_SCALE}))$")


def _parts(unit: str | None) -> tuple[str | None, float] | None:
    """The currency word and the number of millions one of the unit is, for a unit that is only an amount; None for any other unit."""
    m = _UNIT.match((unit or "").strip().lower())
    if not m:
        return None
    return m["c1"] or m["c2"], MILLIONS[m["s1"] or m["s2"] or m["s3"]]


def currency_of(unit: str | None, read: str | None, country: str | None) -> str | None:
    """The currency of an amount: the one in its unit, else the one the extraction read (`read`, the canonical unit), else USD for a bare `$`
    of a company in the United States. A bare `$` of another country stays `$`, as it can be Canadian or Australian dollars. None for a unit that
    is no amount, or an amount with no currency at all ("in millions")."""
    parts = _parts(unit)
    if parts is None:
        return None
    word = parts[0]
    if word and word != BARE_DOLLAR:
        return CURRENCIES[word]
    if named := CURRENCIES.get((read or "").strip().lower()):
        return named
    if word != BARE_DOLLAR:
        return None
    return "USD" if country_code(country) == "US" else BARE_DOLLAR


def needs_country(unit: str | None, read: str | None) -> bool:
    """Whether the country of the company decides the currency of this amount: a bare `$` that no read currency explains."""
    parts = _parts(unit)
    return parts is not None and parts[0] == BARE_DOLLAR and (read or "").strip().lower() not in CURRENCIES


def _grouped(x: float) -> str:
    whole, _, rest = format(Decimal(f"{x:.12g}"), "f").partition(".")
    sign, digits = ("-", whole[1:]) if whole.startswith("-") else ("", whole)
    return f"{sign}{int(digits):,}{'.' + rest if rest else ''}"


def amount_text(value: object, unit: str | None, currency: str | None) -> str | None:
    """`30,734 USD m`, a bare dollar `257 $ m`; None for a value that is no number, a unit that is no amount, an amount without a currency, and an
    amount too small to read in millions."""
    parts = _parts(unit)
    if parts is None or currency is None or isinstance(value, bool):
        return None
    try:
        number = float(str(value).replace(",", ""))
    except ValueError:
        return None
    millions = number * parts[1]
    if not math.isfinite(number) or (millions != 0 and abs(millions) < 0.1):
        return None
    return f"{_grouped(millions)} {currency} m"
