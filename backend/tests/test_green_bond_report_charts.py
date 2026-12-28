"""Green Bonds: the charts of the investor report show the saved values and nothing else. Invented data."""

from __future__ import annotations

import itertools

import pytest

from arp.domains.argus.green_bonds.estimate import Method, SavedEstimate
from arp.domains.argus.green_bonds.model import BondResult, MeasureOfBond, StageLine
from arp.domains.argus.green_bonds.report_charts import (
    MORE_USES,
    NO_SPLIT,
    money_flow,
    region_map,
    spread,
    stage_blocks,
    tiles,
    uses_map,
)

GROUP_OF = {"counted": "covers", "not_reported": "covers", "older_bond_only": "older"}
NAMES = {"counted": "Counts", "not_reported": "No figure"}


def _bond(key: str, share: float, state: str = "counted", tonnes: float | None = None, **uses: float) -> BondResult:
    measures = {} if tonnes is None else {"ghg_avoided": MeasureOfBond(amount=tonnes, covered_low=1, covered_high=1)}
    return BondResult.model_validate({"security_id": key, "isin": None, "name": key, "issuer": key, "currency": "EUR", "nominal": 1e6, "market_value_eur": share * 100e6,
                                      "share_of_volume": share, "state": state, "measures": measures, "uses": uses})


def _flow(*bonds: BondResult):
    return money_flow(list(bonds), GROUP_OF, NAMES, {"covers": "Covers", "older": "Older", "none": "None"})


def test_the_flow_splits_the_portfolio_without_losing_or_adding_money():
    chart = _flow(_bond("a", 0.4, Wind=0.75, Rail=0.25), _bond("b", 0.2, "not_reported", Wind=0.5), _bond("c", 0.3, "older_bond_only"))
    share = {n.key: n.share for n in chart.nodes}
    assert share == pytest.approx({"all": 1, "covers": 0.6, "older": 0.3, "cash": 0.1, "counted": 0.4, "not_reported": 0.2, "Wind": 0.4, "Rail": 0.1, NO_SPLIT: 0.1})
    for name in ("Covers", "Counts", "No figure"):
        node = next(n for n in chart.nodes if n.name == name)
        assert sum(f.share for f in chart.flows if f.target == name) == pytest.approx(node.share)
        assert sum(f.share for f in chart.flows if f.source == name) == pytest.approx(node.share)
    assert all(n.y + n.height <= chart.height + 0.01 for n in chart.nodes)


def test_small_uses_are_added_up_so_that_the_column_stays_whole():
    uses = {f"Use {i}": 0.1 for i in range(10)}
    chart = _flow(_bond("a", 1.0, **uses))
    assert next(n.share for n in chart.nodes if n.key == MORE_USES) == pytest.approx(0.4)


def test_the_area_of_a_tile_is_its_value_and_the_tiles_fill_the_chart():
    rows = [("A", 600.0, 150.0), ("B", 300.0, 300.0), ("C", 80.0, 0.0), ("D", 20.0, 5.0), ("E", 0.0, 0.0)]
    found = tiles(rows, 3)
    assert {t.name: round(t.width * t.height / 100, 6) for t in found} == {"A": 60, "B": 30, "C": 8, "D": 2}
    assert [t.inner for t in found] == [0.25, 1, 0, 0.25]
    assert all(t.left + t.width <= 100.001 and t.top + t.height <= 100.001 for t in found)


def test_each_counted_bond_has_a_dot_that_covers_no_other_and_zero_is_a_number_beside_the_axis():
    bonds = [_bond(f"b{i}", 0.05, tonnes=50 + i) for i in range(8)] + [_bond("none", 0.1, "not_reported")]
    standard = SavedEstimate(method=Method(), amount=60, per_million=1, taken_off={}, by_bond={"b0": 40, "b1": 20})
    chart = spread(bonds, standard, 1000, 170)
    assert (len(chart.reported.dots), chart.reported.zero, len(chart.estimate.dots), chart.estimate.zero) == (8, 0, 2, 6)
    assert next(d.value for d in chart.estimate.dots if d.name == "b0") == pytest.approx(8)
    assert all((a.x - b.x) ** 2 + (a.y - b.y) ** 2 >= (a.r + b.r) ** 2 for a, b in itertools.combinations(chart.reported.dots, 2))


def test_a_list_without_any_figure_still_gives_charts():
    bonds = [_bond("a", 0.5, "older_bond_only")]
    standard = SavedEstimate(method=Method(), amount=0, per_million=0, taken_off={}, by_bond={})
    assert [n.key for n in _flow(*bonds).nodes] == ["all", "older", "cash"]
    assert tiles([], 3) == [] and spread(bonds, standard, 1000, 170).reported.dots == []


@pytest.mark.parametrize("ratio", [3.0, 0.8])
def test_the_boxes_of_the_uses_are_as_large_as_the_money_each_issuer_puts_there(ratio):
    bonds = [_bond("a", 0.4, Wind=0.75, Rail=0.25), _bond("b", 0.2, "not_reported", Wind=0.5), _bond("c", 0.1)]
    boxes = uses_map(bonds, ratio)
    assert [(u.box.name, u.box.value) for u in boxes] == [("Wind", pytest.approx(0.4)), ("Rail", pytest.approx(0.1))]
    assert [(issuer, counted, tile.value) for issuer, counted, tile in boxes[0].holdings] == [("a", True, pytest.approx(0.3)), ("b", False, pytest.approx(0.1))]
    for use in boxes:
        for _, _, tile in use.holdings:
            area = use.box.width * use.box.height * tile.width * tile.height / 100**4
            assert area == pytest.approx(tile.value / 0.5)


def test_one_issuer_with_two_bonds_for_one_use_is_one_box():
    first, second = _bond("a", 0.2, Wind=1), _bond("b", 0.1, Wind=1).model_copy(update={"issuer": "a"})
    (wind,) = uses_map([first, second], 3)
    assert [(issuer, tile.value) for issuer, _, tile in wind.holdings] == [("a", pytest.approx(0.3))]


def test_the_circles_on_the_map_have_the_area_of_their_share_and_nothing_is_dropped():
    chart = region_map([("Developed Europe", 0.4), ("Japan", 0.1), ("Other/Mixed", 0.05)], "#.\n.#")
    europe, japan = chart.circles
    assert europe.r**2 / japan.r**2 == pytest.approx(4)
    assert chart.elsewhere == [("Other/Mixed", 0.05)]
    assert chart.land == "M2 2h0M5 5h0"
    assert europe.x < japan.x <= chart.width


def test_the_stages_keep_every_tonne_and_leave_out_a_stage_without_any():
    def line(bond: str, stage: str, tonnes: float) -> StageLine:
        return StageLine.model_validate({"security_id": bond, "bond": bond, "ref": "r", "label": None, "amount": tonnes, "stage": stage, "part": 1, "why": "w", "document": "d.pdf", "page": 1, "quote": "q"})

    first, second = _bond("a", 0.4), _bond("b", 0.2)
    lines = [line("a", "realised", 50), line("b", "realised", 10), line("a", "realised", 20), line("b", "open", 20)]
    stages = stage_blocks(lines, [first, second], {"realised": "Realised", "expected": "Expected", "open": "Not stated"}, 10)
    assert [(s.name, s.amount, s.share) for s in stages] == [("Realised", 80, pytest.approx(0.8)), ("Not stated", 20, pytest.approx(0.2))]
    assert [(i.name, i.value) for i in stages[0].issuers] == [("a", 70), ("b", 10)]
    assert stages[0].issuers[0].width * stages[0].issuers[0].height / 100**2 == pytest.approx(70 / 80)
