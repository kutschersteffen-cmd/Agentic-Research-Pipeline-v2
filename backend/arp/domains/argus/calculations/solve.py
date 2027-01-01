"""From the cells of one company to the result of a calculation for one year (spec calculation-workbench, "How a result is made").
Pure: the cells, and a company's case, come in as arguments."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import replace

from arp.checks.segments import segment_of
from arp.core.rule_formula import (
    NO_TABLES,
    Calculated,
    Fact,
    FormulaError,
    FormulaField,
    FormulaTable,
    NotKnownYet,
    Read,
    Refused,
    Tree,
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
    LookedUp,
    Origin,
    OwnCase,
    Result,
    State,
    base_unit_of,
    in_base,
)
from arp.domains.argus.calculations.objects import Reading, Resolved, is_object_row, missing_answers, resolve, row_of
from arp.domains.argus.calculations.shares import as_text, shares_of
from arp.domains.argus.calculations.tables import row_read
from arp.normalise.parsing import to_number

SEGMENT = "segment:"
_TYPES = {"yes_no": bool, "text": str, "date": str}  # kind of field -> what its value must be
MAX_ROUNDS = 10  # to find out which objects a way reads


def part_name(cell: Cell) -> str:
    return segment_of(cell.basis or "")


class _Cells:
    """The values of one company as a formula asks for them, in base units."""

    def __init__(self, cells: Iterable[Cell], fields: Iterable[FormulaField], tables: Mapping[str, FormulaTable] = NO_TABLES) -> None:
        self.fields = {f.id: f for f in fields}
        self.tables = tables
        self.single: dict[tuple[str, int], Cell] = {}
        self.rows: dict[tuple[str, int], list[Cell]] = defaultdict(list)
        self.objects: list[Cell] = []  # the rows of objects, the newest run first
        self.of_object: dict[tuple[str, int], list[Cell]] = defaultdict(list)
        self.origin: dict[tuple[str, int], Origin] = {}  # what a case put in place of a single cell
        for cell in cells:
            if (cell.basis or "").startswith(SEGMENT):
                self.rows[cell.field_id, cell.year].append(cell)
            elif is_object_row(cell):
                self.objects.append(cell)
                self.of_object[cell.field_id, cell.year].append(cell)
            else:
                self.single[cell.field_id, cell.year] = cell

    def shown_at(self, slot: tuple[str, int]) -> list:
        """What a case notes about an input: its cell's value, unit and basis; for a field of objects all its rows."""
        rows = self.of_object.get(slot)
        return shown_rows(rows) if rows else shown(self.single.get(slot))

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
            if choice.shown is not None and choice.shown != self.shown_at(slot):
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
        if read.table:
            return self.looked_up(read)
        f = self.fields[read.field_id]
        if not read.all_rows and (read.field_id, read.year) in self.rows:
            raise Refused(f"Several values for {f.name}.")
        return [self._fact(cell, f) for cell in self.of(read)]

    def looked_up(self, read: Read) -> list[Fact]:
        row = row_read(self.tables, read)
        if row is None or isinstance(row.value, str):
            return [Fact(row.value)] if row else []
        unit, factor = in_base(self.tables[read.table].unit)
        return [Fact(row.value * factor, unit)]

    def rows_used(self, reads: Iterable[Read]) -> tuple[LookedUp, ...]:
        found = [(self.tables[r.table], row) for r in reads if r.table and (row := row_read(self.tables, r))]
        return tuple(dict.fromkeys(LookedUp(t.name, t.version, row.key, row.value, t.unit, row.source) for t, row in found))  # `germany` and `Germany` are one row

    def _fact(self, cell: Cell, f: FormulaField) -> Fact:
        if f.kind in _TYPES:
            return Fact(cell.value if isinstance(cell.value, _TYPES[f.kind]) else None)
        value = number_of(cell)
        if value is None:
            return Fact(None)
        if cell.hidden_scale:
            raise Refused(f"{f.name}: the report states a scale that its unit lacks.")
        if _lacks_unit(cell, f):
            raise Refused(f"{f.name}: the value has no unit.")
        unit, factor = in_base(cell.unit)
        return Fact(value * factor, unit, part=part_name(cell))

    def inputs(self, reads: Iterable[Read], year: int, way: Resolved | None = None) -> tuple[Input, ...]:
        found = []
        for read in (r for r in reads if not r.table):
            one = Input(read.field_id, read.label(self.fields[read.field_id].name, year), read.year,
                        origin=self.origin.get((read.field_id, read.year), "read") if not read.all_rows else "read")
            reading = way.readings.get((read.field_id, read.year)) if way and (read.field_id, read.year) not in self.origin else None
            if reading and not reading.own_cell:
                found.append(_object_input(one, reading))
                continue
            rows = [replace(_object_input(one, Reading(row_of(c))) if is_object_row(c) else replace(one, cell=c), part=part_name(c) if read.all_rows else None)
                    for c in self.of(read)]
            found += rows or [one]
        return tuple(found)

    def way(self, calculation: Calculation, tree: Tree, year: int, wanted: Mapping[str, str]) -> _Way:
        """The facts for one way: for a field of objects the row `resolve` chose, which needs the way's reads of the object type."""
        if not calculation.object_fields:
            return _Way(self, None)
        own = frozenset(at for at, c in self.single.items() if c.value is not None)
        resolved: Resolved | None = None
        asked: list[tuple[str, int]] = []
        for _ in range(MAX_ROUNDS):  # a year or the condition of an `if` can come from an object field too: what it reads is known only once that row is chosen
            before, asked = asked, self._asked(calculation, tree, year, resolved)
            resolved = resolve(calculation, self.objects, asked, year, wanted, own) if asked else None
            if asked == before:
                break
        return _Way(self, resolved)

    def _asked(self, calculation: Calculation, tree: Tree, year: int, resolved: Resolved | None) -> list[tuple[str, int]]:
        """What the way reads of fields with an object; a read already resolved gives its row. The others are
        undecided, so that no condition is decided before the object it reads is chosen."""

        def is_of_object(read: Read) -> bool:
            return read.field_id in calculation.object_fields and not read.all_rows and (read.field_id, read.year) not in self.origin

        def probe(read: Read) -> list[Fact]:
            if not is_of_object(read):
                return self.facts(read)
            if resolved and (read.field_id, read.year) in resolved.readings:
                return _Way(self, resolved).facts(read)
            raise NotKnownYet(read)

        return [(read.field_id, read.year) for read in calculate(tree, calculation.fields, probe, year, calculation.tables).reads if is_of_object(read)]


class _Way:
    """What one way reads: the cells, and for a field of objects the row that was chosen for it."""

    def __init__(self, held: _Cells, resolved: Resolved | None) -> None:
        self.held, self.resolved = held, resolved

    def facts(self, read: Read) -> list[Fact]:
        reading = self.resolved.readings.get((read.field_id, read.year)) if self.resolved and not read.all_rows else None
        if reading is None or reading.own_cell or (read.field_id, read.year) in self.held.origin:
            return self.held.facts(read)
        if reading.refused:
            raise Refused(reading.refused)
        return [self.held._fact(reading.row.cell, self.held.fields[read.field_id])] if reading.row else []

    def inputs(self, reads: Iterable[Read], year: int) -> tuple[Input, ...]:
        return self.held.inputs(reads, year, self.resolved)


def _object_input(one: Input, reading: Reading) -> Input:
    """The input of a read of an object field: the row chosen, or nothing found."""
    row = reading.row
    if row is None:
        return one
    return replace(one, cell=row.cell, object=row.cell.object_name, answers=dict(row.answers), assumed=dict(row.assumed))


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
          alternatives: Mapping[tuple[str, int], list[Cell]] | None = None, objects: Mapping[str, str] | None = None) -> Result:
    """The result for the company the `cells` belong to; rows for segments stand in them newest run first, without rejected ones.
    `answers`: part name -> a choice of the group list, `Not assigned` or `Leave out`; the parts of `case` when it has any, if you pass none.
    `objects`: type id -> the object to read, likewise the case's; both win over the calculation's.
    `alternatives`: the company's stored values per field and year, for the values a case picks."""
    if case and case.formula:
        calculation = replace(calculation, ways=[case.formula])
    held = _Cells(cells, calculation.fields, calculation.tables)
    changed = held.apply(case.values, year, alternatives or {}) if case else []
    wanted = {**calculation.objects, **(objects or (case.objects if case else {}))}
    way, made, asked, read = _first_way(calculation, held, year, wanted)
    cell = held.single.get((calculation.result.id, year))
    printed = _printed(calculation.result, cell)
    result = Result(
        "calculated",
        unit=_unit_text(calculation.result, printed),
        inputs=read.inputs(made.reads, year),
        printed=printed.value if printed else cell and cell.value,
        printed_unit=None if printed or cell is None or cell.value is None else cell.unit,
        reads=asked,
        objects=read.resolved.choices if read.resolved else (),
        tables=held.rows_used(made.reads),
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
            result = _with_value(calculation.result, made.value, made.worked, result, printed)
    except Refused as why:
        return replace(result, state="refused", reason=str(why))
    gone = f"{changed[0]} changed after the case was approved." if changed else None  # settled by saving the case again, never by accepting it
    notes = [*([gone] if gone else []), *_scope_notes(result.inputs, calculation.scope), *_answer_notes(result.inputs, calculation), *share_notes]
    accepted = set(case.accepted) if case else set()
    still = [n for n in notes if n == gone or n not in accepted]  # the analyst accepted the checks of these texts, and no other
    state, reason = _state(still[0] if still else None, result.inputs)
    return replace(result, state=state, reason=reason, way=way)


def _first_way(calculation: Calculation, held: _Cells, year: int, wanted: Mapping[str, str]) -> tuple[int, Calculated, tuple[Read, ...], _Way]:
    """The first way that lacks no input, with its number; else the first that is refused, or the way that lacks the fewest.
    The reads of every way that was tried come last: a result stays right only while none of them has changed."""
    tried: list[tuple[int, Calculated, _Way]] = []
    for n, tree in enumerate(calculation.ways, 1):
        read = held.way(calculation, tree, year, wanted)
        made = _tie_refused(calculate(tree, calculation.fields, read.facts, year, calculation.tables), read)
        tried.append((n, made, read))
        if not made.missing:  # it works, or it is refused and lacks nothing: no reason to look further
            break
    asked = tuple(dict.fromkeys(read for _, made, _ in tried for read in made.reads))
    last = tried[-1]
    best = last if not last[1].missing and not last[1].refused else min(tried, key=lambda way: 0 if way[1].refused else len(way[1].missing))
    return best[0], best[1], asked, best[2]


def _tie_refused(made: Calculated, read: _Way) -> Calculated:
    """Objects that lack the same are a choice nobody made, but only where the way would give a value."""
    if read.resolved and read.resolved.ties and (made.value is not None or made.parts is not None):
        return replace(made, value=None, worked=None, parts=None, refused=next(iter(read.resolved.ties.values())))
    return made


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


def _with_value(f: FormulaField, number: Fact, worked: str, result: Result, printed: Fact | None) -> Result:
    if f.choices:  # a formula can read a text that is not on the field's list
        try:
            return replace(result, value=f.choice(number.value), worked=worked)
        except FormulaError as why:
            raise Refused(why.message) from why
    if f.kind != "number":
        return replace(result, value=number.value, worked=worked)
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
    stated = [(i.name, i.cell.basis) for i in inputs if i.cell and i.cell.basis and i.part is None and i.cell.value is not None and not is_object_row(i.cell)]
    if scope:
        return [f"Check scope: {name} is {basis}, not {scope}." for name, basis in stated if basis.casefold() != scope.casefold()]
    return [f"Check scope: {stated[0][0]} is {stated[0][1]}, {name} is {basis}." for name, basis in stated[1:] if basis.casefold() != stated[0][1].casefold()]


def _answer_notes(inputs: tuple[Input, ...], calculation: Calculation) -> list[str]:
    """One check for each row of an object, in the order of the formula, for each key the report does not say."""
    return [f"{i.name}: the report does not say {key}." for i in inputs if i.origin == "read" and i.cell and is_object_row(i.cell)
            for key in missing_answers(row_of(i.cell), calculation.object_fields[i.field_id])]


def _state(note: str | None, inputs: tuple[Input, ...]) -> tuple[State, str | None]:
    if note:
        return "check", note
    # An input without a cell gets here only where the formula did without it, as `sum_found` does: nobody has looked for it yet. A case settles its own.
    still_open = dict.fromkeys(i.name for i in inputs if i.origin == "read" and (i.cell is None or not i.cell.is_settled))
    return ("waiting", f"Waits for review of {', '.join(still_open)}") if still_open else ("calculated", None)


def parts_for(cases: Mapping[tuple[str, int], OwnCase], company: str, year: int) -> Mapping[str, str]:
    """The parts of the company's case for the year; else those of its nearest earlier year with parts, else of its nearest later year."""
    return _nearest(cases, company, year, "parts")


def objects_for(cases: Mapping[tuple[str, int], OwnCase], company: str, year: int) -> Mapping[str, str]:
    """The objects of the company's case for the year, found like its parts."""
    return _nearest(cases, company, year, "objects")


def _nearest(cases: Mapping[tuple[str, int], OwnCase], company: str, year: int, what: str) -> Mapping[str, str]:
    own = cases.get((company, year))
    if own and getattr(own, what):
        return getattr(own, what)
    years = sorted(y for (c, y), case in cases.items() if c == company and getattr(case, what))
    near = next((y for y in reversed(years) if y < year), None) or next((y for y in years if y > year), None)
    return getattr(cases[company, near], what) if near is not None else {}


def held(cells: Iterable[Cell]) -> _Cells:
    """The cells of one company, indexed once for many `fingerprint`s."""
    return _Cells(cells, [])


def fingerprint(cells: Iterable[Cell] | _Cells, reads: Iterable[Read]) -> list:
    """What the cells say about each read: the value, unit, basis, scale and whether it is settled, and for rows of segments the run and
    each row's own. Equal fingerprints mean the same result."""
    found = cells if isinstance(cells, _Cells) else held(cells)
    return [[r.field_id, r.year, r.all_rows, [*(_seen(c, r.all_rows) for c in found.of(r)), *(["object", *x] for x in _objects_seen(found, r))]]
            for r in reads]


def _objects_seen(found: _Cells, read: Read) -> list[list]:
    """What every row of an object of the field and year says, with its run: a change among them changes the result."""
    return sorted((_seen(c, True) for c in found.of_object.get((read.field_id, read.year), ())), key=repr)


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


def shown_rows(cells: Iterable[Cell]) -> list:
    """What the rows of an object field say, as a case stores it: value, unit and basis of each."""
    return sorted(([c.value, c.unit, c.basis] for c in cells), key=repr)


def _seen(cell: Cell, row: bool) -> list:
    return [cell.value, cell.unit, cell.basis, cell.hidden_scale, cell.is_settled, *((cell.run_id,) if row else ())]
