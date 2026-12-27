"""How well a typed company name fits a registry name (`arp.core.company_names`)."""
import pytest

from arp.core.company_names import NameFit, alias_isin, fit


@pytest.mark.parametrize("typed, name, expected", [
    ("Apple", "Apple Inc.", NameFit.LEGAL_NAME),
    ("Apple", "Apple Hospitality REIT, Inc.", NameFit.LEADING_WORDS),
    ("Apple", "Maui Land & Pineapple Co Inc", NameFit.LETTERS),
    ("EON", "E.ON SE", NameFit.LEGAL_NAME),
    ("EON", "EON Resources Inc.", NameFit.LEADING_WORDS),
    ("Total", "Equus Total Return, Inc.", NameFit.INNER_WORDS),
    ("Nestlé", "NESTLE SA", NameFit.LEGAL_NAME),
    ("Münchener Rück", "MUENCHENER RUECKVERSICHERUNGS-GESE", NameFit.LEADING_WORDS),
    ("JP Morgan", "JPMORGAN CHASE", NameFit.LEADING_WORDS),
    ("Exxon", "EXXONMOBIL HOLDINGS CORP", NameFit.FIRST_LETTERS),
    ("Siemens", "SIEMENS N AG", NameFit.REGISTERED_SHARE),
    ("Siemens", "SIEMENS LTD", NameFit.LEGAL_NAME),
    ("Procter & Gamble", "PROCTER & GAMBLE", NameFit.LEGAL_NAME),
    ("&", "AT&T", NameFit.LETTERS),
])
def test_fit(typed, name, expected):
    assert fit(typed, name) == expected


def test_an_alias_is_a_whole_name_only():
    assert alias_isin("Google") == "US02079K3059"
    assert alias_isin("Google Cloud") is None
