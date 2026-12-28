"""Company value from cash flows and effects on it (spec valuation-foundation). Expected values come from closed formulas or
from arithmetic written out here, not from the code under test."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from arp.agent.golden import check_result
from arp.api.main import app
from arp.core.valuation.company_value import value_company
from arp.core.valuation.request import ValueCompanyRequest

CASES = [json.loads(line) for line in (Path(__file__).parent / "golden/valuation_basics.jsonl").read_text().splitlines()]
STEADY = {"unit": "EUR m", "revenue": 1000, "material_cost": 400, "other_cost": 450, "depreciation": 50, "capex": 50,
          "working_capital": 200, "tax_rate_pct": 25}


def request(effects=(), **changes) -> ValueCompanyRequest:
    body = {"figures": STEADY, "revenue_growth_pct": [0], "wacc_pct": 8, "effects": list(effects), **changes}
    return ValueCompanyRequest.model_validate(body)


def effect(line: str, change: float, unit: str = "pct", **more) -> dict:
    return {"cause": f"{line} shock", "line": line, "change": change, "unit": unit, "basis": "assumption", **more}


def refusal(*effects, **changes) -> str:
    with pytest.raises(ValidationError) as err:
        request(effects, **changes)
    return err.value.errors()[0]["msg"]


def test_the_cable_maker_loses_a_sixth_when_copper_gets_dearer():  # AC-1, AC-2
    copper = effect("material_cost", 30, pass_through_pct=[60, 90])
    answer = value_company(request([copper]))
    assert answer.before.enterprise_value == 937.5  # 75 / 8 %
    assert [y.revenue for y in answer.after.years[:3]] == [1072, 1108, 1108]
    assert [y.operating_income for y in answer.after.years[:3]] == [52, 88, 88]
    assert [y.free_cash_flow for y in answer.after.years[:3]] == [24.6, 58.8, 66]
    expected = 24.6 / 1.08 + 58.8 / 1.08**2 + 66 / 0.08 / 1.08**2
    assert answer.after.enterprise_value == pytest.approx(expected, abs=1e-3)
    assert answer.value_change_pct == pytest.approx(100 * (expected / 937.5 - 1), abs=1e-3)


@pytest.mark.parametrize("case", [c for c in CASES if "solution" in c], ids=lambda c: c["id"])
def test_each_exam_task_has_a_right_answer_key(case):  # AC-12
    answer = value_company(ValueCompanyRequest.model_validate(case["solution"]))
    asked = {"wacc": answer.wacc_pct, "per-share": answer.before.value_per_share,
             "no-growth": answer.before.enterprise_value, "growth-costs-money": answer.before.enterprise_value}
    in_pct = case["id"].startswith("copper")
    found = asked.get(case["id"], answer.value_change_pct if in_pct else answer.value_change)
    assert check_result(found, case["expect"]) is None


def test_the_value_equals_capital_plus_discounted_economic_profit():  # AC-3: a second method, no shared formula
    figures = {**STEADY, "net_debt": 100, "shares": 50}
    answer = value_company(request(figures=figures, years=4, revenue_growth_pct=[8, 6, 3], terminal_growth_pct=2,
                                   terminal_return_on_new_capital_pct=12))
    capital = opening = 600.0  # any opening capital gives the same value
    profit, factor = 0.0, 1.0
    for year in answer.before.years:
        factor /= 1.08
        after_tax = year.operating_income - year.tax
        profit += (after_tax - 0.08 * capital) * factor
        capital += year.capex - year.depreciation + year.working_capital_increase
    last = answer.before.years[-1]
    after_tax = (last.operating_income - last.tax) * 1.02
    # capital earns after_tax for ever; each new unit of capital earns 12 % and costs 8 %
    new_capital = after_tax * 0.02 / 0.12
    later = (after_tax - 0.08 * capital) / 0.08 + new_capital * (0.12 - 0.08) / 0.08 / (0.08 - 0.02)
    assert answer.before.enterprise_value == pytest.approx(opening + profit + later * factor, abs=1e-2)
    assert answer.before.equity_value == pytest.approx(answer.before.enterprise_value - 100, abs=1e-3)
    assert answer.before.value_per_share == pytest.approx(answer.before.equity_value / 50, abs=1e-3)


def test_a_price_fall_hurts_more_than_the_same_volume_fall():  # AC-4
    figures = {**STEADY, "working_capital": 0}
    price = value_company(request([effect("price", -10)], figures=figures)).value_change
    volume = value_company(request([effect("volume", -10)], figures=figures)).value_change
    assert (price, volume) == (-937.5, -562.5)


def test_variable_other_cost_falls_with_volume():
    figures = {**STEADY, "working_capital": 0, "other_cost_variable_pct": 50}
    # revenue -100, materials -40, half of 450 falls by 10 % = -22.5
    assert value_company(request([effect("volume", -10)], figures=figures)).value_change == pytest.approx(-37.5 * 0.75 / 0.08)


def test_a_temporary_effect_stays_out_of_the_terminal_value():  # AC-5
    answer = value_company(request([effect("material_cost", 10, end_year=2)]))
    assert answer.after.value_of_terminal == answer.before.value_of_terminal
    assert answer.value_change == pytest.approx(-30 / 1.08 - 30 / 1.08**2, abs=1e-3)


def test_a_higher_wacc_and_tax_rate_lower_the_value():
    assert value_company(request([effect("wacc", 2, "points")])).after.enterprise_value == 750
    assert value_company(request([effect("tax_rate", 5, "points")])).after.enterprise_value == 875


def test_a_working_capital_effect_costs_cash_once():
    assert value_company(request([effect("working_capital", 10)])).value_change == pytest.approx(-20 / 1.08, abs=1e-3)


def test_effects_that_work_together_show_their_joint_part():  # AC-6
    answer = value_company(request([effect("volume", -10), effect("material_cost", 10)]))
    alone = sum(e.value_change for e in answer.effects)
    assert answer.value_change == pytest.approx(alone + answer.joint_change, abs=1e-3)
    assert answer.joint_change == pytest.approx(4 * 0.75 / 0.08, abs=1e-3)  # 10 % dearer on 40 less material


def test_the_range_of_an_assumption_becomes_a_range_of_value():  # AC-7
    answer = value_company(request([effect("material_cost", 10, change_range=(5, 15)), effect("tax_rate", 1, "points")]))
    assert answer.effects[0].value_change_range == (-60 * 0.75 / 0.08, -20 * 0.75 / 0.08)
    low, high = answer.value_change_range
    assert low < answer.value_change < high
    assert "assumed, not measured: material_cost shock, tax_rate shock" in answer.warnings


@pytest.mark.parametrize("effects, changes, message", [  # AC-8, AC-9, AC-10
    ([effect("wacc", 1, "points", cause="Water risk"), effect("volume", -5, cause="water  risk")], {}, "counted twice"),
    ([effect("energy_cost", 10)], {}, "needs the company's energy_cost"),
    ([effect("price", 1, "amount")], {}, "price takes a change in pct, not amount"),
    ([effect("price", 1, pass_through_pct=[50])], {}, "only fits a cost line"),
    ([effect("price", 1, basis="evidence")], {}, "names no source"),
    ([effect("price", 1, change_range=(2, 3))], {}, "outside change_range"),
    ([effect("price", -101)], {}, "more than 100 pct"),
    ([effect("price", 1, start_year=3, end_year=2)], {}, "ends before it starts"),
    ([effect("price", 1, end_year=5)], {}, "must end before forecast year 5"),
    ([effect("price", 1, start_year=6)], {}, "not settled within the 5"),
    ([effect("tax_rate", 80, "points")], {}, "tax rate out of 0 to 100"),
    ([effect("wacc", -5, "points")], {"terminal_growth_pct": 3}, "wacc must stay above"),
    ([], {"terminal_growth_pct": 8}, "wacc must stay above"),
    ([], {"terminal_growth_pct": 4, "terminal_return_on_new_capital_pct": 4}, "must stay above terminal_growth_pct"),
    ([], {"revenue_growth_pct": [1] * 6}, "more values than the 5 forecast years"),
    ([effect("material_cost", -500, "amount")], {}, "cannot fall by more than it is"),
    ([effect("price", -5, change_range=(-1, -10))], {}, "lower value first"),
    ([], {"wacc_pct": None}, "either wacc_pct or capital_cost"),
])
def test_what_cannot_be_valued_is_refused_with_the_reason(effects, changes, message):
    assert message in refusal(*effects, **changes)


def test_doubts_are_said():  # AC-11
    cost = {"risk_free_rate_pct": 2, "beta": 1, "equity_risk_premium_pct": 5, "credit_spread_pct": 1, "debt_share_pct": 0}
    warnings = value_company(request(wacc_pct=None, capital_cost=cost, terminal_growth_pct=3, years=1)).warnings
    assert any("lies after the forecast" in w for w in warnings)
    assert "terminal growth is above the risk-free rate" in warnings
    loss = value_company(request([effect("price", -20)]))
    assert loss.after.years[0].tax == 0 and any("loss year" in w for w in loss.warnings)


def test_a_loss_that_grows_sets_no_cash_free():  # a loss of 50 a year grows by 6 % for ever
    loss = {**STEADY, "other_cost": 600, "working_capital": 0}
    answer = value_company(request(figures=loss, terminal_growth_pct=6, terminal_return_on_new_capital_pct=7))
    assert answer.before.value_of_terminal == pytest.approx(-53 / 0.02 / 1.08**5, abs=1e-3)


def test_accepted_effects_on_capex_and_energy():
    # capex 10 more a year for ever; energy 100 taken out of other cost, 10 % dearer, taxed at 25 %
    assert value_company(request([effect("capex", 10, "amount")])).value_change == value_company(request([effect("capex", 20)])).value_change == -125
    energy = {**STEADY, "other_cost": 350, "energy_cost": 100}
    assert value_company(request([effect("energy_cost", 10)], figures=energy)).value_change == -93.75
    both = value_company(request([effect("wacc", 1, "points", cause="Rates"), effect("volume", -5, cause="Water risk")]))
    assert both.value_change < 0 and len(both.effects) == 2


def test_input_that_looks_wrong_is_warned_about():
    assert any("not 0.08" in w for w in value_company(request(wacc_pct=0.08)).warnings)
    assert any("below zero" in w for w in value_company(request(terminal_growth_pct=-5)).warnings)
    far = value_company(request(figures={**STEADY, "capex": 150})).warnings
    assert any("far apart" in w for w in far)
    assert not any("loss year" in w for w in value_company(request([effect("price", -10)], revenue_growth_pct=[2])).warnings)


def test_the_route_answers_and_names_a_refused_input():  # AC-13
    client = TestClient(app)
    body = {"figures": STEADY, "revenue_growth_pct": [0], "wacc_pct": 8}
    assert client.post("/api/semantic/query/value-company", json=body).json()["before"]["enterprise_value"] == 937.5
    refused = client.post("/api/semantic/query/value-company", json={**body, "terminal_growth_pct": 9})
    assert refused.status_code == 422 and "wacc must stay above" in refused.text
