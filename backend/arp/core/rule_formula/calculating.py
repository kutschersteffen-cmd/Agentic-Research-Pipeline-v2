"""What a calculation gives for one year: a number or the parts of shares, or why there is none (spec calculation-workbench,
"How a result is made"). Every read names its year, so the caller only looks values up."""

from __future__ import annotations

from dataclasses import dataclass

from arp.core.rule_formula.checking import Fact, Facts, _Evaluation, _Undecided
from arp.core.rule_formula.tree import FormulaField, Read, Tree
from arp.core.rule_formula.writing import LEVEL, _Text, shown

FIRST_YEAR, LAST_YEAR = 1900, 2100


class Refused(Exception):
    """A value that exists but cannot be used; `Facts` raises it with the reason to show."""


@dataclass(frozen=True)
class Calculated:
    """`number`, or `parts` and `total` of shares; without either, `missing` names the inputs or `refused` says why."""

    reads: tuple[Read, ...]  # every value asked for, in the order of the formula, each with its year
    number: Fact | None = None
    worked: str | None = None  # the formula with the numbers in place of the names
    parts: tuple[Fact, ...] = ()
    total: Fact | None = None
    missing: tuple[str, ...] = ()
    refused: str | None = None


class _Calculation(_Evaluation):
    def __init__(self, fields: list[FormulaField], facts: Facts, year: int) -> None:
        super().__init__(fields, facts)
        self.year = year
        self.steps: dict[str, Fact | _Undecided] = {}
        self.asked: dict[Read, None] = {}

    def label(self, read: Read) -> str:
        return label(read, self.names[read.field_id], self.year)

    def dated(self, read: Read) -> Read:
        year = self.year - read.years_back if read.year is None else read.year
        return Read(read.field_id, all_rows=read.all_rows, year=year)

    def fact(self, read: Read) -> Fact:
        read = self.dated(read)
        self.asked[read] = None
        try:
            return super().fact(read)
        except Refused as why:
            raise _Undecided(("no_result", str(why))) from why

    def run_steps(self, steps: list[Tree]) -> None:
        """In order, so that a long row of steps is no deep recursion. A step without a value counts only where it is read."""
        for step in steps:
            try:
                self.steps[step["name"]] = self.value(step["formula"])
            except _Undecided as why:
                self.steps[step["name"]] = why

    def value(self, node: Tree) -> Fact:
        if "step" not in node:
            return super().value(node)
        held = self.steps[node["step"]]
        if isinstance(held, _Undecided):
            raise _Undecided(*held.problems)
        return held

    def call(self, node: Tree) -> Fact:
        if node["call"] != "value_in":
            return super().call(node)
        year = self.value(node["year"]).value
        if year != int(year) or not FIRST_YEAR <= year <= LAST_YEAR:
            raise _Undecided(("no_result", f"{shown(year)} is not a year."))
        return self.fact(Read(node["field"], year=int(year)))

    def shares(self, parts: Tree, total: Tree) -> tuple[tuple[Fact, ...], Fact]:
        rows = Read(parts["field"], all_rows=True)
        added, whole = self.every([lambda: self.fact(rows), lambda: self.value(total)])
        self.joint_unit(added, whole)
        return tuple(self.facts(self.dated(rows))), whole


class _Worked(_Text):
    """The formula with the numbers it was calculated with."""

    signs = {"+": "+", "-": "-", "*": "×", "/": "÷"}

    def __init__(self, evaluation: _Calculation) -> None:
        super().__init__(evaluation.fields)
        self.evaluation = evaluation

    def found(self, node: Tree) -> list[Tree]:
        """The parts of a `sum_found` that have a value."""
        return [part for part in node["args"] if self.number(part) is not None]

    def number(self, node: Tree) -> float | None:
        try:
            return self.evaluation.value(node).value
        except _Undecided:
            return None

    def level(self, node: Tree) -> int:
        if node.get("call") == "sum_found":
            return LEVEL["+"] if len(self.found(node)) > 1 else self.level(self.found(node)[0])
        if "calc" in node or node.get("call") == "abs":
            return super().level(node)
        return 0 if self.number(node) < 0 else super().level(node)

    def write(self, node: Tree) -> str:
        if "calc" in node:
            return self.calculation(node)
        if node.get("call") == "abs":
            return f"abs({self.write(node['args'][0])})"
        if node.get("call") == "sum_found":
            found = self.found(node)
            return " + ".join(self.inside(part, LEVEL["+"]) for part in found) if len(found) > 1 else self.write(found[0])
        return plain_number(self.number(node))


def plain_number(value: float) -> str:
    """With commas for thousands and at most 4 decimals."""
    return f"{round(value, 4) + 0.0:,.4f}".rstrip("0").rstrip(".")  # + 0.0 makes a rounded -0 a 0


def label(read: Read, name: str, year: int) -> str:
    """How a reason names the value: with its year when that is not the year of the result."""
    return name if read.year == year else f"{name} {read.year}"


def _worked(tree: Tree, evaluation: _Calculation) -> str:
    text = _Worked(evaluation)
    steps = [f"{s['name']} = {text.write(s['formula'])}" for s in tree["steps"] if isinstance(evaluation.steps[s["name"]], Fact)]
    return "\n".join([*steps, text.write(tree["result"])])


def calculate(tree: Tree, fields: list[FormulaField], facts: Facts, year: int) -> Calculated:
    """One way, for the year of the result. `facts` gives the rows of a `Read` with its `year`; it may raise `Refused`."""
    evaluation = _Calculation(fields, facts, year)
    evaluation.run_steps(tree["steps"])
    last = tree["result"]
    try:
        if last.get("call") == "shares":
            parts, total = evaluation.shares(last["args"][0], last["args"][2])
            return Calculated(tuple(evaluation.asked), parts=parts, total=total)
        number = evaluation.value(last)
        return Calculated(tuple(evaluation.asked), number=number, worked=_worked(tree, evaluation))
    except _Undecided as why:
        reads = tuple(evaluation.asked)
        lacking = {name for reason, name in why.problems if reason == "missing"}
        missing = tuple(dict.fromkeys(name for read in reads if (name := evaluation.label(read)) in lacking))
        return Calculated(reads, missing=missing, refused=None if missing else why.verdict().detail)
