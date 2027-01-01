"""Calculations: the language, the evaluation and what a result says (spec calculation-workbench, slice 1). The values of
Alpha, Beta and Gamma are those of the spec's acceptance table."""

from __future__ import annotations

import json

import pytest

from arp.checks import formulas
from arp.core.rule_formula import Fact, FormulaError, FormulaField, calculate, parse, parse_calculation, write_calculation
from arp.domains.argus.calculations.model import Calculation, Cell, Group, Result, Share, read_way
from arp.domains.argus.calculations.solve import solve

SHARE = FormulaField("share", "Renewable share", "number", percent=True)
CHANGE = FormulaField("change", "Emissions change", "number", percent=True)
BY_INDUSTRY = FormulaField("by_industry", "Revenue by industry", "text")
FIELDS = [
    FormulaField("ren", "Renewable energy", "number", "MWh"), FormulaField("fos", "Fossil energy", "number", "MWh"),
    FormulaField("nuc", "Nuclear energy", "number", "MWh"), FormulaField("unv", "Unverified grid power", "number", "MWh"),
    FormulaField("tot", "Total energy use", "number", "MWh"), FormulaField("em", "Target emissions", "number", "t"),
    FormulaField("base", "Base year", "number"), FormulaField("rev", "Total revenue", "number", "EUR"),
    FormulaField("seg", "Segment revenue", "number", "EUR"), FormulaField("ok", "Plan approved", "yes_no"),
    FormulaField("day", "Report date", "date"), SHARE, CHANGE, BY_INDUSTRY,
]
INDUSTRY = Group("Industry", ("Energy trading", "Power generation"))
W1 = "[Renewable energy] / [Total energy use] * 100"
ALL = "[Renewable energy] + [Fossil energy] + [Nuclear energy] + [Unverified grid power]"
W2 = f"All energy = {ALL}\n[Renewable energy] / [All energy] * 100"
E = "([Target emissions] / value_in([Target emissions], [Base year]) - 1) * 100"
S = "shares([Segment revenue], [Industry], [Total revenue])"


def _cells(year=2025, unit="MWh", **values) -> list[Cell]:
    return [Cell(field_id, year, value, unit) for field_id, value in values.items()]


ALPHA = [*_cells(ren=2_073_773, fos=2_622_126, nuc=8_044, unv=17_270), Cell("share", 2025, 43.9, "%")]
BETA = _cells(ren=1_260_860, tot=5_263_457)
GAMMA = [Cell("em", 2005, 145_868_723, "t"), Cell("em", 2025, 45_935_629, "t")]
PARTS = {"Offshore": 1_083, "Onshore": 2_638, "Flexible": 1_185, "Phaseout": 754, "Trading": 11_965}
ANSWERS = {"Trading": "Energy trading", **dict.fromkeys(("Offshore", "Onshore", "Flexible", "Phaseout"), "Power generation")}


def _segments(parts=PARTS, total=17_628, run_id="r1", status="approved") -> list[Cell]:
    rows = [Cell("seg", 2025, value, "EUR million", status, f"segment:{name}", run_id=run_id) for name, value in parts.items()]
    return [*rows, Cell("rev", 2025, total, "EUR million")]


def _solve(ways: list[str] | str, cells: list[Cell], result=SHARE, *, answers=None, scope=None) -> Result:
    ways = [read_way(w, result, FIELDS, INDUSTRY) for w in ([ways] if isinstance(ways, str) else ways)]
    return solve(Calculation(result, FIELDS, ways, scope, INDUSTRY), cells, 2025, answers)


# --- the language ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, message, span", [
    (" \n ", "Write a formula.", (0, 0)),
    ("[Renewable energy] > 1", "Renewable share needs a number.", (0, 22)),
    ("[Renewable energy] <= 1", "Renewable share needs a number.", (0, 23)),
    ("1 + yes", "Both sides must be of the same kind.", (0, 7)),
    ("found([Fossil energy])", "Renewable share needs a number.", (0, 22)),
    ('answer("x?")', "A calculation cannot ask the report.", (0, 12)),
    (f"{ALL}\n[Renewable energy] * 100", "Give every line but the last a name, for example Total = …", (0, len(ALL))),
    ("[A] = 1\n2", "Give every line but the last a name, for example Total = …", (0, 7)),
    ("A = 1", "The last line gives the result. Write it without a name.", (0, 1)),
    ("A = 1\n a = 2\n[A]", "“a” is already used. Choose another name.", (7, 8)),
    ("base year = 1\n2", "“base year” is already used. Choose another name.", (0, 9)),
    ("x" * 61 + " = 1\n2", f"“{'x' * 61}” does not fit here.", (0, 61)),
    ("= [Fossil energy]", "“=” does not fit here.", (0, 1)),
    ("A = [Fossil energy] +\n[A]", "The formula is not finished.", (21, 21)),
    ("A = [B]\nB = 1\n[A]", "No field “B” in this schema.", (4, 7)),  # a line reads only the lines before it
    ("[Hydro power]\n", "No field “Hydro power” in this schema.", (0, 13)),
    ("A = 1\nyear_before([A])", "Write year_before([Field]).", (6, 22)),
    ("[Plan approved] * 2", "Both sides must be of the same kind.", (0, 19)),
    ("[Revenue by industry] * 2", "Both sides must be of the same kind.", (0, 25)),
    ("[Plan approved]", "Renewable share needs a number.", (0, 15)),
    ("[Report date] * 2", "Report date is a date. Compare it with a date, or write year([Report date]).", (0, 13)),
    ("if([Plan approved], [Renewable energy] > 1, 2)", "Both sides must be of the same kind.", (0, 46)),
    ("if([Plan approved], [Plan approved], 2)", "Both sides must be of the same kind.", (0, 39)),
    ("if([Plan approved] = 1, 1, 2)", "Both sides must be of the same kind.", (3, 22)),
    ('if([Plan approved], "high", "low")', "Renewable share needs a number.", (0, 34)),
    ("if(falls([Fossil energy], 3), 1, 2)", "falls cannot be used here.", (3, 8)),
    ("rises([Fossil energy], 3)", "rises cannot be used here.", (0, 5)),
    ('peer_rank([Total revenue]) * 2', "peer_rank cannot be used here.", (0, 9)),
    ('lookup([Total revenue]) * 2', 'Write lookup("Table", key) or lookup("Limit").', (0, 23)),
    ('if(answer("x?"), 1, 2)', "A calculation cannot ask the report.", (3, 15)),
    ("if([Renewable share] > 1, 1, 2)", "A calculation cannot read its own result.", (3, 20)),
    ('"a"', "Renewable share needs a number.", (0, 3)),
    ("year_before([Renewable share])", "A calculation cannot read its own result.", (12, 29)),
    ("value_in([Renewable share], 2020)", "A calculation cannot read its own result.", (9, 26)),
    ("value_in([Base year])", "Write value_in([Field], [Base year]).", (0, 21)),
    ('value_in([Base year], "a")', "Write value_in([Field], [Base year]).", (0, 26)),
    ("shares([Segment revenue], [Total revenue])", "Write shares([Parts], [Group], [Total]).", (0, 42)),
    ("shares([Segment revenue], [Sector], [Total revenue])", "Write shares([Parts], [Group], [Total]).", (26, 34)),
    (f"1 + {S}", "shares(…) must be the whole last line.", (4, 4 + len(S))),
    (f"A = {S}\n[A]", "shares(…) must be the whole last line.", (4, 4 + len(S))),
    (S, "Renewable share needs a number.", (0, len(S))),
    ("[Renewable energy]", "The result is in MWh, not in %.", (0, 18)),
    ("A = [Renewable energy] + [Total revenue]\n[A] / [A]", "Renewable energy is in MWh, Total revenue is in EUR. ARP cannot compare them.", (4, 40)),
    ("A = [Renewable energy]\n[A] + value_in([Total revenue], [Base year])",
     "A is in MWh, Total revenue in Base year is in EUR. ARP cannot compare them.", (23, 67)),
    ("1+1-" * 499 + "1", "The formula is too long. Split it into two rules.", (0, 1997)),  # short enough, but too deep as a tree
    ("1 + " * 500 + "1", "The formula is too long. Split it into two rules.", (0, 2001)),
])
def test_the_one_mistake_shown(text, message, span):  # AC-7, AC-8
    with pytest.raises(FormulaError) as error:
        read_way(text, SHARE, FIELDS, INDUSTRY)
    assert (error.value.message, (error.value.start, error.value.end)) == (message, span)


def test_shares_and_text_fields_belong_together():
    with pytest.raises(FormulaError, match="Revenue by industry needs a text."):
        read_way("1 + 1", BY_INDUSTRY, FIELDS)
    with pytest.raises(FormulaError, match=r"Segment revenue is in EUR, Total energy use is in MWh"):
        read_way("shares([Segment revenue], [Industry], [Total energy use])", BY_INDUSTRY, FIELDS, INDUSTRY)


@pytest.mark.parametrize("text, written", [
    ("  all  = [renewable energy]+[fos]\r\n\r\n([ALL]) ÷ value_in([em], [base]+1)",
     "all = [Renewable energy] + [Fossil energy]\n[all] / value_in([Target emissions], [Base year] + 1)"),
    ("shares([seg], [industry], [rev])", S),
])
def test_a_calculation_is_written_back_as_text(text, written):
    result = BY_INDUSTRY if "shares" in text else FormulaField("x", "Any", "number")
    tree = parse_calculation(text, FIELDS, result, "Industry")
    assert write_calculation(tree, FIELDS) == written
    assert json.loads(json.dumps(tree)) == parse_calculation(written, FIELDS, result, "Industry")


def test_a_rule_gets_none_of_the_new_parts():  # AC-81
    rule = [FormulaField("s1", "Scope 1", "number", "tCO2e")]
    for text, message in [
        ("[Scope 1] + 2", "This gives a number. Compare it with something, for example <= 100."),
        ("value_in([Scope 1], 2020) > 1", "“value_in” is not a function. Field names stand in [ ]."),
        ("shares([Scope 1], [Scope 1], [Scope 1]) > 1", "“shares” is not a function. Field names stand in [ ]."),
        ("A = 1\n[Scope 1] > 1", "“A” is not a function. Field names stand in [ ]."),
    ]:
        with pytest.raises(FormulaError) as error:
            parse(text, rule)
        assert error.value.message == message


def test_many_steps_are_no_deep_recursion():
    steps = [f"s{n}=[s{n - 1}]" for n in range(1, 160)]
    tree = parse_calculation("\n".join(["s0=7", *steps, "[s159]"]), FIELDS, FormulaField("x", "Any", "number"))
    assert calculate(tree, FIELDS, lambda read: [], 2025).value == Fact(7)


REDUCTION = "(1 - (1 - [a] / 100) ^ (1 / ([c] - [b]))) * 100"
ACTUAL = "(1 - ([b] / [a]) ^ (1 / (2025 - [c]))) * 100"
PATH = "Path = [a] * (1 - [b] / 100 * (2025 - [c]) / ([d] - [c]))\n([e] / [Path] - 1) * 100"


@pytest.mark.parametrize("formula, text, values, factor", [  # the examples of tests/test_computed_fields.py
    ("sum", "[a] + [b]", (80, 30), None),
    ("ratio_pct", "[a] / [b] * 100", (60, 100), None),
    ("difference", "[a] - [b]", (100, 60), None),
    ("quotient", "[a] / [b] * 100 / 8784", (4_392_000, 1_000), 100 / 8784),
    ("annual_reduction_pct", REDUCTION, (50, 2020, 2030), None),
    ("actual_reduction_pct", ACTUAL, (100, 80, 2020), None),
    ("path_gap_pct", PATH, (100, 50, 2020, 2030, 80), None),
])
def test_the_formulas_of_computed_fields_can_be_written(formula, text, values, factor):  # AC-10
    fields = [FormulaField(i, i, "number") for i in "abcde"]
    given = dict(zip("abcde", values, strict=False))
    tree = parse_calculation(text, fields, FormulaField("x", "Any", "number"))
    got = calculate(tree, fields, lambda read: [Fact(given[read.field_id])], 2025).value.value
    assert got == pytest.approx(formulas.apply(formula, values, factor=factor, row_year=2025), abs=1e-9)


# --- results -----------------------------------------------------------------------------------------------------

def test_a_value_with_its_worked_formula():  # the values of AC-1
    got = _solve(W1, BETA)
    assert (got.state, got.reason, got.way, got.unit, got.worked) == ("calculated", None, 1, "%", "1,260,860 ÷ 5,263,457 × 100 = 23.955")
    assert got.value == pytest.approx(23.955, abs=0.001)
    assert [(i.name, i.cell.value) for i in got.inputs] == [("Renewable energy", 1_260_860), ("Total energy use", 5_263_457)]


def test_the_next_way_is_tried_when_an_input_is_missing():  # the values of AC-2, AC-3, AC-4
    alone = _solve(W1, ALPHA)
    assert (alone.state, alone.reason, alone.value, alone.way, alone.printed) == ("missing", "Missing: Total energy use", None, None, 43.9)
    got = _solve([W1, W2], ALPHA)
    assert (got.way, got.printed, got.gap) == (2, 43.9, 0.02) and got.value == pytest.approx(43.9246, abs=0.001)
    assert got.worked == "All energy = 2,073,773 + 2,622,126 + 8,044 + 17,270\n2,073,773 ÷ 4,721,213 × 100 = 43.9246"
    assert _solve([W1, W2], []).reason == "Missing: Renewable energy, Total energy use"
    assert _solve([W2, W1], []).reason == "Missing: Renewable energy, Total energy use"
    assert _solve(["[Total energy use] / [Total energy use] / 0", W2], ALPHA + BETA).reason == "Division by zero."  # no reason to look further


def _any(text: str, *cells: Cell) -> Result:
    return _solve(text, list(cells), FormulaField("n", "Any", "number"))


APPROVED, REFUSED = Cell("ok", 2025, True), Cell("ok", 2025, False)


def test_only_the_chosen_part_of_an_if_is_read():
    text = "if([Plan approved], [Renewable energy] + 1, [Fossil energy]) * 2"
    got = _any(text, APPROVED, *_cells(ren=10))
    assert (got.state, got.value, got.worked) == ("calculated", 22, "(10 + 1) × 2 = 22")
    assert [i.name for i in got.inputs] == ["Plan approved", "Renewable energy"]
    assert _any(text, REFUSED, *_cells(ren=10)).reason == "Missing: Fossil energy"
    assert _any(text, *_cells(ren=10)).reason == "Missing: Plan approved"
    none = _any("if([Plan approved], 1)", REFUSED)
    assert (none.state, none.reason) == ("refused", "No case applies.")


def test_a_step_of_the_part_that_is_not_chosen_holds_nothing_back():
    text = "Twice = [Fossil energy] * 2\nMore = [Twice] + 1\nLess = [Renewable energy] - 1\nif([Plan approved], [Less], [More])"
    still_open = Cell("fos", 2025, 5, "MWh", "needs_you")
    got = _any(text, APPROVED, still_open, *_cells(ren=10))
    assert (got.state, got.worked) == ("calculated", "Less = 10 - 1\n9 = 9")
    assert [i.name for i in got.inputs] == ["Renewable energy", "Plan approved"]
    other = _any(text, REFUSED, still_open, *_cells(ren=10))
    assert (other.state, other.worked) == ("waiting", "Twice = 5 × 2\nMore = 10 + 1\n11 = 11")


@pytest.mark.parametrize("n, plan", [(1, APPROVED), (2, REFUSED)])
def test_at_least_reads_no_further_once_it_is_settled(n, plan):
    got = _any(f"if(at_least({n}, [Plan approved], [Fossil energy] > 1), 1, 2)", plan, Cell("fos", 2025, 5, "MWh", "needs_you"))
    assert (got.state, got.value, [i.name for i in got.inputs]) == ("calculated", n, ["Plan approved"])


@pytest.mark.parametrize("text, cells, value, worked", [
    ("max([Renewable energy], 600) * 0.4", _cells(ren=1000), 400, "max(1,000, 600) × 0.4 = 400"),
    ("min([Renewable energy], -5) + 1", _cells(ren=1000), -4, "min(1,000, -5) + 1 = -4"),
    ("year([Report date]) - [Base year]", [Cell("day", 2025, "2025-03-31"), Cell("base", 2025, 2019)], 6, 'year("2025-03-31") - 2,019 = 6'),
    ('if([Revenue by industry] = "coal", 1, 2)', [Cell("by_industry", 2025, "Coal")], 1, "1 = 1"),
    ('if(contains([Revenue by industry], "oil", "coal"), 1, 2)', [Cell("by_industry", 2025, "Gas")], 2, "2 = 2"),
    ('if([Report date] >= "2025-01-01", 1, 2)', [Cell("day", 2025, "2024-12-31")], 2, "2 = 2"),
    ("if(at_least(1, [Plan approved], [Renewable energy] > 5), 1, 2)", _cells(ren=6), 1, "1 = 1"),
    ("if(found([Renewable energy]), 1, 2)", _cells(ren=6), 1, "1 = 1"),
    ("if(found([Renewable energy]), 1, 2)", _cells(ren=None), 2, "2 = 2"),  # the report was read and does not give it
])
def test_the_new_functions_in_a_calculation(text, cells, value, worked):
    got = _any(text, *cells)
    assert (got.value, got.worked) == (value, worked)


LEVEL_OF = FormulaField("lvl", "Energy level", "text")
CLASS_OF = FormulaField("cls", "Energy class", "text", choices=("High", "medium", "low"))
OVER = FormulaField("over", "Over limit", "yes_no")
LEVELS = 'if([Renewable energy] > 25, "high", if([Renewable energy] > 5, "medium", "low"))'


@pytest.mark.parametrize("text, cells, value, worked", [
    (LEVELS, _cells(ren=30), "high", "high, because 30 > 25"),
    (LEVELS, _cells(ren=10), "medium", "medium, because 10 > 5"),
    (LEVELS, _cells(ren=3), "low", "low, because not 3 > 5"),
    (f"Level = {LEVELS}\n[Level]", _cells(ren=3), "low", "Level = low, because not 3 > 5\nlow"),
    ('if([Plan approved] or [Renewable energy] > 5, "a", "b")', [REFUSED, *_cells(ren=3)], "b", "b, because not (no = yes or 3 > 5)"),
    ('if([Plan approved] or [Renewable energy] > 5, "a", "b")', [APPROVED], "a", "a, because yes = yes"),  # the first part settles it
    ('if([Renewable energy] > 1, [Revenue by industry], "b")', [*_cells(ren=3), Cell("by_industry", 2025, "Coal")], "Coal", "Coal, because 3 > 1"),
])
def test_a_level_says_what_decided_it(text, cells, value, worked):  # the values of AC-23
    got = _solve(text, cells, LEVEL_OF)
    assert (got.state, got.value, got.unit, got.worked, got.gap) == ("calculated", value, None, worked, None)


@pytest.mark.parametrize("text, cells, value, worked", [
    ("[Renewable energy] > 25", _cells(ren=30), True, "30 > 25: yes"),
    ("[Renewable energy] > 25", _cells(ren=3), False, "3 > 25: no"),
    ("-5 < [Renewable energy] < 25", _cells(ren=-3), True, "-5 < -3 < 25: yes"),
    ("[Plan approved] = yes", [APPROVED], True, "yes = yes: yes"),
    ("[Plan approved]", [APPROVED], True, "yes"),
    ("not ([Plan approved] and [Renewable energy] > 5)", [APPROVED, *_cells(ren=3)], True, "not (yes = yes and 3 > 5): yes"),
    ("[Plan approved] or [Renewable energy] > 5", _cells(ren=6), True, "not found or 6 > 5: yes"),
    ('[Revenue by industry] = "coal"', [Cell("by_industry", 2025, "Coal")], True, '"Coal" = "coal": yes'),
    ('[Report date] >= "2025-01-01"', [Cell("day", 2025, "2025-03-31")], True, '"2025-03-31" >= "2025-01-01": yes'),
    ('contains([Revenue by industry], "oil", "coal")', [Cell("by_industry", 2025, "Coal mines")], True, 'contains("Coal mines", "oil", "coal"): yes'),
    ("found([Renewable energy])", _cells(ren=1000), True, "found(1,000): yes"),
    ("found([Renewable energy])", [], False, "found(not found): no"),
    ("found([Renewable energy])", [Cell("ren", 2025, 5)], True, 'found("Renewable energy: the value has no unit."): yes'),
    ("about([Renewable energy], 100, 2 %)", _cells(ren=101), True, "about(101, 100, 2 %): yes"),
    ("at_least(2, [Plan approved], [Renewable energy] > 5, [Fossil energy] > 5)", [APPROVED, *_cells(ren=6)], True,
     "2 of 3 hold, at least 2 needed: yes"),
    ("at_least(1, [Plan approved], [Renewable energy] > 5) and [Base year] > 1", [APPROVED, *_cells(ren=6, base=2)], True,
     "(1 of 2 hold, at least 1 needed) and 2 > 1: yes"),
    ("if([Plan approved], [Renewable energy] > 5, no)", [APPROVED, *_cells(ren=6)], True, "6 > 5: yes"),
    ("if([Renewable energy] > 5, yes, no)", _cells(ren=3), False, "no, because not 3 > 5"),
    ("Much = [Renewable energy] > 5\n[Much] and [Plan approved]", [APPROVED, *_cells(ren=6)], True, "Much = 6 > 5: yes\nyes and yes = yes: yes"),
])
def test_a_yes_or_no_shows_its_condition(text, cells, value, worked):  # the values of AC-25, AC-28b
    got = _solve(text, cells, OVER)
    assert (got.value, got.unit, got.worked) == (value, None, worked)


def test_a_level_of_a_list_of_choices():  # AC-26
    for text in (LEVELS, f"Level = {LEVELS}\n[Level]"):
        assert _solve(text, _cells(ren=30), CLASS_OF).value == "High"  # as the field writes it
        with pytest.raises(FormulaError, match="^“very high” is not a choice of Energy class.$"):
            read_way(text.replace('"high"', '"very high"'), CLASS_OF, FIELDS)
    with pytest.raises(FormulaError, match="^“shares” does not fit here.$"):
        read_way(S, CLASS_OF, FIELDS, INDUSTRY)


@pytest.mark.parametrize("text, result, message", [
    ("[Renewable energy] > 25", SHARE, "Renewable share needs a number."),
    ("[Renewable energy]", OVER, "Over limit needs yes or no."),
    ("[Renewable energy]", LEVEL_OF, "Energy level needs a text."),
])
def test_the_last_line_gives_what_the_field_holds(text, result, message):  # AC-27
    with pytest.raises(FormulaError) as error:
        read_way(text, result, FIELDS)
    assert error.value.message == message


def test_values_of_other_years():  # the values of AC-5, AC-6
    assert _solve(E.replace("[Base year]", "2005"), GAMMA, CHANGE).value == pytest.approx(-68.509, abs=0.001)
    assert _solve(E, GAMMA, CHANGE).reason == "Missing: Base year"
    assert _solve("value_in([Target emissions], 2001) / year_before([Target emissions])", GAMMA, CHANGE).reason == \
        "Missing: Target emissions 2001, Target emissions 2024"
    for year in ("20.5", "1899", "2101"):
        got = _solve(f"value_in([Target emissions], {year}) / [Target emissions]", GAMMA, CHANGE)
        assert (got.state, got.reason, got.value) == ("refused", f"{year} is not a year.", None)


def test_units_are_converted():  # the values of AC-9
    assert _solve(W1, [*BETA[:1], Cell("tot", 2025, 5_263.457, "GWh")]).value == pytest.approx(23.955, abs=0.001)
    millions = FormulaField("m", "Any", "number", "EUR million")
    assert (got := _solve("[Total revenue] * 2", [Cell("rev", 2025, 3, "€ billion")], millions)).value == 6000 and got.unit == "EUR million"
    per_unit = FormulaField("i", "Any", "number", "EUR million/GWh")
    assert _solve("[Total revenue] / [Total energy use]", [Cell("rev", 2025, 8, "EUR million"), *_cells(tot=4_000)], per_unit).value == pytest.approx(2)
    unknown = _solve("[Total revenue] + [Segment revenue]", [Cell("rev", 2025, 3, "crowns"), Cell("seg", 2025, 3, "EUR")], millions)
    assert (unknown.state, unknown.reason) == ("refused", "Units differ: crowns and EUR.")
    assert _solve("[Total revenue]", [Cell("rev", 2025, 3, "crowns")], millions).reason == "The result is in crowns, not in EUR."
    assert (free := _solve("[Total revenue]", [Cell("rev", 2025, 3, "EUR million")], FormulaField("n", "Any", "number"))).unit == "EUR"
    assert free.value == 3e6


def test_a_printed_value_in_another_unit_is_compared():
    millions = FormulaField("m", "Any", "number", "EUR million")
    revenue = Cell("rev", 2025, 3_000, "EUR million")
    got = _solve("[Total revenue]", [revenue, Cell("m", 2025, 2.9, "EUR billion")], millions)
    assert (got.printed, got.gap, got.printed_unit) == (2900, 100, None)  # converted: it is in the result's unit
    other = _solve("[Total revenue]", [revenue, Cell("m", 2025, 2.9, "t")], millions)
    assert (other.printed, other.gap, other.printed_unit) == (2.9, None, "t")  # not convertible: it keeps its own unit
    bare = _solve("[Total revenue]", [revenue, Cell("m", 2025, 2.9)], millions)
    assert (bare.printed, bare.gap, bare.printed_unit) == (2.9, None, None)


@pytest.mark.parametrize("cells, state", [([], "missing"), ([Cell("rev", 2025, 3)], "refused")])
def test_a_printed_value_keeps_its_scale_without_a_result(cells, state):
    millions = FormulaField("m", "Any", "number", "EUR million")
    got = _solve("[Total revenue]", [*cells, Cell("m", 2025, 2.9, "EUR billion")], millions)
    assert (got.state, got.printed, got.unit, got.gap) == (state, 2900, "EUR million", None)


def test_a_printed_value_of_a_field_without_a_unit():
    free = FormulaField("n", "Any", "number")
    assert (got := _solve("[Total revenue]", [Cell("n", 2025, 3, "GWh")], free)).printed == 3000 and got.unit == "MWh"
    assert _solve("[Total revenue]", [Cell("rev", 2025, 1, "EUR"), Cell("n", 2025, 3, "GWh")], free).gap is None


def test_a_hidden_scale_refuses_the_result():
    got = _solve(W1, [BETA[0], Cell("tot", 2025, 5.2, "MWh", hidden_scale=True)])
    assert (got.state, got.reason) == ("refused", "Total energy use: the report states a scale that its unit lacks.")


def test_a_value_without_a_unit_refuses_the_result():  # AC-11e
    assert _solve("[Renewable energy] * 1", [Cell("ren", 2025, 5)], FormulaField("x", "Any", "number", "MWh")).reason == \
        "Renewable energy: the value has no unit."
    got = _solve("[Renewable energy] + [Fossil energy]", [Cell("ren", 2025, 5), Cell("fos", 2025, 3, "GWh")], FormulaField("x", "Any", "number"))
    assert (got.state, got.reason, got.value) == ("refused", "Renewable energy: the value has no unit.", None)
    fields = [SHARE, *FIELDS[:-3]]
    way = read_way("[Renewable share] * [Base year]", FormulaField("x", "Any", "number"), fields)
    cells = [Cell("share", 2025, 50), Cell("base", 2025, 2020)]  # a percentage and a year need none
    assert solve(Calculation(FormulaField("x", "Any", "number"), fields, [way]), cells, 2025).state == "calculated"


def test_a_refused_input_comes_before_a_missing_one():  # AC-11f
    hidden = Cell("ren", 2025, 5.2, "MWh", hidden_scale=True)
    both = _solve([W1, "[Fossil energy] / [Nuclear energy]"], [hidden])
    assert (both.state, both.reason) == ("refused", "Renewable energy: the report states a scale that its unit lacks.")
    assert _solve(["[Fossil energy] / [Nuclear energy]", W1], [hidden]).reason == both.reason
    assert _solve(["[Fossil energy] / [Fossil energy]", W1, "[Unverified grid power] / [Renewable energy]"], [hidden]).reason == both.reason
    hidden_too = Cell("nuc", 2025, 1, "MWh", hidden_scale=True)
    assert _solve([W1, "[Nuclear energy] / [Nuclear energy]"], [hidden, hidden_too]).reason == both.reason  # the first refusal
    assert (last := _solve([W1, "[Fossil energy] / [Fossil energy] * 100"], [hidden, *_cells(fos=3)])).way == 2 and last.value == 100


def test_a_step_that_nobody_reads_does_not_hold_the_result_back():
    text = "Idle = [Fossil energy] + [Nuclear energy]\nHalf = [Renewable energy] / 2\n[Half] / [Total energy use] * 100"
    got = _solve(text, [*BETA, Cell("fos", 2025, 1, "MWh", "needs_you", "net")])
    assert (got.state, [i.name for i in got.inputs]) == ("calculated", ["Renewable energy", "Total energy use"])
    assert got.worked == "Half = 1,260,860 ÷ 2\n630,430 ÷ 5,263,457 × 100 = 11.9775"


def test_a_sum_leaves_out_what_is_missing():  # the values of AC-11d
    text = "sum_found([Renewable energy], [Fossil energy]) / [Total energy use] * 100"
    got = _solve([text, "1"], BETA)
    assert (got.way, got.worked) == (1, "1,260,860 ÷ 5,263,457 × 100 = 23.955")
    assert (got.state, got.reason) == ("waiting", "Waits for review of Fossil energy")
    assert _solve(text, [*BETA, *_cells(fos=140)]).worked == "(1,260,860 + 140) ÷ 5,263,457 × 100 = 23.9576"
    open_gap = _solve(text, [*BETA, Cell("fos", 2025, None, None, "unreviewed")])  # nobody confirmed that it is not in the report
    assert (open_gap.state, open_gap.reason) == ("waiting", "Waits for review of Fossil energy")


@pytest.mark.parametrize("other, state", [
    ([Cell("fos", 2025, None, None, "unreviewed")], "waiting"), ([], "waiting"), ([Cell("fos", 2025, None, None, "not_disclosed")], "calculated"),
])
def test_a_sum_waits_until_what_it_leaves_out_is_confirmed(other, state):  # AC-11g
    got = _solve("sum_found([Renewable energy], [Fossil energy])", [*_cells(ren=7), *other], FormulaField("x", "Any", "number", "MWh"))
    assert (got.value, got.state, got.reason) == (7, state, "Waits for review of Fossil energy" if state == "waiting" else None)


def test_a_result_waits_for_open_inputs_and_shows_its_value():
    got = _solve(W1, [Cell("ren", 2025, 1_260_860, "MWh", "needs_you"), Cell("tot", 2025, 5_263_457, "MWh", "unreviewed")])
    assert (got.state, got.reason) == ("waiting", "Waits for review of Renewable energy, Total energy use") and got.value


def test_scopes_that_differ_need_a_look():
    cells = [Cell("ren", 2025, 1, "MWh", "needs_you", "net"), Cell("tot", 2025, 2, "MWh", basis="gross")]
    assert (got := _solve(W1, cells)).state == "check" and got.reason == "Check scope: Renewable energy is net, Total energy use is gross."
    assert _solve(W1, cells, scope="Net").reason == "Check scope: Total energy use is gross, not Net."
    assert _solve(W1, [Cell("ren", 2025, 1, "MWh", basis="net"), Cell("tot", 2025, 2, "MWh")], scope="net").state == "calculated"


def test_rows_for_segments_are_read_as_a_total():  # the values of AC-11c
    text = "total([Segment revenue]) / [Total revenue] * 100"
    assert _solve(text, _segments()).worked == "17,625,000,000 ÷ 17,628,000,000 × 100 = 99.983"
    assert _solve("[Segment revenue] / [Total revenue]", _segments()).reason == "Several values for Segment revenue."
    assert _solve(text, _segments({})).reason == "Missing: Segment revenue"


def test_rows_of_one_run_count_the_newest_that_somebody_settled():
    newest, settled = _segments({"A": 1}, run_id="r3", status="unreviewed")[:1], _segments({"A": 5, "B": 6}, 11, "r2")
    rows = [*newest, *settled, *_segments({"A": 9}, run_id="r1")[:1]]
    text = "total([Segment revenue]) / [Total revenue] * 100"
    assert _solve(text, rows).value == 100
    assert [i.part for i in _solve(text, rows).inputs] == ["A", "B", None]
    assert _solve(text, [*newest, settled[-1]]).state == "waiting"


def test_shares_of_the_parts():  # the values of AC-12, AC-13
    got = _solve(S, _segments(), BY_INDUSTRY, answers=ANSWERS)
    assert (got.state, got.value, got.worked) == ("calculated", "Energy trading 67.9 %, Power generation 32.1 %", None)
    unanswered = _solve(S, _segments(), BY_INDUSTRY)
    assert (unanswered.state, unanswered.reason, unanswered.value) == ("check", "5 parts have no Industry.", "Not assigned 100.0 %")
    one = _solve(S, _segments(), BY_INDUSTRY, answers={**ANSWERS, "Onshore": "A choice that is gone"})
    assert one.reason == "1 part has no Industry."


def test_parts_that_do_not_add_up():
    over = _solve(S, _segments(total=15_000), BY_INDUSTRY, answers=ANSWERS)
    assert (over.state, over.reason) == ("check", "The parts add up to 117.5 % of Total revenue.")
    assert over.value == "Energy trading 67.9 %, Power generation 32.1 %"
    short = _solve(S, _segments(), BY_INDUSTRY, answers={**ANSWERS, "Phaseout": "Leave out"})
    assert short.reason == "The parts add up to 95.7 % of Total revenue."
    assert short.parts[-1] == Share("Not in a segment", pytest.approx(4.294, abs=0.001))
    assert _solve(S, _segments(total=0), BY_INDUSTRY, answers=ANSWERS).reason == "Division by zero."
    negative = _solve(S, _segments({**PARTS, "Phaseout": -754}), BY_INDUSTRY, answers=ANSWERS)
    assert (negative.state, negative.reason, negative.value) == ("refused", "Phaseout is negative.", None)


def test_the_name_of_a_part_leaves_out_its_industry_code():
    rows = [Cell("seg", 2025, 5, "EUR", basis="segment:Grid nace:35.13"), Cell("rev", 2025, 5, "EUR")]
    total = "All = [Total revenue]\nshares([Segment revenue], [Industry], [All])"
    assert _solve(total, rows, BY_INDUSTRY, answers={"Grid": "Power generation"}).value == "Power generation 100.0 %"


def test_the_worked_formula_keeps_signs_and_order_readable():
    any_number = FormulaField("x", "Any", "number")
    cells = _cells(ren=-2, fos=5)
    assert _solve("abs([Renewable energy]) - -[Fossil energy] * 3", cells, any_number).worked == "abs(-2) - -5 × 3 = 17"
    assert _solve("[Fossil energy] - sum_found([Renewable energy], [Nuclear energy])", cells, any_number).worked == "5 - (-2) = 7"
    assert _solve("[Fossil energy] - ([Renewable energy] - 1.23456)", cells, any_number).worked == "5 - ((-2) - 1.23456) = 8.2346"


def test_the_worked_formula_shows_typed_numbers_and_the_change_of_scale():  # AC-11h
    millions = FormulaField("m", "Any", "number", "EUR million")
    assert _solve("[Total revenue] * 2", [Cell("rev", 2025, 3, "EUR million")], millions).worked == "3,000,000 × 2 = 6,000,000 EUR = 6 EUR million"
    assert "× 0.00025" in _solve("[Total revenue] * 0.00025", [Cell("rev", 2025, 3, "EUR million")], millions).worked
    assert _solve("[Renewable energy] * 0.00025", _cells(ren=4_000), FormulaField("x", "Any", "number")).worked == "4,000 × 0.00025 = 1"
    assert _solve("[Base year] * 1000000", [Cell("base", 2025, 2)], FormulaField("x", "Any", "number")).worked == "2 × 1,000,000 = 2,000,000"
