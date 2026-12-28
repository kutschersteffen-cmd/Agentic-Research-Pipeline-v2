"""Green Bonds: the bonds of a report together get at most the whole figure, and a figure whose report does not say that it is the
financed part is marked. Invented data."""

from __future__ import annotations

import io

import pytest
from openpyxl import load_workbook

from arp.domains.argus.green_bonds.calculation import calculate
from arp.domains.argus.green_bonds.model import CalculationInput, Figure
from arp.domains.argus.green_bonds.sums import sums
from arp.domains.argus.green_bonds.workbook import workbook
from tests.test_green_bond_calculation import _figure, _input


def _today(*figures: Figure, at_most_all: bool = True, **pool) -> CalculationInput:
    data = _input(list(figures), **pool)
    return data.model_copy(update={"rules": data.rules.model_copy(update={"at_most_all": at_most_all, "goals": True})})


def _avoided(data: CalculationInput) -> float:
    return calculate(data).totals["ghg_avoided"].amount


# 1,000 t for EUR 100 million; the fund holds EUR 10 million


@pytest.mark.parametrize(("pool", "amount"), [
    ({"issued": {"EUR": 100e6}}, 100), ({"issued": {"EUR": 60e6}}, 100), ({"issued": {"EUR": 125e6}}, 80), ({"issued": {"EUR": 75e6, "USD": 100e6}}, 80),
    ({"issued": {"EUR": 200e6}, "allocated_share": 0.5}, 50), ({"issued": {"SEK": 1e9}}, 100), ({}, 100)])
def test_the_bonds_of_a_report_get_at_most_the_whole_figure(pool, amount):
    assert _avoided(_today(_figure(), **pool)) == pytest.approx(amount)


def test_a_result_saved_before_the_rule_stays_as_it_was():
    assert _avoided(_today(_figure(), at_most_all=False, issued={"EUR": 125e6})) == pytest.approx(100)


def test_the_lines_beside_the_total_follow_the_same_limit():
    data = _today(_figure(whole_project=True), _figure("waste_treated_t", 500, ref="waste"), issued={"EUR": 125e6})
    result = calculate(data)
    assert [f.amount for f in result.derived] == pytest.approx([80]) and [f.amount for f in result.goal_figures] == pytest.approx([40])


def test_the_sum_shows_what_the_figure_is_divided_by():
    [bond] = sums(_today(_figure(), issued={"EUR": 125e6})).bonds
    [line] = bond.lines
    assert (line.reference_eur, line.shared_over) == (100e6, 125e6) and line.amount == pytest.approx(bond.held_eur / line.shared_over * line.stated)
    assert sums(_today(_figure(), issued={"EUR": 100e6})).bonds[0].lines[0].shared_over is None


def _passage(**changes) -> Figure:
    return _figure("financed_part", None, ref="said", value_text="financed", page=9, quote="our share of the financing", **changes)


def test_a_figure_without_a_passage_on_the_financed_part_is_marked_and_counts_all_the_same():
    open_, said = calculate(_today(_figure())).bonds[0], calculate(_today(_figure(), _passage())).bonds[0]
    assert (open_.share_open, said.share_open) == (pytest.approx(100), 0) and open_.measures == said.measures


def test_a_passage_can_be_for_one_figure_and_a_printed_share_needs_none():
    wind, sun = _figure(ref="wind", allocated_amount=50e6), _figure(ref="sun", value=500, allocated_amount=50e6)
    assert calculate(_today(wind, sun, _passage(category="wind"))).bonds[0].share_open == pytest.approx(50)
    assert calculate(_today(_figure(whole_project=True, financing_share=0.5))).bonds[0].share_open == 0


def test_the_excel_file_shows_the_limit_and_the_passage():
    def row(data: CalculationInput) -> list:
        sheet = load_workbook(io.BytesIO(workbook(data, calculate(data))))["Figures"]
        return [sheet["N2"].value, sheet["V2"].value, sheet["W2"].value]
    assert row(_today(_figure(), issued={"EUR": 125e6})) == ["=E2*G2*H2*L2*M2/V2", 125e6, "Not stated in the report"]
    assert row(_today(_figure(), _passage())) == ["=E2*G2*H2*L2*M2/(I2*K2)", None, "Page 9: “our share of the financing”"]
