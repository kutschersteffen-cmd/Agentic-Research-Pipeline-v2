"""Calculations, slice 6 (spec calculation-workbench, "Values per object"): which row of an object field a formula reads.
The values of `Q`, the spec's project with Alpha, Beta and Gamma, enter the engine as cells."""

from __future__ import annotations

import pytest

from arp.core.rule_formula import FormulaField
from arp.domains.argus.calculations.model import Calculation, Cell, Choice, ObjectField, OwnCase, Result, read_way
from arp.domains.argus.calculations.solve import fingerprint, solve

GREEN = FormulaField("green", "Green share", "number", percent=True)
CHANGE = FormulaField("tchange", "Target change", "number", percent=True)
AIMED = FormulaField("aimed", "Aligned share", "number", percent=True)
USED = FormulaField("used", "Scope 2 used", "number", "t")
BASE_YEAR = FormulaField("by", "Base year", "number")
FIELDS = [BASE_YEAR, 
    FormulaField("e_total", "Energy total", "number", "MWh"), FormulaField("e_ren", "Energy renewable", "number", "MWh"),
    FormulaField("s2", "Scope 2", "number", "t"), FormulaField("base", "Base level", "number", "t"), FormulaField("cur", "Current level", "number", "t"),
    FormulaField("aligned", "Aligned amount", "number", "EUR"), FormulaField("whole", "Total amount", "number", "EUR"),
    FormulaField("plain", "Plain number", "number", "MWh"), GREEN, CHANGE, AIMED, USED,
]
ENERGY = ObjectField("energy", "Energy use", {"level": ("group", "segment")})
OBJECTS = {
    "e_total": ENERGY, "e_ren": ENERGY, "s2": ObjectField("emissions", "Emissions", {"level": ("group", "segment"), "s2": ("location", "market")}),
    "base": ObjectField("target", "Climate target", {"net": ("gross", "net")}), "cur": ObjectField("target", "Climate target", {"net": ("gross", "net")}),
    "by": ENERGY, "aligned": ObjectField("taxonomy", "Taxonomy figure", {}), "whole": ObjectField("taxonomy", "Taxonomy figure", {}),
}
G = "[Energy renewable] / [Energy total] * 100"
T = "([Current level] / [Base level] - 1) * 100"
X = "[Aligned amount] / [Total amount] * 100"


def row(field_id: str, value, name: str, *answers: str, slug: str | None = None, year: int = 2025, run: str = "r1", status="approved", unit=None) -> Cell:
    """A row of an object; `answers` as `level=group`."""
    kind = OBJECTS[field_id].type_id
    slug = slug or name.lower().replace(" ", "-")
    unit = unit or {"aligned": "EUR", "whole": "EUR", "s2": "t", "base": "t", "cur": "t"}.get(field_id, "MWh")
    return Cell(field_id, year, value, unit, status, ":".join(["object", kind, slug, *answers]), False, run, f"{run}/{field_id}/{slug}/{'/'.join(answers)}", name)


def alpha() -> list[Cell]:
    return [
        row("e_total", 400, "Alpha SE", "level=group"), row("e_ren", 100, "Alpha SE", "level=group"),
        row("s2", 50, "Alpha SE", "level=group", "s2=location"), row("s2", 20, "Alpha SE", "level=group", "s2=market"),
        row("e_total", 300, "Power", "level=segment"), row("e_ren", 90, "Power", "level=segment"),
        row("aligned", 10, "Turnover"), row("whole", 100, "Turnover"), row("aligned", 30, "CapEx"), row("whole", 120, "CapEx"),
    ]


def beta(net: str | None = None) -> list[Cell]:
    n = (f"net={net}",) if net else ()
    return [row("base", 200, "Scope 1 and 2 target 2030", *n), row("cur", 160, "Scope 1 and 2 target 2030", *n),
            row("base", 1000, "Scope 3 target 2030", *n), row("cur", 900, "Scope 3 target 2030", *n)]


GAMMA = [row("base", 100, "A"), row("cur", 50, "B")]


def run(text: str, cells: list[Cell], result=GREEN, *, figures=None, objects=None, case=None, year=2025, alternatives=None) -> Result:
    way = read_way(text, result, FIELDS)
    calculation = Calculation(result, FIELDS, [way], None, None, OBJECTS, figures or {}, objects or {})
    return solve(calculation, cells, year, None, case, alternatives)


def test_a_group_row_is_read_by_default_and_each_input_says_which_object():  # AC-90
    made = run(G, alpha())
    assert (made.state, made.value) == ("calculated", 25)
    assert [(i.object, dict(i.answers)) for i in made.inputs] == [("Alpha SE", {"level": "group"})] * 2
    assert [(o.type_id, o.name, o.options, o.chosen) for o in made.objects] == [("energy", "Energy use", ("Alpha SE",), "Alpha SE")]


def test_figures_choose_another_answer():  # AC-91
    made = run(G, alpha(), figures={"level": "segment"})
    assert (made.state, made.value) == ("calculated", 30)
    assert {i.object for i in made.inputs} == {"Power"}


def test_a_key_without_an_entry_needs_a_choice():  # AC-92
    a = run("[Scope 2]", alpha(), USED)
    assert (a.state, a.reason) == ("refused", "Scope 2 has values for location and market. Choose one.")
    b = run("[Scope 2]", alpha(), USED, figures={"s2": "market"})
    assert (b.state, b.value) == ("calculated", 20)


def test_a_row_without_an_answer_needs_a_look():  # AC-93
    cells = [row("e_total", 400, "Alpha SE"), row("e_ren", 100, "Alpha SE", "level=group")]
    made = run(G, cells)
    assert (made.state, made.value, made.reason) == ("check", 25, "Energy total: the report does not say level.")


def test_a_target_without_net_is_counted_as_gross_and_says_so():  # AC-94
    cells = [*beta()[:2]]
    made = run(T, cells, CHANGE)
    assert (made.state, made.value, made.reason) == ("calculated", pytest.approx(-20), None)
    assert [(dict(i.answers), dict(i.assumed)) for i in made.inputs] == [({}, {"net": "gross"})] * 2
    net = run(T, [*beta("net")[:2]], CHANGE)  # an answer `net` is not the default `gross`
    assert net.state == "missing"
    assert run(T, [*beta("net")[:2]], CHANGE, figures={"net": "net"}).value == pytest.approx(-20)


def test_two_objects_with_everything_are_a_choice_nobody_made():  # AC-95
    made = run(T, beta(), CHANGE)
    assert (made.state, made.reason) == ("refused", "Several objects of Climate target: Scope 1 and 2 target 2030, Scope 3 target 2030. Choose one.")
    assert (made.objects[0].options, made.objects[0].chosen) == (("Scope 1 and 2 target 2030", "Scope 3 target 2030"), None)


def test_the_object_that_lacks_the_fewest_counts_and_what_it_lacks_is_missing():  # AC-96
    made = run(T, GAMMA, CHANGE)
    assert (made.state, made.reason) == ("missing", "Missing: Current level")
    assert (made.objects[0].options, made.objects[0].chosen) == (("A", "B"), "A")


def test_a_tie_is_refused_where_the_way_would_still_give_a_value():  # AC-115
    made = run("sum_found([Base level], [Current level])", GAMMA, USED)
    assert (made.state, made.reason) == ("refused", "Several objects of Climate target: A, B. Choose one.")


def test_a_field_with_no_row_of_any_object_leaves_every_object_lacking_it():  # AC-96, a read that stands on no row
    two = [row("base", 100, "A"), row("base", 200, "B")]
    made = run(T, two, CHANGE)
    assert (made.state, made.reason) == ("missing", "Missing: Current level")
    own = [*two, Cell("cur", 2025, 50, "t", "approved", None, False, "r1", "r1/cur")]  # its own cell has a value: nothing lacks
    assert run(T, own, CHANGE).reason == "Several objects of Climate target: A, B. Choose one."


def test_a_year_that_comes_from_a_field_of_objects_is_read_from_the_row_chosen():  # value_in with an object field as the year
    cells = [Cell("by", 2025, 2020, None, "approved", "object:energy:alpha-se:level=group", False, "r1", "r1/by", "Alpha SE"),
             row("e_total", 500, "Alpha SE", "level=group", year=2020)]
    made = run("value_in([Energy total], [Base year])", cells, FormulaField("res", "Result", "number", "MWh"))
    assert (made.state, made.value) == ("calculated", 500)


def test_the_calculation_names_the_object():  # AC-97
    assert run(X, alpha(), AIMED).reason == "Several objects of Taxonomy figure: CapEx, Turnover. Choose one."
    assert run(X, alpha(), AIMED, objects={"taxonomy": "CapEx"}).value == 25


def test_a_named_object_the_company_lacks_makes_the_fields_missing():  # AC-112
    cells = [row("aligned", 10, "Turnover"), row("whole", 100, "Turnover")]
    made = run(X, cells, AIMED, objects={"taxonomy": "CapEx"})
    assert (made.state, made.reason) == ("missing", "Missing: Aligned amount, Total amount")


def test_a_name_means_the_object_whatever_slug_its_basis_has():  # AC-110
    cells = [row("base", 200, "Scope 1 and 2 target 2030", slug="ghg-target"), row("cur", 160, "Scope 1 and 2 target 2030", slug="ghg-target"), *beta()[2:]]
    assert run(T, cells, CHANGE, objects={"target": "Scope 1 and 2 target 2030"}).value == pytest.approx(-20)


def test_a_case_names_the_object_and_wins():  # AC-98
    case = OwnCase("k1", 2025, objects={"target": "Scope 3 target 2030"})
    assert run(T, beta(), CHANGE, objects={"target": "Scope 1 and 2 target 2030"}, case=case).value == pytest.approx(-10)


def test_a_field_that_allows_only_other_answers_has_no_entry_for_the_default():  # AC-111
    spec = ObjectField("bond", "Bond", {"level": ("bond", "portfolio")})
    amount = FormulaField("bond_amount", "Bond amount", "number", "EUR")
    cell = Cell("bond_amount", 2025, 7, "EUR", "approved", "object:bond:b1:level=bond", False, "r1", "k", "B1")
    result = FormulaField("out", "Out", "number", "EUR")
    calculation = Calculation(result, [amount, result], [read_way("[Bond amount]", result, [amount])], None, None, {"bond_amount": spec})
    assert solve(calculation, [cell], 2025).value == 7


def test_two_group_rows_that_differ_in_an_unanswered_key():  # AC-113, AC-113b
    one = [row("s2", 50, "Alpha SE", "level=group")]
    made = run("[Scope 2]", one, USED)
    assert (made.state, made.value, made.reason) == ("check", 50, "Scope 2: the report does not say s2.")
    two = [row("s2", 50, "Alpha SE", "level=group", "s2=location"), row("s2", 20, "Alpha SE", "level=group")]
    made = run("[Scope 2]", two, USED)
    assert (made.state, made.reason) == ("refused", "Scope 2 has values for location and not stated. Choose one.")


def test_an_undecided_row_waits_and_a_row_not_read_changes_nothing():  # AC-102
    cells = [row("e_total", 400, "Alpha SE", "level=group", status="needs_you"), row("e_ren", 100, "Alpha SE", "level=group"),
             row("e_total", 300, "Power", "level=segment"), row("e_ren", 90, "Power", "level=segment", status="needs_you")]
    made = run(G, cells)
    assert (made.state, made.reason) == ("waiting", "Waits for review of Energy total")


def test_values_of_two_runs_are_never_combined_in_one_year():  # AC-100
    cells = [row("e_total", 800, "Alpha SE", "level=group", run="r2"), row("e_total", 400, "Alpha SE", "level=group"), row("e_ren", 100, "Alpha SE", "level=group")]
    made = run(G, cells)
    assert (made.state, made.reason) == ("missing", "Missing: Energy renewable")


def test_the_year_before_reads_the_same_object():  # AC-99
    cells = [*alpha(), row("e_total", 500, "Alpha SE", "level=group", year=2024), row("e_total", 350, "Power", "level=segment", year=2024)]
    result = FormulaField("gs", "Green share", "number", percent=True)
    made = run("([Energy total] / year_before([Energy total]) - 1) * 100", cells, result)
    assert made.value == pytest.approx(-20)


def test_a_pick_stands_for_the_read_whatever_its_object():  # AC-114
    cells = beta()
    picks = {"base": Choice(pick=("r1", cells[2].item_key)), "cur": Choice(pick=("r1", cells[3].item_key))}
    case = OwnCase("k1", 2025, picks)
    made = run(T, cells, CHANGE, case=case, alternatives={("base", 2025): cells, ("cur", 2025): cells})
    assert (made.state, made.value) == ("calculated", pytest.approx(-10))
    assert [i.origin for i in made.inputs] == ["pick", "pick"]
    assert {i.object for i in made.inputs} == {"Scope 3 target 2030"}


def test_a_replaced_read_notices_a_change_among_the_rows():  # AC-114b
    cells = beta()
    picks = {"base": Choice(pick=("r1", cells[0].item_key), shown=[[None, None, None]]), "cur": Choice(pick=("r1", cells[1].item_key))}
    made = run(T, cells, CHANGE, case=OwnCase("k1", 2025, picks), alternatives={("base", 2025): cells, ("cur", 2025): cells})
    assert made.state == "check" and made.reason == "Base level changed after the case was approved."


def test_a_stored_result_watches_every_row_of_the_fields_it_read():  # AC-101
    made = run(G, alpha())
    before = fingerprint(alpha(), made.reads)
    changed = [replace_value(c, 200) if c.field_id == "e_total" and c.object_name == "Alpha SE" else c for c in alpha()]
    assert fingerprint(changed, made.reads) != before
    assert fingerprint([c for c in alpha() if c.object_name != "Power"], made.reads) != before  # a row not read, but of the field


def replace_value(cell: Cell, value) -> Cell:
    from dataclasses import replace
    return replace(cell, value=value)


def test_the_scope_check_ignores_rows_of_objects():  # the order of checks: scope comes before the unanswered key
    cells = [row("e_total", 400, "Alpha SE", "level=group"), row("e_ren", 100, "Alpha SE", "level=group"), Cell("plain", 2025, 1, "MWh", basis="location-based")]
    way = read_way(f"{G} + 0 * [Plain number] / [Plain number]", GREEN, FIELDS)
    made = solve(Calculation(GREEN, FIELDS, [way], None, None, OBJECTS), cells, 2025)
    assert (made.state, made.reason) == ("calculated", None)  # the basis of the plain number is the only one, and the rows of objects have none to compare


def test_the_condition_of_an_if_decides_which_objects_are_read():
    """What the condition says is known only once its own object is chosen; the part that is not chosen must not take part in the choice."""
    cells = [*alpha(), *beta()[:2]]
    text = "if([Energy total] > {}, [Current level], [Scope 2])"
    low = run(text.format(500), cells, USED, figures={"s2": "market"})
    assert (low.state, low.value, [i.name for i in low.inputs]) == ("calculated", 20, ["Energy total", "Scope 2"])
    high = run(text.format(300), cells, USED, figures={"s2": "market"})
    assert (high.state, high.value, [i.name for i in high.inputs]) == ("calculated", 160, ["Energy total", "Current level"])


@pytest.mark.parametrize("limit", (5, 0.5))
def test_no_number_in_a_condition_chooses_the_object(limit):
    cells = [row("e_total", 10, "A", "level=group"), row("e_total", 12, "B", "level=group"), row("e_ren", 7, "B", "level=group"), Cell("plain", 2025, 99, "MWh")]
    made = run(f"if([Energy total] > {limit}, [Energy renewable], [Plain number])", cells, FormulaField("n", "Any", "number"))
    assert (made.state, made.value, made.reason) == ("refused", None, "Several objects of Energy use: A, B. Choose one.")


@pytest.mark.parametrize("text, value, read", [
    ("if(found([Energy total]), [Plain number], [Energy renewable] + 0 * [Base year])", 99, "A"),
    ("if(found([Energy renewable]), [Energy renewable], [Energy total])", 7, "C"),
])
def test_found_waits_for_the_object_it_asks_about(text, value, read):
    cells = [row("e_total", 10, "A", "level=group"), row("e_total", None, "C", "level=group"), row("e_ren", 7, "C", "level=group"),
             row("by", 3, "C", "level=group"), Cell("plain", 2025, 99, "MWh")]
    made = run(text, cells, FormulaField("n", "Any", "number"))
    assert (made.state, made.value, made.objects[0].chosen) == ("calculated", value, read)
