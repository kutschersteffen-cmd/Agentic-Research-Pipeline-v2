"""The formula language against the values read by hand from company reports (spec calculation-workbench, AC-11 and AC-11b)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from arp.core.rule_formula import FormulaField
from arp.domains.argus.calculations.model import Calculation, Cell, Group, Result, read_way
from arp.domains.argus.calculations.solve import solve

TRIAL = json.loads((Path(__file__).parent / "fixtures" / "calculation_trial.json").read_text(encoding="utf-8"))["calculations"]
CHECKS = [c for c in TRIAL if "check:" in c["id"]]
WITHIN = 0.05 + 1e-9


def _solved(trial: dict) -> Result:
    units = {i["field"]: i["unit"] for i in trial["inputs"]}
    fields = [*(FormulaField(name, name, "number", unit) for name, unit in units.items()), FormulaField("Base year", "Base year", "number")]
    answers = trial.get("answers", {})
    group = Group("Industry", tuple(sorted(set(answers.values()) - {"Not assigned"}))) if answers else None
    result = FormulaField("result", "Result", "text") if answers else FormulaField("result", "Result", "number", trial["result_unit"])
    way = read_way(trial["formula"], result, fields, group)
    cells = [Cell(i["field"], i["year"], i["value"], i["unit"], basis=f"segment:{i['part']}" if "part" in i else None) for i in trial["inputs"]]
    return solve(Calculation(result, fields, [way], group=group), cells, trial["year"], answers)


def test_the_trial_has_28_calculations_and_7_checks():
    assert (len(TRIAL), len(CHECKS)) == (35, 7)
    assert [c["id"] for c in TRIAL if c["expected"] is None] == ["aep 14", "segro 55"]
    assert [c["expected"] for c in CHECKS] == [43.9, 24.0, 15.9, 92.3, 48.2, -11.2, 55.5]


@pytest.mark.parametrize("trial", TRIAL, ids=lambda c: c["id"])
def test_a_formula_gives_the_value_of_the_trial(trial):
    got, expected = _solved(trial), trial["expected"]
    if expected is None:
        assert (got.state, got.value) == ("missing", None)
    elif isinstance(expected, dict):
        shares = {s.name: s.share for s in got.parts}
        assert {name: shares.get(name) for name in expected} == pytest.approx(expected, abs=WITHIN)
        assert set(shares) - set(expected) <= {"Not in a segment"}  # the trial names no rest for `conocophillips 82`
    else:
        assert got.value == pytest.approx(expected, abs=WITHIN)
