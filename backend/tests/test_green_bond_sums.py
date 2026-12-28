"""Green Bonds: how the avoided CO2 of a list adds up and which UN goals its reports name. Invented data."""

# ruff: noqa: F811 - the fixtures are imported
from __future__ import annotations

import pytest

from arp.domains.argus.green_bonds.calculation import calculate
from arp.domains.argus.green_bonds.sums import goals, sums
from tests.test_argus_projects_api import client, run_store, settings  # noqa: F401 - fixtures
from tests.test_green_bond_calculation import _figure, _input
from tests.test_green_bonds_api import API, DAY, _package


def test_every_line_can_be_calculated_again_from_what_it_shows():
    figures = [_figure(ref="wind", allocated_amount=60e6), _figure(ref="sun", allocated_amount=40e6, page=4),
               _figure(ref="old", reference_amount=50e6, reference_currency="USD", allocated_amount=20e6, whole_project=True, financing_share=0.5)]
    data = _input(figures, allocated_share=0.8)
    [bond] = sums(data).bonds
    assert [(x.stated, x.financed_part, x.reference_eur, [p.page for p in x.pages]) for x in bond.lines] == [(2000, False, 100e6, [3, 4]), (500, True, 25e6, [3])]
    for line in bond.lines:
        assert line.amount == pytest.approx(bond.held_eur / line.reference_eur * bond.allocated_share * line.stated)
    assert sum(x.amount for x in bond.lines) == pytest.approx(bond.amount) == pytest.approx(calculate(data).totals["ghg_avoided"].amount)


def test_a_bond_without_a_counted_figure_has_no_line():
    assert sums(_input([_figure(yearly=False)])).model_dump() == {"total": 0, "bonds": []}


def test_a_goal_counts_a_bond_once_and_only_from_a_report_that_covers_it():
    named = [_figure("sdg_link", 7, ref="a"), _figure("sdg_link", 7, ref="b"), _figure("sdg_link", 13, ref="c")]
    assert goals(_input(named)).model_dump() == {"bonds": 1, "goals": [{"goal": g, "bonds": 1, "share_of_volume": 0.5} for g in (7, 13)]}
    assert goals(_input(named, relation="older_bond")).model_dump() == {"bonds": 0, "goals": []}


def test_the_api_gives_the_sums_and_the_goals_of_a_list(client):
    from arp.domains.argus.green_bonds.service import import_package

    import_package(_package(), "ana")
    query = {"portfolio_id": "P", "as_of_date": DAY}
    total = client.get(f"{API}/impact", params=query).json()["totals"]["ghg_avoided"]["amount"]
    found = client.get(f"{API}/impact/sums", params=query).json()
    assert found["total"] == total and [b["amount"] for b in found["bonds"]] == [total]
    assert client.get(f"{API}/impact/goals", params=query).json() == {"bonds": 0, "goals": []}
