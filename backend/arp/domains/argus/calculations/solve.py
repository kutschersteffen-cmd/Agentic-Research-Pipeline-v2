"""From the cells of one company to the result of a calculation for one year (spec calculation-workbench, "How a result is made").
Pure: the cells come in as arguments. Of a case only the answers for `parts` are known here; the rest comes with slice 4."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from contextlib import suppress
from dataclasses import replace
from itertools import combinations

from arp.core.rule_formula import (
    Calculated,
    Fact,
    FormulaField,
    Read,
    Refused,
    Unit,
    calculate,
    fit,
    label,
    plain_number,
    result_unit_differs,
)
from arp.domains.argus.calculations.model import Calculation, Cell, Input, Result, State, in_base
from arp.domains.argus.calculations.shares import as_text, shares_of
from arp.normalise.parsing import to_number

SEGMENT = "segment:"


def part_name(cell: Cell) -> str:
    return (cell.basis or "").removeprefix(SEGMENT).partition(" nace:")[0]


class _Cells:
    """The values of one company as a formula asks for them, in base units."""

    def __init__(self, cells: Iterable[Cell], names: Mapping[str, str]) -> None:
        self.names = names
        self.single: dict[tuple[str, int], Cell] = {}
        self.rows: dict[tuple[str, int], list[Cell]] = defaultdict(list)
        for cell in cells:
            if (cell.basis or "").startswith(SEGMENT):
                self.rows[cell.field_id, cell.year].append(cell)
            else:
                self.single[cell.field_id, cell.year] = cell

    def of(self, read: Read) -> list[Cell]:
        """The one cell, or the rows of one run: the newest with a settled row, else the newest."""
        at = (read.field_id, read.year)
        if not read.all_rows:
            return [self.single[at]] if at in self.single else []
        rows = self.rows.get(at, [])
        run_id = next((r.run_id for r in rows if r.is_settled), rows[0].run_id if rows else None)
        return [r for r in rows if r.run_id == run_id]

    def facts(self, read: Read) -> list[Fact]:
        name = self.names[read.field_id]
        if not read.all_rows and (read.field_id, read.year) in self.rows:
            raise Refused(f"Several values for {name}.")
        return [self._fact(cell, name) for cell in self.of(read)]

    def _fact(self, cell: Cell, name: str) -> Fact:
        value = number_of(cell)
        if value is None:
            return Fact(None)
        if cell.hidden_scale:
            raise Refused(f"{name}: the report states a scale that its unit lacks.")
        unit, factor = in_base(cell.unit)
        return Fact(value * factor, unit, part=part_name(cell))

    def inputs(self, reads: Iterable[Read], year: int) -> tuple[Input, ...]:
        found = []
        for read in reads:
            one = Input(read.field_id, label(read, self.names[read.field_id], year), read.year)
            rows = [replace(one, cell=c, part=part_name(c) if read.all_rows else None) for c in self.of(read)]
            found += rows or [one]
        return tuple(found)


def number_of(cell: Cell) -> float | None:
    """The cell's number; a yes or no and a text that is no number count as missing."""
    if isinstance(cell.value, bool) or cell.value is None:
        return None
    return to_number(cell.value) if isinstance(cell.value, str) else float(cell.value)


def _in_unit_of(f: FormulaField, value: float, unit: Unit | None) -> float:
    """A number in base units as the field states it. One without a unit has nothing to convert."""
    wanted, factor = in_base(f.unit, percent=f.percent)
    if not fit(unit, wanted):
        raise Refused(result_unit_differs(unit, wanted))
    return value / factor if unit else value


def solve(calculation: Calculation, cells: Iterable[Cell], year: int, answers: Mapping[str, str] | None = None) -> Result:
    """The result for the company the `cells` belong to; rows for segments stand in them newest run first, without rejected ones.
    `answers`: part name -> a choice of the group list, `Not assigned` or `Leave out`."""
    held = _Cells(cells, {f.id: f.name for f in calculation.fields})
    way, made = _first_way(calculation, held, year)
    printed = held.single.get((calculation.result.id, year))
    inputs = held.inputs(made.reads, year)
    result = Result("missing", reason=f"Missing: {', '.join(made.missing)}", inputs=inputs, printed=printed and printed.value)
    if made.missing:
        return result
    try:
        if made.refused:
            raise Refused(made.refused)
        if made.number:
            result, notes = _with_number(calculation.result, made, result, printed), []
        else:
            shares, notes = shares_of(made.parts, made.total, _total_name(calculation, way), calculation.group, answers or {})
            result = replace(result, value=as_text(shares), parts=shares)
    except Refused as why:
        return replace(result, state="refused", reason=str(why))
    state, reason = _state([*_scope_notes(inputs, calculation.scope), *notes], inputs)
    return replace(result, state=state, reason=reason, way=way)


def _first_way(calculation: Calculation, held: _Cells, year: int) -> tuple[int, Calculated]:
    """The first way that lacks no input, with its number; else the way that lacks the fewest."""
    lacking = []
    for n, tree in enumerate(calculation.ways, 1):
        made = calculate(tree, calculation.fields, held.facts, year)
        if not made.missing:
            return n, made
        lacking.append((n, made))
    return min(lacking, key=lambda way: len(way[1].missing))


def _with_number(f: FormulaField, made: Calculated, result: Result, printed: Cell | None) -> Result:
    value = _in_unit_of(f, made.number.value, made.number.unit)
    unit = f.unit or ("%" if f.percent else made.number.unit_text() or None)
    result = replace(result, value=value, unit=unit, worked=f"{made.worked} = {plain_number(value)}")
    if printed is None or printed.hidden_scale or (number := number_of(printed)) is None:
        return result
    printed_unit, factor = in_base(printed.unit)
    with suppress(Refused):  # printed in a unit that does not fit: shown, but without a gap
        in_unit = _in_unit_of(f, number * factor, printed_unit)
        return replace(result, printed=in_unit, gap=round(value - in_unit, 2))
    return result


def _total_name(calculation: Calculation, way: int) -> str:
    total = calculation.ways[way - 1]["result"]["args"][2]
    return total["step"] if "step" in total else next(f.name for f in calculation.fields if f.id == total["field"])


def _scope_notes(inputs: tuple[Input, ...], scope: str | None) -> list[str]:
    """The first input of another scope than the calculation's, or without one the first two that differ."""
    stated = [(i.name, i.cell.basis) for i in inputs if i.cell and i.cell.basis and i.part is None and i.cell.value is not None]
    if scope:
        return [f"Check scope: {name} is {basis}, not {scope}." for name, basis in stated if basis.casefold() != scope.casefold()][:1]
    return [f"Check scope: {a} is {a_basis}, {b} is {b_basis}." for (a, a_basis), (b, b_basis) in combinations(stated, 2)
            if a_basis.casefold() != b_basis.casefold()][:1]


def _state(notes: list[str], inputs: tuple[Input, ...]) -> tuple[State, str | None]:
    if notes:
        return "check", notes[0]
    still_open = dict.fromkeys(i.name for i in inputs if i.cell and not i.cell.is_settled)
    return ("waiting", f"Waits for review of {', '.join(still_open)}") if still_open else ("calculated", None)
