"""Green Bonds: whether the money of a report and of a list adds up. Invented data."""

from __future__ import annotations

import pytest

from arp.domains.argus.green_bonds.calculation import calculate
from arp.domains.argus.green_bonds.checks import doubts
from arp.domains.argus.green_bonds.money import position_doubt
from tests.test_green_bond_calculation import RATES, _figure, _input


def _doubts(*figures, **pool) -> dict[str, str]:
    return doubts(_input(list(figures), **pool).pools["p"], RATES)


def _money(field: str, value: float, ref: str, unit: str = "EUR"):
    return _figure(field, value, ref=ref, unit=unit)


def _report(wind: float = 60e6, solar: float = 40e6, total: float = 100e6):
    return _money("pool_amount", total, "total"), _money("use_of_proceeds", wind, "wind"), _money("use_of_proceeds", solar, "solar")


def test_uses_that_add_up_to_the_amount_raise_no_doubt():
    assert _doubts(*_report()) == {} and _doubts(*_report(wind=60.5e6)) == {}  # 0.5 % is rounding


@pytest.mark.parametrize("changes", [{"wind": 60e3}, {"solar": 40e9}, {"total": 100e3}, {"solar": 0}])
def test_a_misread_or_missing_use_is_noticed(changes):
    assert "total" in _doubts(*_report(**changes))


def test_shares_in_percent_are_not_compared_with_an_amount():
    assert _doubts(_money("pool_amount", 100e6, "total"), _money("use_of_proceeds", 100, "wind", "pct")) == {}


@pytest.mark.parametrize(("level", "issued", "fits"), [
    ("bond", {"EUR": 100e6}, True), ("bond", {"USD": 200e6}, True), ("bond", {"EUR": 104e6}, True), ("bond", {"EUR": 50e6}, True), ("bond", {"EUR": 1e9}, False),
    ("portfolio", {"EUR": 10e6}, True), ("portfolio", {"EUR": 60e6, "USD": 80e6}, True), ("portfolio", {"EUR": 200e6}, False), ("portfolio", {"EUR": 0.1e6}, True),
    ("portfolio", {}, True), ("portfolio", {"SEK": 1e9}, False),
])
def test_the_bonds_of_a_report_never_get_more_than_it_reports(level, issued, fits):
    assert (_doubts(_figure(), level=level, issued=issued) == {}) == fits


def test_only_the_allocated_proceeds_are_compared():
    assert _doubts(_figure(), issued={"EUR": 200e6}, allocated_share=0.5) == {}


@pytest.mark.parametrize(("changes", "doubt"), [
    ({}, None), ({"nominal": 100}, "times the nominal"), ({"market_value_eur": 10e9}, "times the nominal"), ({"issue_size": 5e6}, "more of this bond than was issued"),
    ({"currency": "SEK"}, None), ({"nominal": 0}, None)])
def test_a_line_of_the_list_that_cannot_be_right(changes, doubt):
    data = _input([_figure()])
    data.positions[0] = data.positions[0].model_copy(update={"issue_size": 500e6, **changes})
    found = position_doubt(data.positions[0], RATES)
    assert (doubt in found if doubt else found is None) and calculate(data).bonds[0].list_doubt == found


def test_regions_and_percentages_never_add_up_to_more_than_the_whole():
    region = lambda value, ref, unit="EUR": _money("project_region", value, ref, unit)  # noqa: E731
    total = _money("pool_amount", 100e6, "total")
    assert _doubts(total, region(60e6, "de"), region(20e6, "fr")) == {}  # a report may name the main regions only
    assert set(_doubts(total, region(60e9, "de"), region(20e6, "fr"))) == {"de", "fr"}
    assert set(_doubts(region(80, "de", "pct"), region(40, "fr", "pct"))) == {"de", "fr"}
    assert _doubts(region(80, "de", "pct"), region(20, "fr", "pct")) == {}


def test_uses_in_two_currencies_are_noticed_because_they_do_not_add_up():
    found = _doubts(_money("use_of_proceeds", 60e6, "wind"), _money("use_of_proceeds", 40e6, "solar", "USD"))
    assert found == dict.fromkeys(("wind", "solar"), "The report gives its uses in more than one unit: EUR, USD")
