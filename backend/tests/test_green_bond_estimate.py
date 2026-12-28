"""Green Bonds: the conservative estimate beside the reported total. Invented data."""

from __future__ import annotations

import itertools
from contextlib import nullcontext

import pytest
from typer.testing import CliRunner

from arp.cli import green_bonds as cli
from arp.domains.argus.green_bonds.estimate import REPORTED, STEPS, Method, estimate, estimate_lines, reference_factor
from arp.domains.argus.green_bonds.figure_statements import COUNTRY
from arp.domains.argus.green_bonds.model import CalculationInput
from arp.domains.argus.green_bonds.reference_factors import ELECTRICITY, UNKNOWN_PLACE
from tests.test_green_bond_calculation import _figure, _input

STAGE = {"ref": "s", "value": None, "yearly": None, "quote": "in operation"}
FINANCED_PART = _figure("financed_part", value=None, ref="p", yearly=None, quote="the financed part")


def _wind(country: str | None = "DE", mwh: float = 2000, stage: str = "realised", label: str = "Onshore wind", **changes) -> CalculationInput:
    """1,000 t and an output from the same projects; the portfolio holds a tenth of the report."""
    figures = [_figure(label=label, **changes), _figure("re_generation", mwh, ref="mwh", unit="MWh", label=label),
               _figure("impact_stage", category="f", value_text=stage, **STAGE), FINANCED_PART]
    if country:
        figures.append(_figure(COUNTRY, 100, ref="c", category="f", value_text=country, yearly=None))
    return _input(figures)


def _of(data: CalculationInput, **method):
    return estimate(estimate_lines(data), data.volume_eur, Method(**method))


def test_the_settings_as_reported_give_the_reported_total():
    data = _wind()
    result = estimate(estimate_lines(data), data.volume_eur, REPORTED)
    assert result.estimate == pytest.approx(result.reported) == pytest.approx(100)


def test_electricity_is_calculated_again_with_the_lower_factor_less_life_cycle_and_discount():
    result, lower = _of(_wind()), min(ELECTRICITY["DE"])
    assert result.estimate == pytest.approx(200 * (lower - 11) / 1000 * 0.94)  # 200 MWh belong to the held part; wind 11 g
    assert result.per_million == pytest.approx(result.estimate / 20)


def test_a_reported_figure_below_the_reference_is_not_raised():
    assert _of(_wind(mwh=2_000_000), life_cycle=False).estimate == pytest.approx(100 * 0.94)


def test_an_unnamed_or_unknown_country_takes_the_factor_for_unknown_places():
    assert reference_factor({"?": 1.0}, Method()) == UNKNOWN_PLACE
    [line] = estimate_lines(_wind(country="XX"))
    assert line.places == {"?": 1.0}


def test_what_does_not_run_yet_and_what_has_an_open_point_do_not_count_unless_the_method_says_so():
    planned = _wind(stage="expected")
    assert _of(planned).estimate == 0 and _of(planned, count_expected=True).estimate > 0
    open_point = _wind()
    open_point.pools["p"].figures.remove(FINANCED_PART)
    lines = estimate_lines(open_point)
    assert estimate(lines, 20e6).estimate == 0 and estimate(lines, 20e6, Method(count_open_points=True)).estimate > 0


def test_renewables_without_an_output_are_lowered_like_the_ones_that_were_recalculated():
    data = _wind(allocated_amount=50e6)
    data.pools["p"].figures.append(_figure(ref="solar", label="Solar energy", allocated_amount=50e6))
    result = _of(data)
    wind, solar = (next(t / x.reported for x, t in result.lines if x.label == label) for label in ("Onshore wind", "Solar energy"))
    assert solar / 0.73 == pytest.approx(wind / 0.94)


def test_buildings_lose_the_rebound_and_waste_never_goes_below_zero():
    saving = _input([_figure(label="Green buildings"), _figure("energy_savings", 100_000, ref="mwh", unit="MWh", label="Green buildings"), FINANCED_PART])
    assert _of(saving).estimate == pytest.approx(100 * 0.7 * 0.89)
    assert _of(_wind(label="Waste-to-energy", country=None)).estimate == 0


def test_steps_only_lower_and_add_up_for_every_combination():
    lines = estimate_lines(_wind(stage="open")) + estimate_lines(_wind(stage="expected"))
    for reference, life_cycle, expected, points in itertools.product(["reported", "combined_margin", "grid_average", "lower_of"], *[[True, False]] * 3):
        result = estimate(lines, 20e6, Method(reference=reference, life_cycle=life_cycle, count_expected=expected, count_open_points=points))
        assert list(result.taken_off) == list(STEPS) and min(result.taken_off.values()) >= 0
        assert result.reported - sum(result.taken_off.values()) == pytest.approx(result.estimate)


def test_a_bond_without_a_figure_gets_no_estimate():
    assert estimate_lines(_input([_figure(yearly=False)])) == []


def test_the_command_prints_the_estimate_and_the_steps(monkeypatch):
    monkeypatch.setattr(cli, "calculation_input", lambda session, portfolio, day: _wind())
    monkeypatch.setattr(cli, "transaction", nullcontext)
    out = CliRunner().invoke(cli.green_bonds_app, ["estimate", "P", "2026-06-30", "--method", '{"rebound": 0.1}'])
    assert out.exit_code == 0, out.output
    assert "reported 100 t" in out.output and "life_cycle" in out.output
    assert CliRunner().invoke(cli.green_bonds_app, ["estimate", "P", "2026-06-30", "--method", '{"rebound": 7}']).exit_code == 1
