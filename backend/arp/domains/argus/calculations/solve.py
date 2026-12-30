"""From the cells of one company to the result of a calculation for one year (spec calculation-workbench, "How a result is made").
Pure: the cells, and a company's case, come in as arguments."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import replace

from arp.checks.segments import segment_of
from arp.core.rule_formula import (
    Calculated,
    Fact,
    FormulaField,
    Read,
    Refused,
    Unit,
    calculate,
    fit,
    plain_number,
    result_unit_differs,
)
from arp.domains.argus.calculations.model import (
    Calculation,
    Cell,
    Choice,
    Input,
    Origin,
    OwnCase,
    Result,
    State,
    base_unit_of,
    in_base,
)
from arp.domains.argus.calculations.shares import as_text, shares_of
from arp.normalise.parsing import to_number

SEGMENT = "segment:"


def part_name(cell: Cell) -> str:
    return segment_of(cell.basis or "")


class _Cells:
    """The values of one company as a formula asks for them, in base units."""

    def __init__(self, cells: Iterable[Cell], fields: Iterable[FormulaField]) -> None:
        self.fields = {f.id: f for f in fields}
        self.single: dict[tuple[str, int], Cell] = {}
        self.rows: dict[tuple[str, int], list[Cell]] = defaultdict(list)
        self.origin: dict[tuple[str, int], Origin] = {}  # what a case put in place of a single cell
        for cell in cells:
            if (cell.basis or "").startswith(SEGMENT):
                self.rows[cell.field_id, cell.year].append(cell)
            else:
                self.single[cell.field_id, cell.year] = cell

    def apply(self, values: Mapping[str, Choice], year: int, alternatives: Mapping[tuple[str, int], list[Cell]]) -> list[str]:
        """Puts a case's own, picked and left-out inputs in place of the cells; returns the names of the inputs whose cell is not what the
        case saw, or whose picked value is gone."""
        changed = []
        for key, choice in values.items():
            field_id, _, at = key.partition("@")
            if field_id not in self.fields:
                continue
            slot = (field_id, int(at) if at else year)
            name = self.fields[field_id].name
            if choice.shown is not None and choice.shown != shown(self.single.get(slot)):
                changed.append(name)
            if choice.leave_out:
                self.single.pop(slot, None)
                self.origin[slot] = "left_out"
            elif choice.own is not None:
                f = self.fields[field_id]
                self.single[slot] = Cell(field_id, slot[1], choice.own, _unit_text(f, None))
                self.origin[slot] = "own"
            elif found := next((c for c in alternatives.get(slot, ()) if (c.run_id, c.item_key) == choice.pick), None):
                self.single[slot] = replace(found, status="approved")
                self.origin[slot] = "pick"
            elif name not in changed:
                changed.append(name)
        return changed

    def of(self, read: Read) -> list[Cell]:
        """The one cell, or the rows of one run: the newest with a settled row, else the newest."""
        at = (read.field_id, read.year)
        if not read.all_rows:
            return [self.single[at]] if at in self.single else []
        rows = self.rows.get(at, [])
        run_id = next((r.run_id for r in rows if r.is_settled), rows[0].run_id if rows else None)
        return [r for r in rows if r.run_id == run_id]

    def facts(self, read: Read) -> list[Fact]:
        f = self.fields[read.field_id]
        if not read.all_rows and (read.field_id, read.year) in self.rows:
            raise Refused(f"Several values for {f.name}.")
        return [self._fact(cell, f) for cell in self.of(read)]

    def _fact(self, cell: Cell, f: FormulaField) -> Fact:
        value = number_of(cell)
        if value is None:
            return Fact(None)
        if cell.hidden_scale:
            raise Refused(f"{f.name}: the report states a scale that its unit lacks.")
        if _lacks_unit(cell, f):
            raise Refused(f"{f.name}: the value has no unit.")
        unit, factor = in_base(cell.unit)
        return Fact(value * factor, unit, part=part_name(cell))

    def inputs(self, reads: Iterable[Read], year: int) -> tuple[Input, ...]:
        found = []
        for read in reads:
            one = Input(read.field_id, read.label(self.fields[read.field_id].name, year), read.year,
                        origin=self.origin.get((read.field_id, read.year), "read") if not read.all_rows else "read")
            rows = [replace(one, cell=c, part=part_name(c) if read.all_rows else None) for c in self.of(read)]
            found += rows or [one]
        return tuple(found)


def number_of(cell: Cell) -> float | None:
    """The cell's number; a yes or no and a text that is no number count as missing."""
    if isinstance(cell.value, bool) or cell.value is None:
        return None
    return to_number(cell.value) if isinstance(cell.value, str) else float(cell.value)


def _lacks_unit(cell: Cell, f: FormulaField) -> bool:
    """The field is counted in something and the cell does not say in what: 5 may be MWh or GWh."""
    wanted = base_unit_of(f)
    return bool(wanted and wanted.parts) and in_base(cell.unit)[0] is None


def _in_unit_of(f: FormulaField, value: float, unit: Unit | None) -> float:
    """A number in base units as the field states it. One without a unit has nothing to convert."""
    wanted, factor = in_base(f.unit, percent=f.percent)
    if not fit(unit, wanted):
        raise Refused(result_unit_differs(unit, wanted))
    return value / factor if unit else value


def solve(calculation: Calculation, cells: Iterable[Cell], year: int, answers: Mapping[str, str] | None = None, case: OwnCase | None = None,
          alternatives: Mapping[tuple[str, int], list[Cell]] | None = None) -> Result:
    """The result for the company the `cells` belong to; rows for segments stand in them newest run first, without rejected ones.
    `answers`: part name -> a choice of the group list, `Not assigned` or `Leave out`; the parts of `case` when it has any, if you pass none.
    `alternatives`: the company's stored values per field and year, for the values a case picks."""
    if case and case.formula:
        calculation = replace(calculation, ways=[case.formula])
    held = _Cells(cells, calculation.fields)
    changed = held.apply(case.values, year, alternatives or {}) if case else []
    way, made, asked = _first_way(calculation, held, year)
    cell = held.single.get((calculation.result.id, year))
    printed = _printed(calculation.result, cell)
    result = Result(
        "calculated",
        unit=_unit_text(calculation.result, printed),
        inputs=held.inputs(made.reads, year),
        printed=printed.value if printed else cell and cell.value,
        printed_unit=None if printed or cell is None or cell.value is None else cell.unit,
        reads=asked,
    )
    if made.refused:
        return replace(result, state="refused", reason=made.refused)
    if made.missing:
        return replace(result, state="missing", reason=f"Missing: {', '.join(made.missing)}")
    share_notes: list[str] = []
    try:
        if made.parts:
            shares, share_notes = shares_of(made.parts, calculation.group, answers or (case.parts if case else {}))
            result = replace(result, value=as_text(shares), parts=shares)
        else:
            result = _with_number(calculation.result, made.number, made.worked, result, printed)
    except Refused as why:
        return replace(result, state="refused", reason=str(why))
    gone = f"{changed[0]} changed after the case was approved." if changed else None  # settled by saving the case again, never by accepting it
    notes = [*([gone] if gone else []), *_scope_notes(result.inputs, calculation.scope), *share_notes]
    accepted = set(case.accepted) if case else set()
    still = [n for n in notes if n == gone or n not in accepted]  # the analyst accepted the checks of these texts, and no other
    state, reason = _state(still[0] if still else None, result.inputs)
    return replace(result, state=state, reason=reason, way=way)


def _first_way(calculation: Calculation, held: _Cells, year: int) -> tuple[int, Calculated, tuple[Read, ...]]:
    """The first way that lacks no input, with its number; else the first that is refused, or the way that lacks the fewest.
    The reads of every way that was tried come last: a result stays right only while none of them has changed."""
    tried: list[tuple[int, Calculated]] = []
    for n, tree in enumerate(calculation.ways, 1):
        made = calculate(tree, calculation.fields, held.facts, year)
        tried.append((n, made))
        if not made.missing:  # it works, or it is refused and lacks nothing: no reason to look further
            break
    asked = tuple(dict.fromkeys(read for _, made in tried for read in made.reads))
    last = tried[-1]
    best = last if not last[1].missing and not last[1].refused else min(tried, key=lambda way: 0 if way[1].refused else len(way[1].missing))
    return *best, asked


def _unit_text(f: FormulaField, number: Fact | None) -> str | None:
    """The field's unit; a field without one keeps the unit of the number."""
    return f.unit or ("%" if f.percent else (number and number.unit_text()) or None)


def _printed(f: FormulaField, cell: Cell | None) -> Fact | None:
    """The printed number as the field states it; None when it cannot be compared and is shown as it is."""
    if f.kind != "number" or cell is None or cell.hidden_scale or _lacks_unit(cell, f) or (number := number_of(cell)) is None:
        return None
    unit, factor = in_base(cell.unit)
    try:
        return Fact(_in_unit_of(f, number * factor, unit), unit)
    except Refused:
        return None


def _with_number(f: FormulaField, number: Fact, worked: str, result: Result, printed: Fact | None) -> Result:
    value = _in_unit_of(f, number.value, number.unit)
    unit = _unit_text(f, number)
    if number.unit and in_base(f.unit, percent=f.percent)[1] != 1:  # the field counts in another scale, such as EUR million
        worked += f" = {plain_number(number.value)} {number.unit_text()}"
        end = f"{plain_number(value)} {unit}"
    else:
        end = plain_number(value)
    gap = round(value - printed.value, 2) if printed and fit(number.unit, printed.unit) else None
    return replace(result, value=value, unit=unit, worked=f"{worked} = {end}", gap=gap)


def _scope_notes(inputs: tuple[Input, ...], scope: str | None) -> list[str]:
    """One check for each input of another scope than the calculation's, or without a scope for each input of another basis than the first
    input with one."""
    stated = [(i.name, i.cell.basis) for i in inputs if i.cell and i.cell.basis and i.part is None and i.cell.value is not None]
    if scope:
        return [f"Check scope: {name} is {basis}, not {scope}." for name, basis in stated if basis.casefold() != scope.casefold()]
    return [f"Check scope: {stated[0][0]} is {stated[0][1]}, {name} is {basis}." for name, basis in stated[1:] if basis.casefold() != stated[0][1].casefold()]


def _state(note: str | None, inputs: tuple[Input, ...]) -> tuple[State, str | None]:
    if note:
        return "check", note
    # An input without a cell gets here only as a part that `sum_found` left out: nobody has looked for it yet. A case settles its own.
    still_open = dict.fromkeys(i.name for i in inputs if i.origin == "read" and (i.cell is None or not i.cell.is_settled))
    return ("waiting", f"Waits for review of {', '.join(still_open)}") if still_open else ("calculated", None)


def parts_for(cases: Mapping[tuple[str, int], OwnCase], company: str, year: int) -> Mapping[str, str]:
    """The parts of the company's case for the year; else those of its nearest earlier year with parts, else of its nearest later year."""
    own = cases.get((company, year))
    if own and own.parts:
        return own.parts
    years = sorted(y for (c, y), case in cases.items() if c == company and case.parts)
    near = next((y for y in reversed(years) if y < year), None) or next((y for y in years if y > year), None)
    return cases[company, near].parts if near is not None else {}


def held(cells: Iterable[Cell]) -> _Cells:
    """The cells of one company, indexed once for many `fingerprint`s."""
    return _Cells(cells, [])


def fingerprint(cells: Iterable[Cell] | _Cells, reads: Iterable[Read]) -> list:
    """What the cells say about each read: the value, unit, basis, scale and whether it is settled, and for rows of segments the run and
    each row's own. Equal fingerprints mean the same result."""
    found = cells if isinstance(cells, _Cells) else held(cells)
    return [[r.field_id, r.year, r.all_rows, [_seen(c, r.all_rows) for c in found.of(r)]] for r in reads]


PICKED = "pick"  # in the place of `all_rows` in a watched entry that is a value a case picked


def _picked_seen(alternatives: Mapping[tuple[str, int], list[Cell]], slot: tuple[str, int], pick: tuple[str, str]) -> list | None:
    found = next((c for c in alternatives.get(slot, ()) if (c.run_id, c.item_key) == tuple(pick)), None)
    return None if found is None else _seen(found, False)


def pick_watch(values: Mapping[str, Choice], year: int, alternatives: Mapping[tuple[str, int], list[Cell]]) -> list:
    """What each value a case picked says now. A result made with it stays right only while that is the same: a value a person rejects is gone."""
    out = []
    for key, choice in values.items():
        if choice.pick is not None:
            field_id, _, at = key.partition("@")
            slot = (field_id, int(at) if at else year)
            out.append([slot[0], slot[1], PICKED, [*choice.pick, _picked_seen(alternatives, slot, choice.pick)]])
    return out


def picks_hold(watched: Iterable[list], alternatives: Mapping[tuple[str, int], list[Cell]]) -> bool:
    """Whether every watched pick (from `pick_watch`) still says what it did."""
    return all(_picked_seen(alternatives, (field_id, year), (run_id, item_key)) == seen for field_id, year, _, [run_id, item_key, seen] in watched)


def shown(cell: Cell | None) -> list:
    """What a cell says, as a case stores it to notice a change: value, unit and basis; a cell that does not exist says nothing."""
    return [None, None, None] if cell is None else [cell.value, cell.unit, cell.basis]


def _seen(cell: Cell, row: bool) -> list:
    return [cell.value, cell.unit, cell.basis, cell.hidden_scale, cell.is_settled, *((cell.run_id,) if row else ())]
