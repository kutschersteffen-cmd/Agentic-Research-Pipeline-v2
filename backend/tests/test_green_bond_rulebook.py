"""One test for each rule of the green bond rulebook, on the calculation that applies it."""

from __future__ import annotations

import inspect

import pytest

from arp.domains.argus.green_bonds import rulebook
from arp.domains.argus.green_bonds.calculation import calculate, not_counted
from arp.domains.argus.green_bonds.model import BondPool, CalculationInput, Figure, ImpactResult, Pool, Position, Rules
from arp.domains.argus.green_bonds.rulebook import RULE_OF_REASON, RULES, rule_of

RATES = {"EUR": 1.0, "USD": 0.5}


def _figure(**changes) -> Figure:
    """1,000 t a year from a report about EUR 100 million, all of it allocated to the project."""
    base = {"figure_id": 1, "ref": "f", "version": 1, "field": "ghg_avoided", "value": 1000, "yearly": True, "whole_project": False, "allocated_amount": 100e6,
            "reference_amount": 100e6, "reference_currency": "EUR", "document": "report.pdf", "page": 3, "quote": "1,000 t"}
    return Figure(**{**base, **changes})


def _result(*figures: Figure, relation: str = "covers", bonds: int = 1) -> ImpactResult:
    """Each bond holds EUR 10 million, a tenth of the report."""
    held = [Position(security_id=str(n), isin=None, name=f"Alpha {n}", issuer="Alpha", currency="EUR", nominal=10e6, market_value_eur=10e6,
                     pools=[BondPool(pool_id="p", relation=relation)]) for n in range(bonds)]
    pool = Pool(pool_id="p", name="Report", level="portfolio", report_state="read", figures=list(figures))
    return calculate(CalculationInput(
        portfolio_id="P", portfolio="Fund", as_of_date="2026-06-30", volume_eur=20e6, eur_per_unit=RATES, positions=held, pools={"p": pool}))


def _total(result: ImpactResult) -> float:
    return result.totals["ghg_avoided"].amount


def _reason_of(*figures: Figure) -> set[int]:
    pool = Pool(pool_id="p", name="Report", level="portfolio", report_state="read", figures=list(figures))
    return {rule.number for why in not_counted(pool, Rules(), RATES).values() if (rule := rule_of(why))}


def _line(result: ImpactResult) -> tuple[str, float, bool]:
    [line] = result.derived
    return line.kind, line.amount, line.share_known


def test_rule_1_a_figure_over_several_years_becomes_an_average_on_its_own_line():
    figure = _figure(value=4000, yearly=False, label="cumulative 2022-2025")
    assert _line(_result(figure)) == ("average", pytest.approx(100), True) and _total(_result(figure)) == 0
    assert _reason_of(figure) == {1}


def test_rule_2_the_known_part_of_a_project_counts():
    assert _total(_result(_figure(whole_project=True, financing_share=0.25))) == 25


@pytest.mark.parametrize("whole_project", [True, None])
def test_rule_3_an_unknown_part_is_an_upper_limit_on_its_own_line(whole_project):
    figure = _figure(whole_project=whole_project)
    assert _line(_result(figure)) == ("upper_limit", 100, False) and _total(_result(figure)) == 0
    assert _reason_of(figure) == {3}


def test_rules_1_and_3_together_give_a_yearly_upper_limit():
    assert _line(_result(_figure(value=4000, yearly=False, whole_project=True, label="cumulative 2022-2025"))) == ("upper_limit", pytest.approx(100), False)


def test_rule_4_without_an_amount_there_is_no_value():
    figure = _figure(reference_amount=None, whole_project=True)
    assert _result(figure).derived == [] and _total(_result(figure)) == 0 and _reason_of(figure) == {4}


def test_rule_5_each_bond_of_a_common_report_takes_its_part_per_euro():
    assert [b.measures["ghg_avoided"].amount for b in _result(_figure(), bonds=2).bonds] == [100, 100]


def test_rule_6_an_amount_for_other_projects_gives_no_value():
    figures = [_figure(ref=ref, allocated_amount=60e6) for ref in ("wind", "sun")]
    assert _total(_result(*figures)) == 0 and _reason_of(*figures) == {6}


def test_rule_7_tonnes_printed_twice_count_once():
    figures = [_figure(), _figure(ref="again", left_out=rulebook.PART)]
    assert _total(_result(*figures)) == 100 and _reason_of(*figures) == {7}


def test_rule_8_an_expected_figure_counts_and_keeps_its_mark():
    figure = _figure(timing="expected")
    assert _total(_result(figure)) == 100 and figure.timing == "expected"


def _stage(stage: str, of: str = "f", part: float | None = None) -> Figure:
    return _figure(ref=f"stage:{of}:{stage}", field="impact_stage", category=of, value=part, value_text=stage, label="Why", page=8, quote="as said")


def _stages(*figures: Figure, rules: Rules = Rules(stages=True)) -> list[tuple]:
    pool = Pool(pool_id="p", name="Report", level="portfolio", report_state="read", figures=list(figures))
    held = Position(security_id="1", isin=None, name="Alpha", issuer="Alpha", currency="EUR", nominal=10e6, market_value_eur=10e6, pools=[BondPool(pool_id="p", relation="covers")])
    result = calculate(CalculationInput(portfolio_id="P", portfolio="Fund", as_of_date="2026-06-30", volume_eur=20e6, eur_per_unit=RATES, positions=[held], pools={"p": pool}, rules=rules))
    assert not rules.stages or sum(s.amount for s in result.stages) == pytest.approx(_total(result))
    return [(s.stage, s.amount, s.why, s.page) for s in result.stages]


@pytest.mark.parametrize(("read", "stage", "why"), [
    ("measured", "realised", None), ("modelled", "modelled", None), ("expected", "expected", None), ("mixed", "open", "The report puts them together"),
    (None, "open", "The report does not say it")])
def test_rule_8_the_reading_gives_the_stage_and_silence_stays_open(read, stage, why):
    assert _stages(_figure(timing=read)) == [(stage, 100, why, 3)]


def test_rule_8_a_statement_with_its_page_comes_before_the_reading_and_changes_no_total():
    assert _stages(_figure(timing="expected"), _stage("realised")) == [("realised", 100, "Why", 8)]
    assert _stages(_figure(timing="expected"), _stage("realised", of="other"), _stage("done")) == [("expected", 100, None, 3)]


def test_rule_8_a_figure_the_report_splits_has_each_part_in_its_stage():
    assert _stages(_figure(), _stage("expected", part=30), _stage("modelled", part=60)) == [("modelled", pytest.approx(200 / 3), "Why", 8), ("expected", pytest.approx(100 / 3), "Why", 8)]


def test_rule_8_only_counted_figures_have_a_stage_in_the_result():
    assert _stages(_figure(yearly=False)) == [] == _stages(_figure(), rules=Rules())


def test_rule_9_what_a_grid_enables_is_a_line_of_its_own_also_beside_counted_figures():
    grid = _figure(ref="grid", left_out=rulebook.ENABLED)
    result = _result(_figure(allocated_amount=50e6), grid)
    assert _line(result) == ("enabled", 100, True) and _total(result) == 100 and _reason_of(grid) == {9}


@pytest.mark.parametrize("effect", [rulebook.STORED, rulebook.EMITTED])
def test_rule_10_stored_or_emitted_co2_is_never_offset(effect):
    other = _figure(ref="other", left_out=effect)
    result = _result(_figure(), other)
    assert _total(result) == 100 and result.derived == [] and _reason_of(other) == {10}


def test_rule_11_a_report_of_an_older_bond_gives_a_new_bond_nothing():
    result = _result(_figure(), relation="older_bond")
    assert result.bonds[0].state == "older_bond_only" and _total(result) == 0 and result.derived == []


def test_rule_12_the_figure_of_the_issuer_is_taken_as_it_is():
    assert _total(_result(_figure(value=1234, value_text="own method, baseline world average"))) == pytest.approx(123.4)


@pytest.mark.parametrize("changes", [{"value": 1e6}, {"value": 60_000, "label": "Green buildings"}, {"left_out": rulebook.WAITS}])
def test_rule_13_what_nobody_can_believe_stays_out_of_the_total_and_of_every_line(changes):
    for share_unknown in ({}, {"whole_project": True}):
        assert _total(_result(_figure(**changes))) == 0 and _result(_figure(**changes, **share_unknown)).derived == []
    assert _reason_of(_figure(**changes)) == {13}


def test_rule_14_a_currency_without_a_rate_gives_no_value():
    figure = _figure(reference_currency="SEK")
    assert _total(_result(figure)) == 0 and _result(figure).derived == [] and _reason_of(figure) == {14}
    assert _total(_result(_figure(reference_currency="USD"))) == 200


def test_rule_15_no_figure_is_not_reported_and_never_zero():
    [bond] = _result().bonds
    assert bond.state == "not_reported" and "ghg_avoided" not in bond.measures


def _with_goals(*figures: Figure) -> ImpactResult:
    held = [Position(security_id="0", isin=None, name="Alpha", issuer="Alpha", currency="EUR", nominal=10e6, market_value_eur=10e6, pools=[BondPool(pool_id="p", relation="covers")])]
    pool = Pool(pool_id="p", name="Report", level="portfolio", report_state="read", figures=list(figures))
    return calculate(CalculationInput(portfolio_id="P", portfolio="Fund", as_of_date="2026-06-30", volume_eur=20e6, eur_per_unit=RATES, positions=held, pools={"p": pool}, rules=Rules(goals=True)))


def _use(category: str, part: float) -> Figure:
    return _figure(ref=category, field="use_of_proceeds", category=category, value=part, unit="pct")


@pytest.mark.parametrize(("category", "said", "state"), [
    ("Circular Economy", None, "other_goal"), ("Sustainable Water and Wastewater Management", None, "other_goal"),
    ("Green Building", None, "not_reported"), ("Mixed", None, "not_reported"),
    ("Pollution Prevention and Control", "climate", "not_reported"), ("Other", "circular_economy", "other_goal")])
def test_rule_16_a_missing_co2_figure_is_a_gap_only_where_the_money_is_for_the_climate(category, said, state):
    """What the report says comes before ICMA's mapping; a use neither of them explains stays a gap."""
    stated = [_figure(ref="said", field="main_goal", category=category, value=None, value_text=said)] if said else []
    assert _with_goals(_use(category, 100), *stated).bonds[0].state == state


def test_rule_16_half_of_the_allocated_proceeds_make_the_main_goal():
    result = _with_goals(_use("Circular Economy", 20), _use("Green Building", 15), _use("Unallocated", 65))
    assert result.bonds[0].main_goal == "circular_economy" and result.bonds[0].goals == {"circular_economy": 0.2, "climate": 0.15}
    assert [(g.goal, g.share_of_volume, g.bonds, g.main_goal_of) for g in result.goals] == [("circular_economy", 0.1, 1, 1), ("climate", 0.075, 1, 0)]
    assert _with_goals(_use("Circular Economy", 40), _use("Green Building", 30), _use("Other", 30)).bonds[0].main_goal is None


def test_rule_16_a_figure_that_counts_for_co2_stays_counted():
    result = _with_goals(_use("Circular Economy", 100), _figure())
    assert result.bonds[0].state == "counted" and _total(result) == 100


@pytest.mark.parametrize(("changes", "line"), [
    ({}, ("counted", 1, 100)), ({"whole_project": True}, ("upper_limit", 1, 100)), ({"whole_project": True, "financing_share": 0.5}, ("counted", 1, 50)),
    ({"yearly": False, "label": "2022-2025"}, ("average", 4, 25)), ({"yearly": False}, None), ({"left_out": "Only a minority stake"}, None),
    ({"reference_amount": None}, None), ({"field": "land_hectares", "yearly": False}, ("counted", 1, 100)), ({"field": "network_km"}, None)])
def test_rule_16_other_measures_have_their_own_lines_and_never_reach_the_total(changes, line):
    result = _with_goals(_figure(**{"field": "waste_treated_t", **changes}))
    assert [(f.kind, f.years, f.amount) for f in result.goal_figures] == ([line] if line else []) and _total(result) == 0


def test_rule_16_an_average_is_left_aside_beside_a_yearly_figure_of_the_same_measure():
    result = _with_goals(_figure(field="waste_avoided_t"), _figure(ref="sum", field="material_recycled_t", yearly=False, label="2022-2025"), _figure(ref="water", field="water_saved_m3"))
    assert [(f.measure, f.kind) for f in result.goal_figures] == [("material_reused", "counted"), ("water_saved", "counted")]


def test_every_reason_has_its_rule_and_every_rule_its_source():
    reasons = {value for name, value in inspect.getmembers(rulebook) if name.isupper() and isinstance(value, str)} - {rulebook.OWN, rulebook.HANDBOOK}
    assert reasons == set(RULE_OF_REASON) and set(RULES) == set(range(1, 17)) and all(rule.source for rule in RULES.values())
    assert rule_of("The forest is sold") is None and rule_of(None) is None
