"""What a rule says about values: kept, broken, not checked, or it does not apply."""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Collection, Iterable, Mapping
from contextlib import suppress
from dataclasses import dataclass, replace
from typing import Any, Literal

from arp.core.rule_formula.tree import (
    FormulaField,
    FormulaTable,
    Read,
    Tree,
    compared_over_years,
    full_date,
    is_number,
    reads,
    reads_of,
)
from arp.core.rule_formula.units import Unit, fit, read_unit, times
from arp.core.rule_formula.writing import at_power, shown

SAME = 1e-9  # two numbers whose gap is at most this share of the larger one count as equal


@dataclass(frozen=True)
class Fact:
    """A value found for a `Read`. `value` None: something was found that no formula can use, such as a number without its unit."""

    value: bool | float | str | None
    unit: Unit | None = None
    page: int | None = None
    part: str = ""  # the row's name, for a value that is one of several

    def unit_text(self) -> str:
        return self.unit.short() if self.unit and (self.unit.parts or self.unit.percent) else ""


# The values found for a read. More than one is a choice nobody made, except for `all_rows`.
Facts = Callable[[Read], list[Fact]]

Outcome = Literal["kept", "broken", "not_checked", "does_not_apply"]
Reason = Literal["missing", "several_values", "units_differ", "no_result"]
_REASONS: tuple[Reason, ...] = ("missing", "several_values", "units_differ", "no_result")  # the first one that occurs is the one named


@dataclass(frozen=True)
class Verdict:
    outcome: Outcome
    reason: Reason | None = None
    detail: str = ""


class _Undecided(Exception):
    """A part without a result: every reason in it, in the order of the text. For `missing` the text is the name of what is missing."""

    def __init__(self, *problems: tuple[Reason, str]) -> None:
        super().__init__(problems)
        self.problems = problems

    def verdict(self) -> Verdict:
        reason = min((r for r, _ in self.problems), key=_REASONS.index)
        texts = list(dict.fromkeys(text for r, text in self.problems if r == reason))
        return Verdict("not_checked", reason, f"Not found: {', '.join(texts)}." if reason == "missing" else texts[0])


def _same(a: float, b: float) -> bool:
    return abs(a - b) <= SAME * max(abs(a), abs(b))


def _compare(op: str, a: bool | float | str, b: bool | float | str) -> bool:
    if isinstance(a, str):  # only dates, written year first, are smaller or larger
        a, b = a.casefold(), b.casefold()
        return {"<=": a <= b, "<": a < b, ">=": a >= b, ">": a > b, "=": a == b, "!=": a != b}[op]
    if isinstance(a, bool):
        return (a == b) is (op == "=")
    same = _same(a, b)
    return {"<=": same or a < b, "<": not same and a < b, ">=": same or a > b, ">": not same and a > b, "=": same, "!=": not same}[op]


def _calculate(sign: str, a: float, b: float) -> float:
    a, b = float(a), float(b)  # whole numbers of any length would make `9 ^ 9 ^ 9 ^ 9` run for ever
    if sign == "/" and b == 0:
        raise _Undecided(("no_result", "Division by zero."))
    try:
        result = {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b, "/": lambda: a / b, "^": lambda: a**b}[sign]()
    except (OverflowError, ZeroDivisionError):
        result = math.inf
    if isinstance(result, complex) or not math.isfinite(result):
        raise _Undecided(("no_result", "The calculation has no result."))
    return result


class _Evaluation:
    tables: Mapping[str, FormulaTable] = {}  # by id, where the place has `lookup`

    def __init__(self, fields: list[FormulaField], facts: Facts, over_years: Collection[str] = ()) -> None:
        self.fields = fields
        self.names = {f.id: f.name for f in fields}
        self.dates = {f.id for f in fields if f.kind == "date"}
        self.facts = facts
        self.over_years = over_years

    def label(self, read: Read) -> str:
        return read.label(self.names.get(read.field_id, ""))

    def fact(self, read: Read) -> Fact:
        found = self.facts(read)
        if not found or any(f.value is None for f in found):
            raise _Undecided(("missing", f"an answer to {self.label(read)}" if read.question else self.label(read)))
        if not read.all_rows and len(found) > 1:
            raise _Undecided(("several_values", f"Several values for {self.names.get(read.field_id, '')}."))
        return replace(self.added(found), page=None) if read.all_rows else found[0]

    def added(self, facts: list[Fact]) -> Fact:
        total = facts[0]
        for f in facts[1:]:
            total = Fact(_calculate("+", total.value, f.value), self.joint_unit(total, f))
        return total

    def joint_unit(self, a: Fact, b: Fact) -> Unit | None:
        if not fit(a.unit, b.unit):
            raise _Undecided(("units_differ", f"Units differ: {a.unit.short()} and {b.unit.short()}."))
        return b.unit if a.unit is None else a.unit

    def every(self, parts: list[Callable[[], Fact]]) -> list[Fact]:
        """The values of all parts, or every reason why some have none."""
        values, problems = [], []
        for part in parts:
            try:
                values.append(part())
            except _Undecided as why:
                problems += why.problems
        if problems:
            raise _Undecided(*problems)
        return values

    def value(self, node: Tree) -> Fact:
        if "value" in node:
            return Fact(node["value"])
        if "calc" in node:
            return self.calculation(node)
        if "call" in node:
            return self.call(node)
        if "field" in node:
            return self.fact(*reads_of(node, self.over_years))
        return Fact(self.holds(node))

    def holds(self, node: Tree) -> bool:
        if "not" in node:
            return not self.holds(node["not"])
        if "op" in node:
            sides = (node["left"], node["right"])
            read = self.day if any(set(s) == {"field"} and s["field"] in self.dates for s in sides) else self.value
            a, b = self.every([lambda s=s: read(s) for s in sides])
            self.joint_unit(a, b)
            return _compare(node["op"], a.value, b.value)
        if "all" in node or "any" in node:
            return self.joined(node.get("all") or node["any"], settles="any" in node)
        return bool(self.value(node).value)

    def day(self, node: Tree) -> Fact:
        """A date field or a typed date, in a comparison of dates."""
        found = self.value(node)
        day = full_date(found.value)
        if day is None:
            raise _Undecided(("no_result", f"{self.names[node['field']]} has no full date."))
        return replace(found, value=day)

    def joined(self, parts: list[Tree], *, settles: bool) -> bool:
        """One yes settles an `or`, one no an `and`, whatever the others are."""
        problems: list[tuple[Reason, str]] = []
        for part in parts:
            try:
                if self.holds(part) is settles:
                    return settles
            except _Undecided as why:
                problems += why.problems
        if problems:
            raise _Undecided(*problems)
        return not settles

    def calculation(self, node: Tree) -> Fact:
        sign = node["calc"]
        first, *rest = self.every([lambda a=a: self.value(a) for a in node["args"]])
        if sign == "neg":
            return Fact(-first.value, first.unit)
        if sign == "^":
            for part, fact in zip(node["args"], (first, *rest), strict=True):
                if fact.unit and fact.unit.parts:
                    raise _Undecided(("units_differ", at_power(part, fact.unit, self.fields, self.tables)))
            return Fact(_calculate(sign, first.value, rest[0].value), first.unit and Unit())
        for other in rest:
            unit = self.joint_unit(first, other) if sign in "+-" else times(first.unit, other.unit, 1 if sign == "*" else -1)
            first = Fact(_calculate(sign, first.value, other.value), unit)
        return first

    def call(self, node: Tree) -> Fact:
        match node["call"]:
            case "about":
                return Fact(self.about(node))
            case "sum_found":
                return self.sum_found(node["args"])
            case "abs":
                inner = self.value(node["args"][0])
                return Fact(abs(inner.value), inner.unit)
            case "min" | "max":
                return self.extreme(node)
            case "if":
                return self.choice(*node["args"])
            case "at_least":
                return Fact(self.at_least(node["n"], node["args"]))
            case "contains":
                text = self.fact(*reads_of(node, self.over_years)).value.casefold()
                return Fact(any(word.casefold() in text for word in node["words"]))
            case "year":
                return self.year_of(*reads_of(node, self.over_years))
            case "found":
                return Fact(self.is_found(*reads_of(node, self.over_years)))
            case "falls" | "rises":
                return Fact(self.moves(node))
        return self.fact(*reads_of(node, self.over_years))

    def is_found(self, read: Read) -> bool:
        return bool(self.facts(read))

    def moves(self, node: Tree) -> bool:
        """`falls` or `rises`: the last year against the first."""
        values = self.every([lambda r=r: self.fact(r) for r in reads_of(node, self.over_years)])
        for later in values[1:]:
            self.joint_unit(values[0], later)
        return _compare("<" if node["call"] == "falls" else ">", values[-1].value, values[0].value)

    def extreme(self, node: Tree) -> Fact:
        """The value of `min` or `max`."""
        values = self.every([lambda a=a: self.value(a) for a in node["args"]])
        unit = None
        for fact in values:
            unit = self.joint_unit(Fact(None, unit), fact)
        return Fact((min if node["call"] == "min" else max)(fact.value for fact in values), unit)

    def choice(self, condition: Tree, result: Tree, otherwise: Tree | None = None) -> Fact:
        """`if`: only the part that is chosen is calculated."""
        chosen = result if self.holds(condition) else otherwise
        if chosen is None:
            raise _Undecided(("no_result", "No case applies."))
        return self.value(chosen)

    def at_least(self, n: int, conditions: list[Tree]) -> bool:
        """Reads no further once the answer is settled; undecided only while the open conditions could still change it."""
        held, still_open, problems = 0, 0, []
        for left, condition in zip(range(len(conditions), 0, -1), conditions, strict=True):
            if held >= n or held + still_open + left < n:
                break
            try:
                held += self.holds(condition)
            except _Undecided as why:
                still_open += 1
                problems += why.problems
        if held < n <= held + still_open:
            raise _Undecided(*problems)
        return held >= n

    def year_of(self, read: Read) -> Fact:
        year = re.match(r"[0-9]{4}(?![0-9])", self.fact(read).value)
        if year is None:
            raise _Undecided(("no_result", f"{self.label(read)} has no year."))
        return Fact(int(year[0]))

    def about(self, node: Tree) -> bool:
        a, b = self.every([lambda x=x: self.value(x) for x in node["args"]])
        self.joint_unit(a, b)
        within = node["abs"] if "abs" in node else node["pct"] / 100 * abs(b.value)
        return _same(a.value, b.value) or _compare("<=", abs(a.value - b.value), within)

    def sum_found(self, parts: list[Tree]) -> Fact:
        """The sum of the parts that have a value; a missing part is left out, one that is ambiguous leaves the sum open."""
        values, missing = [], []
        for part in parts:
            try:
                values.append(self.value(part))
            except _Undecided as why:
                if any(reason != "missing" for reason, _ in why.problems):
                    raise
                missing += why.problems
        if not values:
            raise _Undecided(*missing)
        return self.added(values)


def values_read(wanted: Iterable[Read], fields: list[FormulaField], facts: Facts) -> list[tuple[Read, str, Fact]]:
    """Each read with its label and its value; what is missing or ambiguous is left out."""
    evaluation, out = _Evaluation(fields, facts), []
    for read in wanted:
        with suppress(_Undecided):
            out.append((read, evaluation.label(read), evaluation.fact(read)))
    return out


def _found_text(values: list[tuple[Read, str, Fact]]) -> str:
    """`Found <name> = <value> <unit> (p. <n>), …`"""
    texts = [f"{label} = {shown(fact.value)} {fact.unit_text()}".rstrip() + (f" (p. {fact.page})" if fact.page is not None else "") for _, label, fact in values]
    return f"Found {', '.join(texts)}." if texts else ""


def run_rule(test: Tree, only_if: Tree | None, fields: list[FormulaField], facts: Facts) -> Verdict:
    """What the rule says about the values `facts` gives."""
    def holds(tree: Tree) -> bool:
        return _Evaluation(fields, facts, compared_over_years(tree)).holds(tree)

    try:
        if only_if and not holds(only_if):
            return Verdict("does_not_apply", detail="The condition is not met.")
        kept = holds(test)
    except _Undecided as why:
        return why.verdict()
    return Verdict("kept") if kept else Verdict("broken", detail=_found_text(values_read(reads(only_if, test), fields, facts)))


def example_facts(values: dict[str, Any], fields: list[FormulaField]) -> Facts:
    """The values of an example, in the units of the fields; one of another kind than its field counts as missing."""
    by_id = {f.id: f for f in fields}

    def facts(read: Read) -> list[Fact]:
        given = values.get(read.key)
        if read.question:
            return [Fact(given)] if isinstance(given, bool) else []
        f = by_id[read.field_id]
        if given is None or isinstance(given, list) is not read.all_rows:
            return []
        unit = read_unit(f.unit, percent=f.percent) if f.kind == "number" else None
        fits = {"number": is_number, "yes_no": lambda v: isinstance(v, bool), "text": lambda v: isinstance(v, str), "date": lambda v: isinstance(v, str)}[f.kind]
        return [Fact(v if fits(v) else None, unit) for v in (given if read.all_rows else [given])]

    return facts
