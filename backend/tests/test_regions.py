import pytest

from arp.core.regions import _ISO2, _REGION_OF, country_name, region_of


@pytest.mark.parametrize("stored, name, region", [
    ("DE", "Germany", "Europe ex UK"), ("Germany", "Germany", "Europe ex UK"), ("gb", "United Kingdom", "United Kingdom"),
    ("US", "United States", "North America"), ("IL", "Israel", "Asia-Pacific dev."), ("South Korea", "South Korea", "Emerging markets"),
    ("BR", "Brazil", "Emerging markets"), (None, "Not linked", "Not linked"), (" ", "Not linked", "Not linked"),
])  # fmt: skip
def test_a_stored_country_gets_its_name_and_region(stored, name, region):
    assert (country_name(stored), region_of(stored)) == (name, region)


def test_every_country_with_its_own_region_has_an_iso_code():
    assert len(_ISO2) == 250 and set(_REGION_OF) <= set(_ISO2.values())
