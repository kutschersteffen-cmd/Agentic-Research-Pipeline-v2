"""What a calculation is, what it reads and what it gives. Trees come from `read_way`; nothing here is stored yet."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from arp.argus.ledger_grid import Status
from arp.core.rule_formula import FormulaField, Tree, Unit, parse_calculation, read_unit, times
from arp.normalise.value import base_unit

SETTLED = ("approved", "calculated", "not_disclosed")
State = Literal["refused", "missing", "check", "waiting", "calculated"]


@dataclass(frozen=True)
class Group:
    """The calculation's own list of what a part can belong to, such as industries."""

    name: str
    choices: tuple[str, ...]


@dataclass(frozen=True)
class Calculation:
    result: FormulaField
    fields: list[FormulaField]
    ways: list[Tree]
    scope: str | None = None
    group: Group | None = None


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

    @property
    def is_settled(self) -> bool:
        return self.status in SETTLED


@dataclass(frozen=True)
class Input:
    """A value the result was made from. Without a `cell` nothing was found."""

    field_id: str
    name: str  # with the year when it is not the year of the result
    year: int
    part: str | None = None
    cell: Cell | None = None


@dataclass(frozen=True)
class Share:
    name: str
    share: float  # 0 to 100


@dataclass(frozen=True)
class Result:
    """One company and year. `reason` is the text of every state but `calculated`; `way` counts from 1."""

    state: State
    value: float | str | None = None
    unit: str | None = None
    parts: list[Share] | None = None
    reason: str | None = None
    way: int | None = None
    worked: str | None = None
    inputs: tuple[Input, ...] = ()
    printed: float | str | bool | None = None
    gap: float | None = None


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


def _in_base(f: FormulaField) -> FormulaField:
    unit, _ = in_base(f.unit, percent=f.percent)
    return replace(f, unit=unit and (unit.short() if unit.parts or unit.percent else "1"))


def read_way(text: str, result: FormulaField, fields: list[FormulaField], group: Group | None = None) -> Tree:
    """The tree of one way; raises `FormulaError`. Units are compared as the values will be: MWh and GWh can be added."""
    return parse_calculation(text, [_in_base(f) for f in fields], _in_base(result), group and group.name)
