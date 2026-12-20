from __future__ import annotations

import pytest

from arp.normalise.parsing import is_blank, to_bool, to_number


def test_german_decimals_parse_without_cleaning():
    assert to_number("1.234,5", True) == pytest.approx(1234.5)
    assert to_number("91,4", True) == pytest.approx(91.4)


def test_thousands_separated_dot_locale():
    assert to_number("1,234.5") == pytest.approx(1234.5)
    assert to_number("91.4") == pytest.approx(91.4)


def test_bilingual_booleans():
    assert to_bool("Ja") == 1 and to_bool("wahr") == 1 and to_bool("Yes") == 1
    assert to_bool("Nein") == 0 and to_bool("No") == 0
    assert to_bool("maybe") is None


def test_blank_conventions_are_missing_not_zero():
    assert is_blank(None) is True
    assert is_blank("") is True
    assert is_blank("n/a") is True
    assert is_blank("N.A.") is True
    assert is_blank("42") is False
    assert to_number("n/a") is None
    assert to_number("N.A.") is None
    assert to_number("") is None
    assert to_number("12 apples") is None
