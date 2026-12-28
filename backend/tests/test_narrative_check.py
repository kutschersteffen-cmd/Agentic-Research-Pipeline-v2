"""The narrative check: which numbers a narrative states that the artifact does not hold."""
from __future__ import annotations

import pytest

from arp.agent.narrative_check import unverified_numbers


@pytest.mark.parametrize("narrative, payload, expected", [
    ("Financed emissions total 2,050 tCO2e across 1,987 holdings.", {"tco2e": 1234.5, "holdings": 40}, [2050.0, 1987.0]),
    ("Total 2,050 tCO2e.", {"tco2e": 2050}, []),
    ("Emissions fell 12% from 2019-2023.", {"change_pct": 12}, []),  # a range, not -2023
    ("CO2e and tCO2e fell by 5.", {"x": 5}, []),  # the 2 in CO2e is part of a name
    ("By 2030 and 2050 the plan holds.", {}, []),  # plain years
    ("Exposure is 3.1 billion EUR.", {"exposure_eur_m": 3.1}, [3.1e9]),  # a scale word is not the same as the bare number
    ("Exposure is 3.1 billion EUR.", {"exposure_eur": 3.1e9}, []),
    ("Revenue was 1,234 million EUR.", {"revenue_eur_m": 1234}, []),  # a key that stores millions
    ("Revenue was 1.2 billion EUR.", {"rows": [{"revenue_eur_m": 1200}]}, []),
    ("It fell -5.5 points.", {"d": -5.5}, []),
    ("21 von 65 Abstimmungen (43,75 %) gegen das Management.", {"a": 21, "b": 65, "against_management_pct": 43.75}, []),  # a German decimal
    ("Es waren 43,75 % und 1,5 Punkte.", {"a": 43.75}, [1.5]),
    ("Am 14.05.2026 stimmten wir ab.", {"d": "2026-05-14"}, []),  # S2-08: a German date is not 14.05 and 2026
    ("Es waren 1.234 Punkte.", {"points": 1234}, []),  # a German thousands point
    ("Es waren 1.234 Punkte.", {"points": 99}, [1.234]),
    ("Es waren -1.234 Punkte.", {"points": -1234}, []),
    ("SAP holds about 11.8% of it.", {"weight_pct": 11.765}, []),  # stated at one decimal
    ("SAP holds about 11.9% of it.", {"weight_pct": 11.765}, [11.9]),
    ("Financials hold 17.7 %.", {"value": 17.65233461888662}, []),  # 17.65 alone would round to 17.6
    ("SAP hält 11,7651 % und RWE 0,305 %.", {"sap": 11.7651, "rwe": 0.305}, []),  # German decimals of any length
    ("Es waren 11,7651 und 0,305.", {}, [11.7651, 0.305]),
    ("Es waren 1,234 Punkte.", {"points": 1.234}, []),
    ("RWE meldet 51.891.063 t und 1.234.567,89 EUR.", {"t": 51891063, "eur": 1234567.89}, []),
    ("RWE meldet 51.891.064 t.", {"t": 51891063}, [51891064.0]),
    ("Der Umsatz lag bei 3,1 Mrd. EUR und 250 Mio. EUR.", {"a_eur": 3.1e9, "b_eur": 2.5e8}, []),
    ("Der Umsatz lag bei 3,1 Milliarden EUR.", {"a_eur": 3.2e9}, [3.1e9]),
    ("1. RWE\n2. BASF\n 3) E.ON", {}, []),  # list numbers
    ("SECTION 14A SAY-ON-PAY VOTES: 5", {"n": 5}, []),
    ("Revenue was $3.1B, 500M in cash and 300K in fees.", {}, [3.1, 500.0, 300.0]),  # an amount, not a name
    ("Revenue was USD 86.5 billion.", {"value": 86528.5, "unit": "USD million"}, []),  # stored in millions, rounded as written
    ("Revenue was USD 86.4 billion.", {"value": 86528.5, "unit": "USD million"}, [86.4e9]),
    ("Revenue was 157,242 million.", {"rows": [{"Revenue, USD million": 157241.5}]}, []),
    ("Revenue was USD 157,240 million.", {"rows": [{"Revenue, USD million": 157241.5}]}, [157240e6]),
    ("They hold 157,242 shares.", {"shares": 157241.5}, []),
    ("LONGi (b311370c-455b-4849-adaf-dc7c4b30a687) holds 5.", {"n": 5}, []),
])
def test_unverified_numbers(narrative, payload, expected):  # B2-C05
    assert unverified_numbers(narrative, payload) == expected


def test_three_decimals_before_a_scale_word_are_checked_to_the_third():
    assert unverified_numbers("Revenue was 1.234 billion.", {"revenue": 1.7e9}) == [1.234e9]
    assert unverified_numbers("Revenue was 1.234 billion.", {"revenue": 1.2341e9}) == []
    assert unverified_numbers("The share is 0.305 billion.", {"rank": 1}) == [0.305e9]
    assert unverified_numbers("Umsatz: 1.234 Mio. EUR", {"revenue": 1_234_100_000}) == []
