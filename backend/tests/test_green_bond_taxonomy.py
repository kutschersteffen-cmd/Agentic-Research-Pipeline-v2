"""Green Bonds: each use against the climate criterion of its activity, and the parts for a Green Asset Ratio. Invented data."""

from __future__ import annotations

import pytest

from arp.domains.argus.green_bonds.model import Pool
from arp.domains.argus.green_bonds.taxonomy import taxonomy
from tests.test_green_bond_exclusions import _figure, _pool, _use


def _said(use: str | None, level: str, value: float | None = None):
    return _figure("taxonomy_use", value, category=use, value_text=level, label="Average below 100 g", ref=f"said {use} {level}")


def _test(key: str, level: str, value: float | None = None):
    return _figure("taxonomy_test", value, category=key, value_text=level, label="Checked for each project", ref=key)


def _levels(*figures) -> dict[str, tuple[str | None, str]]:
    return {u.name: (u.activity, u.level) for u in taxonomy(_pool(*figures)).uses}


@pytest.mark.parametrize(("label", "category", "activity", "level"), [
    ("Wind farms", "Other", "CCM 4.1-4.3 Solar and wind power", "evidenced"),
    ("Hydropower", "Alternative Energy", "CCM 4.5 Hydropower", "open"),
    ("Installation vessels for wind", "Low-carbon Transportation", "CCM 6.x Transport, vehicle not named", "open"),
    ("Offices, EPC A", "Green Building", "CCM 7.1/7.7 New and existing buildings", "evidenced"),
    ("Offices, EPC B", "Green Building", "CCM 7.1/7.7 New and existing buildings", "below"),
    ("Renovation of homes", "Green Building", "CCM 7.2 Renovation of buildings", "open"),
    ("Social housing", "Other", None, "no_activity"),
    ("Various", "Other", None, "open"),
])
def test_the_name_of_a_use_shows_its_activity_and_only_a_listed_technology_is_proof(label, category, activity, level):
    assert _levels(_use(label, 10, category)) == {label: (activity, level)}


def test_what_the_report_shows_for_a_part_of_a_use_counts_for_that_part_only():
    uses = taxonomy(_pool(_use("Hydropower", 100), _said("Hydropower", "evidenced", 60))).uses
    assert [(u.level, round(u.share, 2)) for u in uses] == [("evidenced", 0.6), ("open", 0.4)]
    assert (uses[0].page, uses[0].quote) == (3, "as printed")


def test_a_claim_for_everything_does_not_replace_proof_and_says_what_is_missing():
    found = taxonomy(_pool(_use("Hydropower", 50), _use("Wind farms", 50), _said(None, "claimed")))
    level = {u.name: u for u in found.uses}
    assert (level["Hydropower"].level, level["Wind farms"].level) == ("claimed", "evidenced")
    assert "Not stated: run-of-river" in level["Hydropower"].why
    assert (found.ratio.climate, found.ratio.claimed) == (0.5, 0.5)


def test_a_bond_is_aligned_only_as_far_as_all_three_tests_have_proof():
    wind = _use("Wind farms", 100)
    assert taxonomy(_pool(wind)).ratio.aligned == 0
    assert taxonomy(_pool(wind, _test("dnsh", "evidenced"), _test("safeguards", "claimed"))).ratio.aligned == 0
    assert taxonomy(_pool(wind, _test("dnsh", "confirmed", 70), _test("safeguards", "evidenced"))).ratio.aligned == 0.7


def test_money_not_spent_and_gas_and_nuclear_have_their_own_parts():
    ratio = taxonomy(_pool(_use("Battery storage", 40), _use("Nuclear plant", 20), _use("Gas-fired plant", 10), _use("Cash", 30, "Unallocated"))).ratio
    assert (ratio.enabling, ratio.nuclear, ratio.gas, ratio.climate) == (0.4, 0.2, 0.1, 0.4)


def test_a_report_without_a_split_has_no_profile():
    assert taxonomy(Pool(pool_id="p", name="Report", level="bond", report_state="read", figures=[_figure("ghg_avoided", 5)])) is None
