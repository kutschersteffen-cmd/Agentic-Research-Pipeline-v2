"""Values per object (spec calculation-workbench, "Values per object"): which row of an object field a formula reads.
Pure: the company's rows come in as arguments. The steps are those of the spec: rows, answers, object, one value."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace

from arp.domains.argus.calculations.model import Calculation, Cell, ObjectChoice, ObjectField
from arp.extraction.object_rows import slug_of
from arp.schemas.object_types import BASIS_PREFIX, DISTINGUISH, OPTIONAL

DEFAULTS = {"level": "group", "net": "gross"}  # what a key says without an entry in `figures`
NOT_STATED = "not stated"
Slot = tuple[str, int]  # field id, year


@dataclass(frozen=True)
class Row:
    """One row of an object: the cell, the object's slug and the answers its basis states."""

    cell: Cell
    slug: str
    answers: Mapping[str, str]
    assumed: Mapping[str, str] = field(default_factory=dict)  # `{"net": "gross"}`: no answer, counted as gross


@dataclass(frozen=True)
class Reading:
    """What one read of an object field gives: the row, or a reason it is refused. Neither: nothing was found. `own_cell`: no run has a row
    of an object for it, so the field's own cell counts."""

    row: Row | None = None
    refused: str | None = None
    own_cell: bool = False


@dataclass(frozen=True)
class Resolved:
    readings: Mapping[Slot, Reading]
    choices: tuple[ObjectChoice, ...]
    ties: Mapping[str, str]  # type id -> the refusal for a tie that only matters when the way would give a value


def row_of(cell: Cell) -> Row:
    """`object:<type_id>:<slug>[:<key>=<answer>…]`"""
    parts = (cell.basis or "").removeprefix(BASIS_PREFIX).split(":")
    return Row(cell, parts[1] if len(parts) > 1 else "", dict(p.split("=", 1) for p in parts[2:] if "=" in p))


def is_object_row(cell: Cell) -> bool:
    return (cell.basis or "").startswith(BASIS_PREFIX)


def entry_of(key: str, spec: ObjectField, figures: Mapping[str, str]) -> str | None:
    """The answer to read for a key: the calculation's, else the default; only when the field allows it."""
    if key not in spec.distinguish or key == "per":
        return None
    answer = figures.get(key) or DEFAULTS.get(key)
    return answer if answer in spec.distinguish[key] else None


def fits(cell: Cell, spec: ObjectField, figures: Mapping[str, str]) -> bool:
    """Whether no answer of the row is against the figures."""
    answers = row_of(cell).answers
    return all(answers.get(key, entry) == entry for key in DISTINGUISH if (entry := entry_of(key, spec, figures)) is not None)


def missing_answers(row: Row, spec: ObjectField) -> list[str]:
    """The keys the report does not say for this row, in the order of `DISTINGUISH`; `net` counts as gross and `timing` is often left open."""
    return [key for key in DISTINGUISH if key in spec.distinguish and key not in ("net", *OPTIONAL) and key not in row.answers]


def _narrow(rows: list[Row], spec: ObjectField, figures: Mapping[str, str]) -> list[Row]:
    """Step 2: for each key with an entry only the rows with that answer; a row without one stays when no row of its object has one."""
    for key in DISTINGUISH:
        entry = entry_of(key, spec, figures)
        if entry is None:
            continue
        answered = {r.slug for r in rows if key in r.answers}
        kept = []
        for r in rows:
            if r.answers.get(key) == entry:
                kept.append(r)
            elif key not in r.answers and r.slug not in answered and (key != "net" or entry == "gross"):
                kept.append(replace(r, assumed={**r.assumed, key: entry}) if key == "net" else r)
        rows = kept
    return rows


def _list(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _several(type_name: str, names: Iterable[str]) -> str:
    return f"Several objects of {type_name}: {', '.join(sorted(names, key=lambda n: (n.casefold(), n)))}. Choose one."


def _one_value(rows: list[Row], name: str, spec: ObjectField, figures: Mapping[str, str]) -> Reading:
    """Step 4: more than one row of the object that differs in a key without an entry is a choice nobody made."""
    for key in DISTINGUISH:
        if key not in spec.distinguish or entry_of(key, spec, figures) is not None:
            continue
        answers = {r.answers.get(key) for r in rows}
        if len(answers) > 1:
            named = sorted(a for a in answers if a is not None)
            if key != "per":
                named.sort(key=spec.distinguish[key].index)
            return Reading(refused=f"{name} has values for {_list([*named, *([NOT_STATED] if None in answers else [])])}. Choose one.")
    return Reading(rows[0])


def _name_slug(row: Row) -> str:
    return slug_of(row.cell.object_name, None, []) if row.cell.object_name else row.slug


def resolve(calculation: Calculation, rows: list[Cell], reads: Iterable[Slot], year: int, wanted: Mapping[str, str],
            own_values: frozenset[Slot] = frozenset()) -> Resolved:
    """`rows`: all rows of objects the company has, the newest run first; `reads`: what the way reads of fields with an object, in the order of
    the formula; `wanted`: type id -> the object to read, the case's before the calculation's; `own_values`: the reads whose own cell has a value.
    A read without any row of an object stands on its own cell, and no object has it when that is empty."""
    by_type: dict[str, list[Slot]] = defaultdict(list)
    for slot in dict.fromkeys(reads):
        by_type[calculation.object_fields[slot[0]].type_id].append(slot)
    names = {f.id: f.name for f in calculation.fields}
    readings: dict[Slot, Reading] = {}
    choices, ties = [], {}
    for type_id, slots in by_type.items():
        found, choice, tie = _of_type(calculation, rows, slots, year, wanted.get(type_id), names, own_values)
        readings |= found
        choices.append(choice)
        if tie:
            ties[type_id] = tie
    return Resolved(readings, tuple(choices), ties)


def _of_type(calculation: Calculation, cells: list[Cell], slots: list[Slot], year: int, name: str | None,
             names: Mapping[str, str], own_values: frozenset[Slot]) -> tuple[dict[Slot, Reading], ObjectChoice, str | None]:
    spec_of = calculation.object_fields
    type_id, type_name = spec_of[slots[0][0]].type_id, spec_of[slots[0][0]].type_name
    figures = calculation.figures
    # 1. Rows: for each year the run with the newest settled row of the type's fields read, else the newest run.
    kept: dict[Slot, list[Row]] = {}
    readings: dict[Slot, Reading] = {}
    for y in dict.fromkeys(y for _, y in slots):
        wanted_ids = {f for f, at in slots if at == y}
        of_year = [c for c in cells if c.field_id in wanted_ids and c.year == y]
        run = next((c.run_id for c in of_year if c.is_settled), of_year[0].run_id if of_year else None)
        for f, at in slots:
            if at == y:
                ours = [row_of(c) for c in of_year if c.field_id == f]
                if not ours:
                    readings[f, y] = Reading(own_cell=True)
                else:
                    kept[f, y] = _narrow([r for r in ours if r.cell.run_id == run], spec_of[f], figures)
    objects: dict[str, list[Row]] = defaultdict(list)  # slug -> its rows left after the answers
    for rows in kept.values():
        for r in rows:
            objects[r.slug].append(r)
    called = {slug: next((r.cell.object_name for r in rows if r.cell.object_name), slug) for slug, rows in objects.items()}
    options = tuple(sorted(called.values(), key=lambda n: (n.casefold(), n)))
    # 3. Object: the case's or the calculation's, else the only one with a value for every field of the type read in the year of the result.
    tie = None
    chosen: str | None
    if name:
        target = slug_of(name, None, [])
        chosen = next((slug for slug, rows in objects.items() if target in {_name_slug(r) for r in rows}), None)
    else:
        own = [s for s, r in readings.items() if r.own_cell]
        needs = [s for s in (*kept, *own) if s[1] == year] or [*kept, *own]
        lacking = {slug: sum(s not in own_values if s in readings else not any(r.slug == slug and r.cell.value is not None for r in kept[s]) for s in needs)
                   for slug in objects}
        complete = [slug for slug, n in lacking.items() if n == 0]
        if len(complete) > 1:
            text = _several(type_name, (called[slug] for slug in complete))
            readings |= {s: Reading(refused=text) for s in kept}
            return readings, ObjectChoice(type_id, type_name, options, None), None
        if complete:
            chosen = complete[0]
        elif objects:
            fewest = min(lacking.values())
            first = sorted((slug for slug, n in lacking.items() if n == fewest), key=lambda slug: (called[slug].casefold(), called[slug]))
            chosen = first[0]
            tie = _several(type_name, (called[slug] for slug in first)) if len(first) > 1 else None
        else:
            chosen = None
    # 4. One value per read of the object chosen.
    for s, rows in kept.items():
        ours = [r for r in rows if r.slug == chosen] if chosen else []
        readings[s] = _one_value(ours, names[s[0]], spec_of[s[0]], figures) if ours else Reading()
    return readings, ObjectChoice(type_id, type_name, options, called.get(chosen) if chosen else None), tie
