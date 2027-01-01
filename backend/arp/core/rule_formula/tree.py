"""The tree of a formula, the fields it can name and the values it reads. A tree is made of plain dicts, as it is stored."""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from arp.core.rule_formula.units import Unit

Tree = dict[str, Any]

MAX_TREE_DEPTH = 100  # nodes inside nodes; what is deeper could not be sent as JSON
MAX_NODES = 2000  # `a <= b <= c` holds `b` twice, so chains inside chains would double without an end
MAX_PARTS = 20  # conditions of `at_least`, numbers of `min` and `max`, words of `contains`
TOO_LONG = "The formula is too long. Split it into two rules."
COMPARE = ("<=", "<", ">=", ">", "=", "!=")
YES_NO_CALLS = {"about", "falls", "rises", "found", "answer", "at_least", "contains"}  # `if` gives what its results are, the others a value


@dataclass(frozen=True)
class FormulaField:
    id: str
    name: str
    kind: Literal["number", "yes_no", "text", "date", "made"]  # made: worked out from other fields
    unit: str | None = None
    percent: bool = False
    choices: tuple[str, ...] = ()

    def choice(self, text: str) -> str:
        """The text as the field's list writes it, whatever its capitals; raises `FormulaError` when it is not on the list."""
        found = next((c for c in self.choices if c.casefold() == text.casefold()), None)
        if found is None:
            raise FormulaError(f"“{text}” is not a choice of {self.name}.")
        return found


@dataclass(frozen=True)
class TableRow:
    key: str | None
    value: float | str
    source: str


@dataclass(frozen=True)
class FormulaTable:
    """The newest released version of a reference table, as `lookup` reads it."""

    id: str
    name: str
    key_name: str | None  # None: a single value, without keys
    kind: Literal["number", "text"]
    unit: str | None
    version: int
    rows: Mapping[str, TableRow]  # by `table_key`

    def row(self, key: str | None) -> TableRow | None:
        return self.rows.get(table_key(key))


NO_TABLES: Mapping[str, FormulaTable] = {}


def table_key(key: str | None) -> str:
    """How keys are compared: without regard to capitals and outer spaces. A single value stands at the empty key."""
    return (key or "").strip().casefold()


KEY_WITH_UNIT = "A key is a text or a number without a unit."


def can_be_key(unit: Unit | None) -> bool:
    """A number with a unit cannot: 5 GWh is calculated with as 5,000 MWh, so nobody could say which row it means. Years stay as they are."""
    return unit is None or unit.parts.keys() <= {"year", "years"}


def as_field(table: FormulaTable) -> FormulaField:
    """The table as far as kinds and units go: what `lookup` gives is like a field of that kind and unit."""
    return FormulaField(table.id, table.name, table.kind, table.unit)


class FormulaError(ValueError):
    """Why a text is no formula, and the characters of the text it means."""

    def __init__(self, message: str, span: tuple[int, int] = (0, 0), unknown: str | None = None) -> None:
        super().__init__(message)
        self.message, (self.start, self.end), self.unknown = message, span, unknown


def by_name(fields: list[FormulaField]) -> dict[str, list[FormulaField]]:
    """The fields a typed name can mean, whatever its capitals."""
    named: dict[str, list[FormulaField]] = {}
    for f in fields:
        named.setdefault(f.name.strip().casefold(), []).append(f)
    return named


def misfit(what: str) -> str:
    return f"“{what}” does not fit here."


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def full_date(text: str) -> str | None:
    """The day the text starts with, such as `2030-12-31`; None when it starts with no full date."""
    found = re.match(r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?![0-9])", text)
    try:
        return found and date.fromisoformat(found[0]).isoformat()
    except ValueError:  # the 31st of February
        return None


def children(node: Tree) -> list[Tree]:
    if "op" in node:
        return [node["left"], node["right"]]
    if "not" in node:
        return [node["not"]]
    return node.get("all") or node.get("any") or node.get("args") or []


def walk(node: Tree) -> Iterator[Tree]:
    """The node and everything in it, in the order of the text."""
    yield node
    for child in children(node):
        yield from walk(child)


@dataclass(frozen=True)
class Read:
    """One value a formula needs: a field's, one of a reference table, or the report's answer to a question. `key` names it in the examples of a rule."""

    field_id: str | None
    years_back: int = 0
    all_rows: bool = False
    question: str | None = None
    year: int | None = None  # a calculation names the year itself
    table: str | None = None  # `lookup`: the id of the table, and `row` the key
    row: str | None = None
    dated: bool = field(default=False, compare=False)  # the formula reads an earlier year too, so a row without a period will not do

    @property
    def key(self) -> str:
        if self.question:
            return f"?{self.question}"
        return f"{self.field_id}@all" if self.all_rows else f"{self.field_id}@-{self.years_back}" if self.years_back else self.field_id

    def label(self, name: str, year: int | None = None) -> str:
        """`year`: that of the result of a calculation."""
        if self.year is not None:
            return name if self.year == year else f"{name} {self.year}"
        if self.question:
            return f"“{self.question}”"
        if self.all_rows:
            return f"{name}, all rows"
        return name if not self.years_back else f"{name} a year earlier" if self.years_back == 1 else f"{name} {self.years_back} years earlier"


def compared_over_years(tree: Tree) -> set[str]:
    """The fields of which the tree reads an earlier year."""
    return {node["field"] for node in walk(tree) if node.get("call") in ("falls", "rises", "year_before")}


def reads_of(node: Tree, over_years: Collection[str]) -> list[Read]:
    if "question" in node:
        return [Read(None, question=node["question"])]
    if "field" not in node:
        return []
    call, field_id = node.get("call"), node["field"]
    if call in ("falls", "rises"):
        return [Read(field_id, back, dated=True) for back in reversed(range(node["years"]))]
    return [Read(field_id, years_back=int(call == "year_before"), all_rows=call == "total", dated=field_id in over_years)]


def reads(*trees: Tree | None) -> list[Read]:
    """Every value the trees read, each once, in the order of the text; the years of a series from old to new."""
    found: list[Read] = []
    for tree in filter(None, trees):
        over_years = compared_over_years(tree)
        found += [read for node in walk(tree) for read in reads_of(node, over_years)]
    return list(dict.fromkeys(found))


def rename_fields(tree: Tree, new: Callable[[str], str]) -> Tree:
    """The tree with other field ids."""
    def renamed(part: Any) -> Any:
        if isinstance(part, dict):
            return {k: new(v) if k == "field" else renamed(v) for k, v in part.items()}
        return [renamed(p) for p in part] if isinstance(part, list) else part

    return renamed(tree)


def rename_key(key: str, new: Callable[[str], str]) -> str:
    """An example's key (`Read.key`) with another field id."""
    if key.startswith("?"):
        return key
    field_id, at, rest = key.partition("@")
    return new(field_id) + at + rest
