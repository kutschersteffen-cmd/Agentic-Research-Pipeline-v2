"""Green Bonds: the calculation, the split of proceeds, the comparison of two lists and the file of a list. Invented data."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from arp.domains.argus.green_bonds.calculation import calculate, not_counted, why_not_counted
from arp.domains.argus.green_bonds.comparison import compare
from arp.domains.argus.green_bonds.derived import years_of
from arp.domains.argus.green_bonds.list_file import rates_from_prices, read_list
from arp.domains.argus.green_bonds.model import BondPool, CalculationInput, Figure, Pool, Position, Rules
from arp.domains.argus.green_bonds.package import BondEntry
from arp.domains.argus.projects.store import Invalid

RATES = {"EUR": 1.0, "USD": 0.5}


def _figure(field: str = "ghg_avoided", value: float = 1000, **changes) -> Figure:
    """1,000 t a year from a report about EUR 100 million, all of it allocated to the project."""
    base = {"figure_id": 1, "ref": "f", "version": 1, "field": field, "value": value, "yearly": True, "whole_project": False, "allocated_amount": 100e6,
            "reference_amount": 100e6, "reference_currency": "EUR", "document": "report.pdf", "page": 3, "quote": "1,000 t"}
    return Figure(**{**base, **changes})


def _input(figures: list[Figure], *, relation: str = "covers", nominal: float = 10e6, currency: str = "EUR", **pool) -> CalculationInput:
    held = Position(security_id="A", isin=None, name="Alpha 2030", issuer="Alpha", currency=currency, nominal=nominal, market_value_eur=10e6,
                    pools=[BondPool(pool_id="p", relation=relation)])
    report = Pool(**{"pool_id": "p", "name": "Report", "level": "bond", "report_state": "read", "figures": figures, **pool})
    return CalculationInput(portfolio_id="P", portfolio="Fund", as_of_date="2026-06-30", volume_eur=20e6, eur_per_unit=RATES, positions=[held], pools={"p": report})


def test_a_portfolio_takes_the_part_of_the_report_that_it_holds():
    total = calculate(_input([_figure()])).totals["ghg_avoided"]
    assert (total.amount, total.per_million, total.bonds) == (100, 5, 1)  # a tenth of the report; per EUR 1 million of the whole portfolio
    assert (total.covered_low, total.covered_high) == (0.5, 0.5)


def test_amounts_in_other_currencies_are_converted_on_both_sides():
    assert calculate(_input([_figure(reference_currency="USD")])).totals["ghg_avoided"].amount == 200
    assert calculate(_input([_figure()], currency="USD")).totals["ghg_avoided"].amount == 50


@pytest.mark.parametrize(("changes", "reason"), [
    ({"left_out": "Grids only"}, "Grids only"),
    ({"reference_amount": None}, "The report gives no amount the figure relates to"),
    ({"yearly": False}, "The figure covers several years"),
    ({"whole_project": True}, "The report does not say which part of the project is financed"),
    ({"whole_project": None}, "The report does not say which part of the project is financed"),
    ({"reference_currency": "SEK"}, "No exchange rate for SEK"),
    ({"allocated_amount": 0.1e6}, "More than 3,000 t per EUR 1 million"),
    ({"allocated_amount": None, "value": 400_000}, "More than 3,000 t per EUR 1 million"),
    ({"value": 60_000, "label": "Green buildings"}, "More than 500 t per EUR 1 million"),
])
def test_a_figure_that_must_not_count_names_its_reason(changes, reason):
    figure = _figure(**changes)
    assert why_not_counted(figure, Rules(), RATES) == reason
    result = calculate(_input([figure]))
    assert result.totals["ghg_avoided"].amount == 0 and result.bonds[0].state == "not_usable"


def _two_projects(reference: float, **changes) -> list[Figure]:
    return [_figure(ref=ref, allocated_amount=60e6, reference_amount=reference, **changes) for ref in ("wind", "sun")]


def test_projects_that_cost_more_than_the_amount_of_the_figures_do_not_count():
    data = _input(_two_projects(100e6))  # a pool of EUR 120 million over the EUR 100 million of bonds outstanding
    assert set(not_counted(data.pools["p"], Rules(), RATES).values()) == {"The projects cost more than the amount the figure relates to"}
    assert calculate(data).bonds[0].state == "not_usable"
    assert calculate(_input(_two_projects(119e6))).totals["ghg_avoided"].bonds == 1  # rounding


def test_the_use_of_proceeds_stands_in_for_amounts_the_projects_do_not_name():
    uses = _figure("use_of_proceeds", 120e6, ref="use", unit="EUR", category="Wind")
    figure = _figure(allocated_amount=None)
    assert calculate(_input([figure, uses])).bonds[0].state == "not_usable"
    other_bond = _figure("re_capacity", 5, ref="mw", reference_amount=50e6, allocated_amount=50e6)
    assert calculate(_input([figure, uses, other_bond])).bonds[0].state == "counted"  # the uses can belong to the other amount


def test_the_financed_part_of_a_whole_project_counts():
    assert calculate(_input([_figure(whole_project=True, financing_share=0.25)])).totals["ghg_avoided"].amount == 25


def test_installed_capacity_counts_although_it_is_no_yearly_figure():
    assert calculate(_input([_figure("re_capacity", 50, yearly=False)])).totals["re_capacity"].amount == 5


def test_a_report_of_an_older_bond_counts_only_when_the_rules_say_so():
    data = _input([_figure()], relation="older_bond")
    assert calculate(data).bonds[0].state == "older_bond_only"
    assert calculate(data.model_copy(update={"rules": Rules(count_older_bonds=True)})).totals["ghg_avoided"].amount == 100


@pytest.mark.parametrize(("state", "figures", "expected"), [
    ("read", [_figure("homes")], "not_reported"), ("not_accessible", [], "not_accessible"), ("not_found", [], "not_found"),
])
def test_a_bond_without_a_figure_says_why(state, figures, expected):
    assert calculate(_input(figures, report_state=state)).bonds[0].state == expected


def test_a_bond_nobody_has_read_a_report_for_is_not_read():
    data = _input([])
    data.positions[0].pools = []
    result = calculate(data)
    assert [(s.state, s.bonds, s.share_of_volume) for s in result.by_state] == [("not_read", 1, 0.5)]


def test_two_reports_about_one_bond_are_not_added_up():
    data = _input([_figure()])
    data.pools["q"] = data.pools["p"].model_copy(update={"pool_id": "q"})
    data.positions[0].pools.append(BondPool(pool_id="q", relation="covers"))
    assert calculate(data).totals["ghg_avoided"].amount == 100


def test_proceeds_split_over_uses_and_regions_and_keep_the_part_not_allocated():
    figures = [
        _figure("pool_amount", 100e6, unit="EUR"), _figure("use_of_proceeds", 60e6, unit="EUR", category="Wind"),
        _figure("use_of_proceeds", 20e6, unit="EUR", category="Unallocated"), _figure("project_region", 40e6, unit="EUR", region="Europe"),
        _figure("project_region", 40e6, unit="EUR", region="Asia")]
    bond = calculate(_input(figures)).bonds[0]
    assert bond.uses == pytest.approx({"Wind": 0.6, "Unallocated": 0.2})
    assert bond.regions == pytest.approx({"Europe": 0.4, "Asia": 0.4})


def test_shares_in_percent_and_a_partly_allocated_bond():
    result = calculate(_input([_figure("use_of_proceeds", 100, unit="pct", category="Wind")], allocated_share=0.25))
    assert {u.name: u.share_of_volume for u in result.uses} == {"Unallocated": 0.375, "Wind": 0.125}


def test_two_lists_show_new_gone_and_changed_bonds():
    before, after = _input([_figure()]), _input([_figure()], nominal=20e6)
    gone = before.positions[0].model_copy(update={"security_id": "B", "pools": []})
    new = gone.model_copy(update={"security_id": "C"})
    before.positions.append(gone)
    after.positions.append(new)
    found = compare(calculate(before), calculate(after))
    assert {b.security_id: b.change for b in found.bonds} == {"A": "changed", "B": "gone", "C": "new"}
    assert {g.change: (g.bonds, g.avoided) for g in found.groups} == {"new": (1, 0), "gone": (1, 0), "changed": (1, 100), "same": (0, 0)}
    assert (found.to_read, found.read_after, found.avoided_after - found.avoided_before) == (1, 0.5, 100)


def test_an_isin_needs_its_check_digit():
    assert BondEntry(isin=" us0378331005 ", name="n", issuer="i", currency="USD").isin == "US0378331005"
    with pytest.raises(ValidationError, match="wrong check digit"):
        BondEntry(isin="US0378331006", name="n", issuer="i", currency="USD")


def _row(**changes) -> dict:
    return {"ISIN": "US0378331005", "Name": "Alpha 2030", "Issuer": "Alpha", "Currency": "USD", "Nominal": "1,000,000", "Market value EUR": 450000.0,
            "Price": 90, "Coupon %": "4.5", **changes}


def test_a_list_file_reads_numbers_and_takes_the_exchange_rate_from_the_prices():
    file = read_list([(2, _row())])
    assert (file.positions[0].nominal, file.bonds[0].coupon_pct) == (1e6, 4.5)
    assert rates_from_prices(file) == {"USD": 0.5}


def test_a_list_file_names_the_missing_column_and_the_wrong_row():
    with pytest.raises(Invalid, match="no column issuer"):
        read_list([(2, {k: v for k, v in _row().items() if k != "Issuer"})])
    with pytest.raises(Invalid, match="Row 3, isin: .*wrong check digit"):
        read_list([(2, _row()), (3, _row(ISIN="US0378331006"))])
    with pytest.raises(Invalid, match="no rows"):
        read_list([])


@pytest.mark.parametrize(("text", "years"), [
    ("cumulative 2022-2025", 4), ("purchases 23 Feb 2021 to 31 Mar 2023", 2.1), ("over a lifetime of 25 years", 25), ("over the entire period", None),
    ("in 2024", None), ("2022-2025, then 2026-2030", None), ("installed 3 years ago", None)])
def test_the_years_of_a_figure_come_from_its_printed_period(text, years):
    assert years_of(text) == years


def test_a_yearly_value_is_derived_from_a_period_and_stays_out_of_the_total():
    whole = calculate(_input([_figure(value=4000, yearly=False, label="cumulative 2022-2025")]))
    [derived] = whole.derived
    yearly = calculate(_input([_figure(value=1000)]))
    assert derived.amount == pytest.approx(yearly.totals["ghg_avoided"].amount) and (derived.years, derived.yearly) == (4, 1000)
    assert whole.totals["ghg_avoided"].amount == 0 and yearly.derived == []


@pytest.mark.parametrize("changes", [
    {"label": "over the entire period"}, {"whole_project": True, "financing_share": None}, {"value": 4e12}, {"reference_amount": None}])
def test_nothing_is_derived_without_a_period_a_share_or_a_believable_value(changes):
    figure = _figure(**{"value": 4000, "yearly": False, "label": "cumulative 2022-2025", **changes})
    assert calculate(_input([figure])).derived == []


def test_nothing_is_derived_for_a_bond_that_has_a_yearly_figure():
    assert calculate(_input([_figure(), _figure(ref="period", value=4000, yearly=False, label="cumulative 2022-2025")])).derived == []
