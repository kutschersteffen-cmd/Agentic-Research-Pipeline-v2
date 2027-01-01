"""What a calculation is, what it reads and what it gives. Trees come from `read_way`; nothing here is stored yet."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Literal

from arp.argus.ledger_grid import SETTLED, Status
from arp.core.rule_formula import FormulaField, FormulaTable, Read, Tree, Unit, parse_calculation, read_unit, times
from arp.domains.argus.calculations.tables import Released
from arp.normalise.value import base_unit

State = Literal["refused", "missing", "check", "waiting", "calculated"]
Origin = Literal["read", "pick", "own", "left_out"]


@dataclass(frozen=True)
class Group:
    """The calculation's own list of what a part can belong to, such as industries."""

    name: str
    choices: tuple[str, ...]


@dataclass(frozen=True)
class ObjectField:
    """What a field with an `object_type` is: the type's id and name, and per key of `DISTINGUISH` the answers the field allows."""

    type_id: str
    type_name: str
    distinguish: Mapping[str, tuple[str, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class Calculation:
    result: FormulaField
    fields: list[FormulaField]
    ways: list[Tree]
    scope: str | None = None
    group: Group | None = None
    object_fields: Mapping[str, ObjectField] = field(default_factory=dict)  # field id -> what it is, for the fields that have one value per object
    figures: Mapping[str, str] = field(default_factory=dict)  # key of `DISTINGUISH` -> the answer to read
    objects: Mapping[str, str] = field(default_factory=dict)  # type id -> the name of the object to read
    tables: Mapping[str, FormulaTable] = field(default_factory=Released)  # the reference tables by id


@dataclass(frozen=True)
class Cell:
    """What the project shows for one company, field and year, or one row of a field with rows for segments (`basis` `segment:…`)."""

    field_id: str
    year: int
    value: float | str | bool | None
    unit: str | None = None
    status: Status = "approved"
    basis: str | None = None
    hidden_scale: bool = False  # the report states a scale that the unit lacks
    run_id: str | None = None
    item_key: str | None = None
    object_name: str | None = None  # a row of an object (`basis` `object:<type>:<slug>[:<key>=<answer>…]`): its name as printed

    @property
    def is_settled(self) -> bool:
        return self.status in SETTLED


@dataclass(frozen=True)
class Choice:
    """What a case does with one input: takes another stored value (`pick`: run id and item key), puts an own value in its place, or leaves it out.
    `shown` is what the cell said when the case was saved: its value, unit and basis."""

    pick: tuple[str, str] | None = None
    own: bool | float | str | None = None
    leave_out: bool = False
    shown: list | None = None


@dataclass(frozen=True)
class OwnCase:
    """What one company does differently in one year. `values` is keyed by field id, or `<field id>@<year>` for another year."""

    case_id: str
    year: int
    values: Mapping[str, Choice] = field(default_factory=dict)
    parts: Mapping[str, str] = field(default_factory=dict)
    formula: Tree | None = None
    names: Mapping[str, str] = field(default_factory=dict)  # field id -> name, for what `formula` reads
    accepted: tuple[str, ...] = ()  # the texts of the checks the analyst accepts
    objects: Mapping[str, str] = field(default_factory=dict)  # type id -> the name of the object to read, in place of the calculation's


@dataclass(frozen=True)
class Input:
    """A value the result was made from. Without a `cell` nothing was found."""

    field_id: str
    name: str  # with the year when it is not the year of the result
    year: int
    part: str | None = None
    cell: Cell | None = None
    origin: Origin = "read"  # `read`: what the project shows; the others are what a case put in its place
    object: str | None = None  # a row of an object: its name as printed
    answers: Mapping[str, str] = field(default_factory=dict)  # key -> answer, as the row states them
    assumed: Mapping[str, str] = field(default_factory=dict)  # `{"net": "gross"}` when a row without an answer was read as gross


@dataclass(frozen=True)
class Share:
    name: str
    share: float  # 0 to 100


@dataclass(frozen=True)
class ObjectChoice:
    """For one object type the way reads: the objects with a row left after the answers, and the one read (None when none was)."""

    type_id: str
    name: str
    options: tuple[str, ...]
    chosen: str | None


@dataclass(frozen=True)
class LookedUp:
    """A row of a reference table the result was made with."""

    table: str
    version: int
    key: str | None
    value: float | str
    unit: str | None
    source: str


@dataclass(frozen=True)
class Result:
    """One company and year. `reason` is the text of every state but `calculated`; `way` counts from 1."""

    state: State
    value: bool | float | str | None = None
    unit: str | None = None
    parts: list[Share] | None = None
    reason: str | None = None
    way: int | None = None
    worked: str | None = None
    inputs: tuple[Input, ...] = ()
    printed: float | str | bool | None = None
    printed_unit: str | None = None  # the printed value's own unit where it could not be converted to `unit` and stands as printed
    gap: float | None = None
    reads: tuple[Read, ...] = ()  # everything the ways that were tried asked for, also what the earlier ways lacked
    objects: tuple[ObjectChoice, ...] = ()
    tables: tuple[LookedUp, ...] = ()


@lru_cache(maxsize=1024)  # a project has few units, and reading one costs more than calculating with it
def in_base(unit: str | None, *, percent: bool = False) -> tuple[Unit | None, float]:
    """The unit in base units and the factor to it, `EUR million/GWh` part by part. What `base_unit` does not know stays as written."""
    if percent or (unit and base_unit(unit) == ("%", 1.0)):
        return Unit(percent=True), 1.0
    read = read_unit(unit)
    if read is None:
        return None, 1.0
    out, factor = Unit(), 1.0
    for name, power in read.parts.items():
        known, by = base_unit(name) or (name, 1.0)
        out, factor = times(out, Unit({known: power}), 1), factor * by**power
    return out, factor


def base_unit_of(f: FormulaField) -> Unit | None:
    return in_base(f.unit, percent=f.percent)[0]


def read_way(text: str, result: FormulaField, fields: list[FormulaField], group: Group | None = None) -> Tree:
    """The tree of one way; raises `FormulaError`. Units are compared as the values will be: MWh and GWh can be added."""
    return parse_calculation(text, fields, result, group and group.name, base_unit_of, Released())
