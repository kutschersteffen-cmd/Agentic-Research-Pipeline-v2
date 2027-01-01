"""Calculations as text (spec calculation-workbench, "The formula"): the language of rules, but the last line gives a number or
shares, and the lines before it are named steps. The tree is `{"steps": [{"name", "formula"}], "result"}`; a step is read as
`{"step": <name>}`. Rules never get the new parts."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from typing import Any, NamedTuple

from arp.core.rule_formula.reading import ELSEWHERE, MAX_CHARACTERS, USAGE, _Kind, _KindCheck, _Node, _Parser, _resolve, _too_deep
from arp.core.rule_formula.tree import TOO_LONG, YES_NO_CALLS, FormulaError, FormulaField, Tree, by_name, children, misfit, walk
from arp.core.rule_formula.units import Unit, fit
from arp.core.rule_formula.writing import write

MAX_STEP_NAME = 60
UnitOf = Callable[[FormulaField], Unit | None]

EMPTY = "Write a formula."
YES_OR_NO = "A calculation needs a number, not yes or no."
ASKS = "A calculation cannot ask the report."
NAME_THE_LINE = "Give every line but the last a name, for example Total = …"
LAST_HAS_A_NAME = "The last line gives the result. Write it without a name."
OWN_RESULT = "A calculation cannot read its own result."
SHARES_ALONE = "shares(…) must be the whole last line."
SHARES_NEED_TEXT = "Shares need a text field."
NUMBER_NEEDS_NUMBER = "A number needs a number field."

_NOT_IN_A_NAME = set('[]"“”')


class _Line(NamedTuple):
    """One line of the text: where it stands, and the name it gives its formula."""

    start: int
    end: int
    name: str = ""
    name_span: tuple[int, int] = (0, 0)
    formula_start: int = 0


class _LineParser(_Parser):
    usage = USAGE | {
        "value_in": "Write value_in([Field], [Base year]).",
        "shares": "Write shares([Parts], [Group], [Total]).",
    }
    elsewhere = ELSEWHERE | {"falls", "rises"}

    def call_parts(self, name: str, args: list[_Node], percent: bool) -> dict[str, Any] | None:
        if name == "value_in":
            return {"field": args[0]["field"], "args": args[1:]} if len(args) == 2 and set(args[0]) == {"field"} else None
        if name == "shares":
            if len(args) != 3 or any(set(a) != {"field"} for a in args):
                return None
            args[1]["group"] = args[1].pop("field")
            return {"args": args}
        return super().call_parts(name, args, percent)


def _line(text: str, start: int, end: int) -> _Line:
    head, equals, _ = text[start:end].partition("=")
    name = head.strip()
    if not equals or not name or _NOT_IN_A_NAME & set(name) or head[-1] in "<>!":  # `[A] = 1` and `a <= 1` compare
        return _Line(start, end, formula_start=start)
    at = start + head.index(name)
    return _Line(start, end, name, (at, at + len(name)), start + len(head) + 1)


def _lines(text: str) -> list[_Line]:
    """Every line that is not empty; all but the last one have a name."""
    lines = [_line(text, *m.span()) for m in re.finditer(r"[^\r\n]+", text) if m[0].strip()]
    for line in lines[:-1]:
        if not line.name:
            raise FormulaError(NAME_THE_LINE, (line.start, line.end))
        if len(line.name) > MAX_STEP_NAME:
            raise FormulaError(misfit(line.name), line.name_span)
    if lines[-1].name:
        raise FormulaError(LAST_HAS_A_NAME, lines[-1].name_span)
    return lines


def _number_parts(node: _Node) -> Iterator[_Node]:
    """The node and everything in it that must be a number: all but the condition of an `if`."""
    yield node
    for child in children(node)[1:] if node.get("call") == "if" else children(node):
        yield from _number_parts(child)


def _check_gives_a_number(line: _Node, *, last: bool) -> None:
    for node in walk(line):
        if node.get("call") == "answer":
            raise FormulaError(ASKS, node.span)
        if node.get("call") == "shares" and not (last and node is line):
            raise FormulaError(SHARES_ALONE, node.span)
    for node in _number_parts(line):
        call = node.get("call")
        if node.keys() & {"op", "all", "any", "not"} or call in YES_NO_CALLS or isinstance(node.get("value"), bool):
            raise FormulaError(YES_OR_NO, node.span)


class _Names:
    """Puts field ids, the steps written so far and the group list in place of the typed names."""

    def __init__(self, fields: list[FormulaField], group: str | None) -> None:
        self.named, self.ids, self.group = by_name(fields), {f.id for f in fields}, group
        self.steps: dict[str, str] = {}  # in small letters -> as its own line writes it

    def add_step(self, line: _Line) -> None:
        key = line.name.casefold()
        if key in self.steps or key in self.named:
            raise FormulaError(f"“{line.name}” is already used. Choose another name.", line.name_span)
        self.steps[key] = line.name

    def resolve(self, line: _Node) -> None:
        for node in walk(line):
            if "group" in node:
                if self.group is None or node["group"].casefold() != self.group.casefold():
                    raise FormulaError(_LineParser.usage["shares"], node.span)
                node["group"] = self.group
            elif "field" in node and (step := self.steps.get(node["field"].casefold())):
                if "call" in node:  # a step has no other years and no rows
                    raise FormulaError(_LineParser.usage[node["call"]], node.span)
                node["step"] = step
                del node["field"]
            elif "field" in node:
                _resolve(node, self.named, self.ids)


class _NumberCheck(_KindCheck):
    """Kinds and units of a calculation, line by line; `steps` holds the units of the lines before."""

    def __init__(self, fields: list[FormulaField], result: FormulaField, unit_of: UnitOf | None) -> None:
        super().__init__(fields)
        self.result = result
        self.unit_of = unit_of or super().unit_of
        self.steps: dict[str, Unit | None] = {}

    def kind_of(self, node: _Node) -> _Kind:
        return _Kind("number", self.steps[node["step"]]) if "step" in node else super().kind_of(node)

    def of_field(self, node: _Node) -> _Kind:
        f = self.by_id[node["field"]]
        if f.id == self.result.id:
            raise FormulaError(OWN_RESULT, node.name_span)
        return super().of_field(node)

    def call(self, node: _Node) -> _Kind:
        if node["call"] == "value_in" and self.kind_of(node["args"][0]).kind != "number":
            raise FormulaError(_LineParser.usage["value_in"], node.span)
        if node["call"] == "shares":
            parts, _, total = node["args"]
            self.same_unit(node, parts, self.kind_of(parts).unit, total, self.kind_of(total).unit)
            return _Kind("text")
        return super().call(node)

    def number(self, line: _Node) -> Unit | None:
        for node in _number_parts(line):
            f = self.by_id.get(node.get("field"))
            if f and f.kind in ("yes_no", "text") and f.id != self.result.id and node.get("call") != "year":
                raise FormulaError(f"{f.name} is not a number.", node.name_span)
        kind = self.kind_of(line)
        if kind.kind != "number":  # a text in quotes
            raise self.misfit(line)
        return kind.unit

    def last_line(self, line: _Node) -> None:
        if line.get("call") == "shares":
            self.kind_of(line)
            if self.result.kind != "text":
                raise FormulaError(SHARES_NEED_TEXT, line.span)
            return
        unit = self.number(line)
        if self.result.kind == "text":
            raise FormulaError(NUMBER_NEEDS_NUMBER, line.span)
        wanted = self.unit_of(self.result)
        if not fit(unit, wanted):
            raise FormulaError(result_unit_differs(unit, wanted), line.span)


def result_unit_differs(is_in: Unit, wanted: Unit) -> str:
    return f"The result is in {is_in.short()}, not in {wanted.short()}."


def parse_calculation(text: str, fields: list[FormulaField], result: FormulaField, group: str | None = None, unit_of: UnitOf | None = None) -> Tree:
    """The tree of one way to calculate `result`; raises `FormulaError` with the one mistake to show, in the order of `parse`.
    `group` is the name of the calculation's group list. `unit_of` gives a field's unit when values are converted before they are calculated with."""
    if not text.strip():
        raise FormulaError(EMPTY)
    if len(text) > MAX_CHARACTERS:
        raise FormulaError(TOO_LONG, (0, len(text)))
    lines = _lines(text)
    pairs = [(line, _LineParser(text, line.formula_start, line.end).whole()) for line in lines]
    *steps, (_, last) = pairs
    for line, formula in pairs:
        if _too_deep(formula):
            raise FormulaError(TOO_LONG, (line.start, line.end))
        _check_gives_a_number(formula, last=formula is last)
    names, check = _Names(fields, group), _NumberCheck(fields, result, unit_of)
    for line, formula in steps:
        names.resolve(formula)
        names.add_step(line)
    names.resolve(last)
    for line, formula in steps:
        check.steps[line.name] = check.number(formula)
    check.last_line(last)
    return {"steps": [{"name": line.name, "formula": formula} for line, formula in steps], "result": last}


def write_calculation(tree: Tree, fields: list[FormulaField]) -> str:
    """The calculation as text, one line per step."""
    return "\n".join([*(f"{step['name']} = {write(step['formula'], fields)}" for step in tree["steps"]), write(tree["result"], fields)])
