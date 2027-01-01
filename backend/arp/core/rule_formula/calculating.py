"""What a calculation gives for one year: a number or the parts of shares, or why there is none (spec calculation-workbench,
"How a result is made"). Every read names its year, so the caller only looks values up."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal

from arp.core.rule_formula.checking import Fact, Facts, Reason, _Evaluation, _Undecided
from arp.core.rule_formula.tree import KEY_WITH_UNIT, NO_TABLES, FormulaField, FormulaTable, Read, Tree, can_be_key, is_number
from arp.core.rule_formula.units import number_text
from arp.core.rule_formula.writing import LEVEL, _Text, shown

FIRST_YEAR, LAST_YEAR = 1900, 2100
NOT_FOUND = "not found"  # in a worked formula, for a part without a value


class Refused(Exception):
    """A value that exists but cannot be used; `Facts` raises it with the reason to show."""


class NotKnownYet(_Undecided):
    """`Facts` raises it for a value that cannot be looked up yet: whatever reads it is undecided, `found` too."""

    def __init__(self, read: Read) -> None:
        super().__init__(("missing", read.field_id))


@dataclass(frozen=True)
class Parts:
    """What shares are made from: the rows, each with its `part`, and the total."""

    rows: tuple[Fact, ...]
    total: Fact
    total_name: str


@dataclass(frozen=True)
class Calculated:
    """A `value`, or `parts` for shares; without either, `missing` names the inputs, `refused` says why, or both."""

    reads: tuple[Read, ...]  # every value asked for, in the order of the formula, each with its year
    value: Fact | None = None
    worked: str | None = None  # the formula with the values in place of the names
    parts: Parts | None = None
    missing: tuple[str, ...] = ()
    refused: str | None = None


@dataclass
class _Line:
    """What one line of the calculation gave, and what it read to get there."""

    asked: dict[Read, None] = field(default_factory=dict)
    steps: set[str] = field(default_factory=set)
    found: Fact | tuple[tuple[Reason, str], ...] = ()  # the value, or why there is none


class _Calculation(_Evaluation):
    def __init__(self, fields: list[FormulaField], facts: Facts, year: int, tables: Mapping[str, FormulaTable]) -> None:
        super().__init__(fields, facts)
        self.year, self.tables = year, tables
        self.lines: dict[str, _Line] = {}  # by the name of the step
        self.line = _Line()  # the one that is calculated
        self.values: dict[int, Fact] = {}  # id of a node -> its value, for the worked formula
        self.undecided: set[int] = set()  # ids of the conditions that lack a value
        self.given: dict[Read, Fact] = {}  # what each read gave
        self.rows: dict[int, Read] = {}  # id of a `lookup` -> the row it read

    def label(self, read: Read) -> str:
        if read.table:
            return " for ".join(filter(None, [self.tables[read.table].name, read.row]))
        return read.label(self.names[read.field_id], self.year)

    def in_its_year(self, read: Read) -> Read:
        if read.table:
            return read
        year = self.year - read.years_back if read.year is None else read.year
        return Read(read.field_id, all_rows=read.all_rows, year=year)

    def fact(self, read: Read) -> Fact:
        read = self.in_its_year(read)
        self.line.asked[read] = None
        try:
            self.given[read] = super().fact(read)
            return self.given[read]
        except Refused as why:
            raise _Undecided(("no_result", str(why))) from why

    def is_found(self, read: Read) -> bool:
        read = self.in_its_year(read)
        self.line.asked[read] = None
        try:
            rows = [fact for fact in self.facts(read) if fact.value is not None]
        except Refused as why:  # a value is there, but nobody can say which or in what unit
            rows = [Fact(str(why))]
        self.given.update({read: rows[0]} if rows else {})
        return bool(rows)

    def run_steps(self, steps: list[Tree]) -> None:
        """In order, so that a long row of steps is no deep recursion. A step without a value counts only where it is read."""
        for step in steps:
            self.line = self.lines[step["name"]] = _Line()
            try:
                self.line.found = self.value(step["formula"])
            except _Undecided as why:
                self.line.found = why.problems
        self.line = _Line()

    def read_by_result(self) -> tuple[list[str], tuple[Read, ...]]:
        """The steps the last line was made from, and every value asked for. What nobody read, such as a step in the part of an `if`
        that was not chosen, must not hold the result back."""
        needed = set(self.line.steps)
        for name, line in reversed(self.lines.items()):
            if name in needed:
                needed |= line.steps
        names = [name for name in self.lines if name in needed]
        return names, tuple(dict.fromkeys(read for line in [*(self.lines[n] for n in names), self.line] for read in line.asked))

    def value(self, node: Tree) -> Fact:
        if "step" in node:
            self.line.steps.add(node["step"])
            found = self.lines[node["step"]].found
        else:
            found = super().value(node)
        if not isinstance(found, Fact):
            raise _Undecided(*found)
        self.values[id(node)] = found
        return found

    def holds(self, node: Tree) -> bool:
        try:
            held = super().holds(node)
        except _Undecided:
            self.undecided.add(id(node))
            raise
        self.values[id(node)] = Fact(held)
        return held

    def call(self, node: Tree) -> Fact:
        if node["call"] == "lookup":
            return self.fact(self.looked_up(node))
        if node["call"] != "value_in":
            return super().call(node)
        year = self.value(node["args"][0]).value
        if year != int(year) or not FIRST_YEAR <= year <= LAST_YEAR:
            raise _Undecided(("no_result", f"{shown(year)} is not a year."))
        return self.fact(Read(node["field"], year=int(year)))

    def looked_up(self, node: Tree) -> Read:
        """The row of the table: a number is looked up by its text, `2030`."""
        key = self.value(node["args"][0]) if node["args"] else None
        if key and not can_be_key(key.unit):
            raise _Undecided(("no_result", KEY_WITH_UNIT))
        self.rows[id(node)] = Read(None, table=node["table"], row=key and shown(key.value))
        return self.rows[id(node)]

    def shares(self, node: Tree) -> Parts:
        parts, _, total = node["args"]
        rows = Read(parts["field"], all_rows=True)
        added, whole = self.every([lambda: self.fact(rows), lambda: self.value(total)])
        self.joint_unit(added, whole)
        return Parts(tuple(self.facts(self.in_its_year(rows))), whole, total.get("step") or self.names[total["field"]])


class _Worked(_Text):
    """The formula with the values it was calculated with. What was not looked at, such as the other part of an `if`, is left out."""

    signs = {"+": "+", "-": "-", "*": "×", "/": "÷"}
    functions = ("abs", "min", "max", "year", "about", "contains", "found", "lookup")  # written as functions of their values

    def __init__(self, evaluation: _Calculation) -> None:
        super().__init__(evaluation.fields, evaluation.tables)
        self.evaluation, self.values, self.undecided = evaluation, evaluation.values, evaluation.undecided

    def line(self, node: Tree) -> str:
        """A whole line. One that gives yes, no or a text says what decided it: `30 > 25: yes`, `high, because 30 > 25`."""
        value, because = self.values[id(node)].value, ""
        if is_number(value):
            return self.write(node)
        while node.get("call") == "if":
            condition, result = node["args"][0], self.chosen_part(node)
            because = ", because " + (self.write(condition) if result is node["args"][1] else f"not {self.statement(condition, 'all', 'any')}")
            node = result
        text = self.write(node)
        return f"{text}: {shown(value)}" if isinstance(value, bool) and text != shown(value) else shown(value) + because

    def chosen_part(self, node: Tree) -> Tree:
        """The result of an `if` that was calculated; the other one has no value."""
        return next(part for part in node["args"][1:] if id(part) in self.values)

    def found(self, node: Tree) -> list[Tree]:
        """The parts of a `sum_found` that have a value; a single one stands for the whole sum."""
        return [part for part in node["args"] if id(part) in self.values]

    def level(self, node: Tree) -> int:
        if node.get("call") == "if":
            return self.level(self.chosen_part(node))
        if node.get("call") == "sum_found":
            found = self.found(node)
            return LEVEL["+"] if len(found) > 1 else self.level(found[0])
        if node.get("call") == "at_least":
            return 0
        if "calc" in node or node.get("call") in self.functions or not is_number(self.values[id(node)].value):
            return super().level(node)
        return 0 if self.values[id(node)].value < 0 else super().level(node)

    def side(self, node: Tree) -> str:
        return self.write(node) if is_number(self.values[id(node)].value) else super().side(node)

    def statement(self, node: Tree, *inside: str) -> str:
        if id(node) in self.undecided:
            return self.write(node)
        if node.get("call") == "if":
            return self.statement(self.chosen_part(node), *inside)
        return f"({self.write(node)})" if node.get("call") == "at_least" else super().statement(node, *inside)

    def write(self, node: Tree) -> str:
        if id(node) in self.undecided:
            return NOT_FOUND
        for key in ("all", "any"):
            looked_at = [part for part in node.get(key, ()) if id(part) in self.values or id(part) in self.undecided]
            if looked_at and len(looked_at) < len(node[key]):  # the first parts settled it
                return self.write(looked_at[0] if len(looked_at) == 1 else {key: looked_at})
        if node.get("call") == "if":
            return self.write(self.chosen_part(node))
        if node.get("call") == "sum_found":
            found = self.found(node)
            return " + ".join(self.inside(part, LEVEL["+"]) for part in found) if len(found) > 1 else self.write(found[0])
        if node.get("call") == "at_least":
            held = sum(id(part) in self.values and self.values[id(part)].value for part in node["args"])
            return f"{held} of {len(node['args'])} hold, at least {node['n']} needed"
        if node.keys() & {"all", "any", "not", "op", "calc", "value"} or node.get("call") in self.functions:
            return super().write(node)
        return self.typed(self.values[id(node)].value)

    def call(self, node: Tree) -> str:
        if node["call"] != "lookup":
            return super().call(node)
        read = self.evaluation.rows[id(node)]
        key = f', "{read.row}"' if read.row else ""
        return f'lookup("{self.tables[node["table"]].name}"{key}) [{self.typed(self.evaluation.given[read].value)}]'

    def name(self, field_id: str) -> str:
        """The value of the field a function reads."""
        read = self.evaluation.in_its_year(Read(field_id))
        return self.typed(self.evaluation.given[read].value) if read in self.evaluation.given else NOT_FOUND

    def typed(self, value: bool | float | str) -> str:
        return plain_number(value) if is_number(value) else self.constant(value)

    def constant(self, value: bool | float | str) -> str:  # a number as it was typed, however small
        return f"{Decimal(number_text(value)):,f}" if is_number(value) else super().constant(value)


def plain_number(value: float) -> str:
    """With commas for thousands and at most 4 decimals."""
    return f"{round(value, 4) + 0.0:,.4f}".rstrip("0").rstrip(".")  # + 0.0 makes a rounded -0 a 0


def _worked(steps: list[Tree], result: Tree, evaluation: _Calculation) -> str:
    text = _Worked(evaluation)
    lines = [f"{s['name']} = {text.line(s['formula'])}" for s in steps if isinstance(evaluation.lines[s["name"]].found, Fact)]
    return "\n".join([*lines, text.line(result)])


def calculate(tree: Tree, fields: list[FormulaField], facts: Facts, year: int, tables: Mapping[str, FormulaTable] = NO_TABLES) -> Calculated:
    """One way, for the year of the result. `facts` gives the rows of a `Read` with its `year`, or the one row of a table; it may raise
    `Refused`. `tables`: the reference tables by id, for their names."""
    evaluation, last = _Calculation(fields, facts, year, tables), tree["result"]
    evaluation.run_steps(tree["steps"])
    try:
        found = evaluation.shares(last) if last.get("call") == "shares" else evaluation.value(last)
    except _Undecided as why:
        _, reads = evaluation.read_by_result()
        lacking = {name for reason, name in why.problems if reason == "missing"}
        missing = tuple(dict.fromkeys(name for read in reads if (name := evaluation.label(read)) in lacking))
        refused = next((text for reason, text in why.problems if reason != "missing"), None)
        return Calculated(reads, missing=missing, refused=refused)
    names, reads = evaluation.read_by_result()
    if isinstance(found, Parts):
        return Calculated(reads, parts=found)
    steps = [step for step in tree["steps"] if step["name"] in names]
    return Calculated(reads, value=found, worked=_worked(steps, last, evaluation))
