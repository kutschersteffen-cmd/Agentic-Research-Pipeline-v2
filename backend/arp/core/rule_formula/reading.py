"""From the typed text to the tree: spelling and structure first, then the field names, then kinds and units."""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping
from typing import Any, Literal, NamedTuple

from arp.core.rule_formula.tree import (
    COMPARE,
    MAX_NODES,
    MAX_PARTS,
    MAX_TREE_DEPTH,
    TOO_LONG,
    YES_NO_CALLS,
    FormulaError,
    FormulaField,
    FormulaTable,
    Tree,
    by_name,
    children,
    full_date,
    is_number,
    misfit,
    walk,
)
from arp.core.rule_formula.units import Unit, fit, read_unit, times
from arp.core.rule_formula.writing import at_power, say, write

MAX_CHARACTERS = 2000
MAX_QUESTION = 300
MAX_QUESTIONS = 3  # different ones, in the formula and its condition together
MAX_NESTED = 50  # parentheses, functions, `not`, the minus sign and `^`

EMPTY = "Write a formula, or pick a ready-made rule."
NOT_FINISHED = "The formula is not finished."
NOT_CLOSED = "A closing ) is missing."
IS_NUMBER = "This gives a number. Compare it with something, for example <= 100."
OTHER_KIND = "Both sides must be of the same kind."
ONLY_EQUAL = "Yes, no and texts can only be compared with = or !=."
PERCENT_SIGN = "Write % only as the last part of about(…). Percent fields hold 0 to 100."
LONG_QUESTION = "A question has at most 300 characters."
MANY_QUESTIONS = "A rule can ask at most 3 questions."
USAGE = {
    "about": "Write about(a, b, 2 %) or about(a, b, 0.5).",
    "year_before": "Write year_before([Field]).",
    "sum_found": "Write sum_found(a, b).",
    "total": "Write total([Field]).",
    "falls": "Write falls([Field], 5), with 2 to 10 years.",
    "rises": "Write rises([Field], 5), with 2 to 10 years.",
    "found": "Write found([Field]).",
    "abs": "Write abs(a).",
    "answer": 'Write answer("question").',
    "if": "Write if(condition, a, b) or if(condition, a).",
    "at_least": "Write at_least(2, a, b, c), with conditions after the number.",
    "min": "Write min(a, b).",
    "max": "Write max(a, b).",
    "contains": 'Write contains([Field], "word").',
    "year": "Write year([Date field]).",
}
LOOKUP = 'Write lookup("Table", key) or lookup("Limit").'
ELSEWHERE = {"lookup", "nearest", "peer_rank"}  # functions of the language that this place does not have
_FIELD_KINDS = {"total": "number", "falls": "number", "rises": "number", "contains": "text", "year": "date"}  # what the field in a function must be


class _Node(dict):
    """A node of the tree while it is read, with the characters it came from."""

    span: tuple[int, int] = (0, 0)
    name_span: tuple[int, int] = (0, 0)  # of the field name in it
    size: int = 1  # nodes in it, with itself


class _Token(NamedTuple):
    kind: Literal["field", "text", "number", "word", "sign", "other", "end"]
    value: str
    start: int
    end: int
    typed: str


_TOKENS = re.compile(
    r"""\s*(?:\[(?P<field>[^\[\]]*)\]|"(?P<text>[^"]*)"|(?P<number>\d+(?:\.\d+)?)|(?P<word>[^\W\d]\w*)"""
    r"""|(?P<sign><=|>=|!=|[-<>=+*/^(),%≤≥≠×÷−])|(?P<unfinished>\[[^\]]*$|"[^"]*$)|(?P<other>\S))""")
_SAME_SIGN = {"≤": "<=", "≥": ">=", "≠": "!=", "×": "*", "÷": "/", "−": "-"}


def _tokens(text: str, start: int, end: int) -> list[_Token]:
    end = start + len(text[start:end].rstrip())
    out = []
    for m in _TOKENS.finditer(text, start, end):
        kind = m.lastgroup
        value = _SAME_SIGN.get(m[kind], m[kind]) if kind == "sign" else m[kind]
        out.append(_Token("end" if kind == "unfinished" else kind, value, m.start(kind) - (kind in ("field", "text")), m.end(), m[0].strip()))
    return [*out, _Token("end", "", end, end, "")]


class _Parser:
    """Spelling and structure only: field names stay as typed, kinds and units are not looked at. One method per level, loosest first."""

    usage = USAGE
    elsewhere = ELSEWHERE

    def __init__(self, text: str, start: int = 0, end: int | None = None) -> None:
        self.tokens, self.at, self.nested = _tokens(text, start, len(text) if end is None else end), 0, 0

    @property
    def token(self) -> _Token:
        return self.tokens[self.at]

    def take(self, kind: str, *values: str) -> _Token | None:
        token = self.token
        if token.kind != kind or (values and (token.value.lower() if kind == "word" else token.value) not in values):
            return None
        self.at += 1
        return token

    def misplaced(self) -> FormulaError:
        token = self.token
        span = (token.start, token.end)
        if token.kind == "end":
            return FormulaError(NOT_FINISHED, span)
        if token.value == "%":
            return FormulaError(PERCENT_SIGN, span)
        if token.kind == "word" and token.value.lower() not in {*self.usage, *self.elsewhere, "yes", "no", "and", "or", "not"}:
            return FormulaError(f"“{token.typed}” is not a function. Field names stand in [ ].", span)
        return FormulaError(misfit(token.typed), span)

    def node(self, start: int, **parts: Any) -> _Node:
        node = _Node(parts)
        node.span = (start, self.tokens[self.at - 1].end)
        node.size = 1 + sum(child.size for child in children(node))
        if node.size > MAX_NODES:
            raise FormulaError(TOO_LONG)
        return node

    def deeper(self, read: Callable[[], Any]) -> Any:
        self.nested += 1
        if self.nested > MAX_NESTED:
            raise FormulaError(TOO_LONG)
        inner = read()
        self.nested -= 1
        return inner

    def whole(self) -> _Node:
        node = self.either()
        if self.token.kind != "end" or self.token.value:  # an "end" with a value is a name or text without its closing sign
            raise self.misplaced()
        return node

    def either(self) -> _Node:
        return self.joined("or", "any", self.both)

    def both(self) -> _Node:
        return self.joined("and", "all", self.negated)

    def joined(self, word: str, key: str, part: Callable[[], _Node]) -> _Node:
        start, parts = self.token.start, [part()]
        while self.take("word", word):
            parts.append(part())
        return parts[0] if len(parts) == 1 else self.node(start, **{key: parts})

    def negated(self) -> _Node:
        start = self.token.start
        if self.take("word", "not"):
            return self.node(start, **{"not": self.deeper(self.negated)})
        return self.comparison()

    def comparison(self) -> _Node:
        start, left = self.token.start, self.sum()
        found: list[_Node] = []
        while len(found) < 2 and (op := self.take("sign", *COMPARE)):
            right = self.sum()
            found.append(self.node(start, left=left, op=op.value, right=right))
            left = right
        return left if not found else found[0] if len(found) == 1 else self.node(start, all=found)

    def sum(self) -> _Node:
        return self.calculated(("+", "-"), self.product)

    def product(self) -> _Node:
        return self.calculated(("*", "/"), self.signed)

    def calculated(self, signs: tuple[str, ...], part: Callable[[], _Node]) -> _Node:
        """`a - b - c` is one node, so that a long sum is not a deep tree."""
        start, left = self.token.start, part()
        while sign := self.take("sign", *signs):
            before = left["args"] if left.get("calc") == sign.value else [left]
            left = self.node(start, calc=sign.value, args=[*before, part()])
        return left

    def signed(self) -> _Node:
        start = self.token.start
        if self.take("sign", "-"):
            return self.node(start, calc="neg", args=[self.deeper(self.signed)])
        base = self.single()
        if self.take("sign", "^"):
            return self.node(start, calc="^", args=[base, self.deeper(self.signed)])
        return base

    def single(self) -> _Node:
        start = self.token.start
        if name := self.take("field"):
            node = self.node(start, field=name.value.strip())
            node.name_span = node.span
            return node
        if text := self.take("text"):
            return self.node(start, value=text.value)
        if number := self.take("number"):
            return self.number(number)
        if word := self.take("word", "yes", "no"):
            return self.node(start, value=word.value.lower() == "yes")
        if word := self.take("word", *self.elsewhere):
            raise FormulaError(f"{word.value.lower()} cannot be used here.", (word.start, word.end))
        if self.token.kind == "word" and self.token.value.lower() in self.usage:
            return self.call()
        if self.take("sign", "("):
            node = self.deeper(self.either)
            self.close()
            return node
        raise self.misplaced()

    def number(self, token: _Token) -> _Node:
        value = float(token.value)
        if math.isinf(value):
            raise FormulaError(misfit(token.typed), (token.start, token.end))
        return self.node(token.start, value=int(value) if value.is_integer() and value < 2**53 else value)

    def close(self) -> None:
        if not self.take("sign", ")"):
            raise FormulaError(NOT_CLOSED, (self.token.start, self.token.end)) if self.token.kind == "end" else self.misplaced()

    def call(self) -> _Node:
        word = self.tokens[self.at]
        self.at += 1
        name = word.value.lower()
        if not self.take("sign", "("):
            raise FormulaError(self.usage[name], (word.start, word.end))
        args, percent = self.deeper(lambda: self.arguments(name))
        parts = self.call_parts(name, args, percent)
        if parts is None:
            raise FormulaError(self.usage[name], (word.start, self.tokens[self.at - 1].end))
        node = self.node(word.start, call=name, **parts)
        if len(node.get("question", "")) > MAX_QUESTION:
            raise FormulaError(LONG_QUESTION, args[0].span)
        if "field" in node:
            node.name_span = args[0].name_span
        return node

    def call_parts(self, name: str, args: list[_Node], percent: bool) -> dict[str, Any] | None:
        return _call_parts(name, args, percent)

    def arguments(self, name: str) -> tuple[list[_Node], bool]:
        """The parts between the parentheses, and whether the last one had a % behind it."""
        args: list[_Node] = []
        percent = False
        if not self.take("sign", ")"):
            while not args or self.take("sign", ","):
                args.append(self.either())
                if name == "about" and len(args) == 3:
                    percent = self.take("sign", "%") is not None
            self.close()
        return args, percent


LISTS = {"abs": (1, 1), "sum_found": (1, math.inf), "if": (2, 3), "min": (2, MAX_PARTS), "max": (2, MAX_PARTS)}  # functions that take parts only: fewest, most


def _call_parts(name: str, args: list[_Node], percent: bool) -> dict[str, Any] | None:
    """What a function call keeps of its arguments; None when their number or form is wrong."""
    first = args[0] if args else None
    if name == "about":
        right = len(args) == 3 and set(args[2]) == {"value"} and is_number(args[2]["value"])
        return {"args": args[:2], "pct" if percent else "abs": args[2]["value"]} if right else None
    if name in ("falls", "rises"):
        right = len(args) == 2 and set(first) == {"field"} and args[1].get("value") in range(2, 11)
        return {"field": first["field"], "years": args[1]["value"]} if right else None
    if name in LISTS:
        fewest, most = LISTS[name]
        return {"args": args} if fewest <= len(args) <= most else None
    if name == "at_least":
        n, conditions = first and first.get("value"), args[1:]
        return {"n": n, "args": conditions} if type(n) is int and 1 <= n <= len(conditions) and 2 <= len(conditions) <= MAX_PARTS else None
    if name == "contains":
        words = [a.get("value") for a in args[1:]]
        right = args and set(first) == {"field"} and 1 <= len(words) <= MAX_PARTS and all(isinstance(w, str) and w.strip() for w in words)
        return {"field": first["field"], "words": words} if right else None
    if len(args) != 1:
        return None
    if name == "answer":
        return {"question": " ".join(first["value"].split())} if isinstance(first.get("value"), str) and first["value"].strip() else None
    return {"field": first["field"]} if set(first) == {"field"} else None


def _too_deep(node: Tree) -> bool:
    level = [node]
    for _ in range(MAX_TREE_DEPTH):
        level = [child for n in level for child in children(n)]
    return bool(level)


def _resolve(node: _Node, named: dict[str, list[FormulaField]], ids: set[str]) -> None:
    """Puts the field's id in place of the typed name."""
    typed = node["field"]
    found = named.get(typed.casefold(), [])
    if len(found) > 1:
        raise FormulaError(f"Two fields are called “{typed}”. Choose one.", node.name_span, unknown=typed)
    if not found and typed not in ids:
        raise FormulaError(f"No field “{typed}” in this schema.", node.name_span, unknown=typed)
    node["field"] = found[0].id if found else typed


class _Kind(NamedTuple):
    kind: Literal["number", "yes_no", "text"]
    unit: Unit | None = None
    of_choices: FormulaField | None = None  # the field, when its values are a fixed list


class _KindCheck:
    """Kinds and units of every part, inner parts first. A yes/no field that stands alone is completed on the way."""

    tables: Mapping[str, FormulaTable] = {}  # by id, where the place has `lookup`

    def __init__(self, fields: list[FormulaField]) -> None:
        self.fields = fields
        self.by_id = {f.id: f for f in fields}

    def unit_of(self, f: FormulaField) -> Unit | None:
        return read_unit(f.unit, percent=f.percent)

    def misfit(self, node: _Node) -> FormulaError:
        typed = node.get("value")
        shown = typed if isinstance(typed, str) else self.by_id[node["field"]].name if set(node) == {"field"} else write(node, self.fields, self.tables)
        return FormulaError(misfit(shown), node.span)

    def statement(self, node: _Node) -> _Node:
        """The node where a yes or no is needed. A yes/no field alone becomes `[Field] = yes`."""
        kind = self.kind_of(node).kind
        if kind == "number":
            raise FormulaError(IS_NUMBER, node.span)
        if kind == "text" or set(node) == {"value"}:
            raise self.misfit(node)
        if set(node) != {"field"} and node.get("call") != "year_before":
            return node
        whole = _Node(left=node, op="=", right=_Node(value=True))
        whole.span = node.span
        return whole

    def kind_of(self, node: _Node) -> _Kind:
        for key in ("all", "any"):
            if key in node:
                node[key] = [self.statement(part) for part in node[key]]
                return _Kind("yes_no")
        if "not" in node:
            node["not"] = self.statement(node["not"])
            return _Kind("yes_no")
        if "op" in node:
            return self.comparison(node)
        if "calc" in node:
            return self.calculation(node)
        if "call" in node:
            return self.call(node)
        if "field" in node:
            return self.of_field(node)
        value = node["value"]
        return _Kind("yes_no" if isinstance(value, bool) else "text" if isinstance(value, str) else "number")

    def of_field(self, node: _Node) -> _Kind:
        f = self.by_id[node["field"]]
        if f.kind == "date":
            raise self.no_date(node)
        if f.kind == "made":
            raise FormulaError(f"{f.name} is made from other fields. A rule cannot use it.", node.name_span)
        return _Kind(f.kind, self.unit_of(f) if f.kind == "number" else None, f if f.choices else None)

    def is_date(self, node: _Node) -> bool:
        return set(node) == {"field"} and self.by_id[node["field"]].kind == "date"

    def no_date(self, node: _Node) -> FormulaError:
        name = self.by_id[node["field"]].name
        return FormulaError(f"{name} is a date. Compare it with a date, or write year([{name}]).", node.name_span)

    def dates(self, a: _Node, b: _Node) -> _Kind:
        """A date field beside another one or a typed date."""
        field, other = (a, b) if self.is_date(a) else (b, a)
        typed = other.get("value")
        if isinstance(typed, str) and full_date(typed) != typed:
            raise FormulaError(f"“{typed}” is not a date. Write it like 2030-12-31.", other.span)
        if not isinstance(typed, str) and not self.is_date(other):
            raise self.no_date(field)
        return _Kind("yes_no")

    def comparison(self, node: _Node) -> _Kind:
        if self.is_date(node["left"]) or self.is_date(node["right"]):
            return self.dates(node["left"], node["right"])
        left, right = self.kind_of(node["left"]), self.kind_of(node["right"])
        if left.kind != right.kind:
            raise FormulaError(OTHER_KIND, node.span)
        if left.kind == "number":
            self.same_unit(node, node["left"], left.unit, node["right"], right.unit)
        elif node["op"] not in ("=", "!="):
            raise FormulaError(ONLY_EQUAL, node.span)
        for of, other in ((left.of_choices, node["right"]), (right.of_choices, node["left"])):
            typed = other.get("value")
            if of and isinstance(typed, str) and typed.casefold() not in {c.casefold() for c in of.choices}:
                raise FormulaError(f"“{typed}” is not a choice of {of.name}.", other.span)
        return _Kind("yes_no")

    def same_unit(self, node: _Node, a: Tree, a_unit: Unit | None, b: Tree, b_unit: Unit | None) -> Unit | None:
        if not fit(a_unit, b_unit):
            says = [f"{say(part, self.fields, self.tables)} {unit.phrase()}" for part, unit in ((a, a_unit), (b, b_unit))]
            raise FormulaError(f"{says[0]}, {says[1]}. ARP cannot compare them.", node.span)
        return b_unit if a_unit is None else a_unit

    def calculation(self, node: _Node) -> _Kind:
        args, sign = node["args"], node["calc"]
        kinds = [self.kind_of(a) for a in args]
        if len({k.kind for k in kinds}) > 1:
            raise FormulaError(OTHER_KIND, node.span)
        if kinds[0].kind != "number":
            raise self.misfit(args[0])
        unit = kinds[0].unit
        if sign == "^":
            for part, kind in zip(args, kinds, strict=True):
                if kind.unit and kind.unit.parts:
                    raise FormulaError(at_power(part, kind.unit, self.fields, self.tables), part.span)
            return _Kind("number", unit and Unit())
        for i, kind in enumerate(kinds[1:], 1):
            before = args[0] if i == 1 else {"calc": sign, "args": args[:i]}
            unit = self.same_unit(node, before, unit, args[i], kind.unit) if sign in "+-" else times(unit, kind.unit, 1 if sign == "*" else -1)
        return _Kind("number", unit)

    def call(self, node: _Node) -> _Kind:
        name = node["call"]
        if "field" in node:
            return self.field_call(node)
        if "question" in node:
            return _Kind("yes_no")
        if name == "at_least":
            node["args"] = [self.statement(part) for part in node["args"]]
            return _Kind("yes_no")
        if name == "if":
            return self.choice(node)
        kinds = [self.kind_of(a) for a in node["args"]]
        if any(k.kind != "number" for k in kinds):
            raise FormulaError(USAGE[name], node.span)
        unit = self.common_unit(node, node["args"], kinds)
        return _Kind("yes_no") if name in YES_NO_CALLS else _Kind("number", unit)

    def common_unit(self, node: _Node, parts: list[_Node], kinds: list[_Kind]) -> Unit | None:
        unit = kinds[0].unit
        for part, kind in zip(parts[1:], kinds[1:], strict=True):
            unit = self.same_unit(node, parts[0], unit, part, kind.unit)
        return unit

    def field_call(self, node: _Node) -> _Kind:
        """A function of one field."""
        name = node["call"]
        if self.by_id[node["field"]].kind == "date" and name in ("year", "found"):
            return _Kind("number" if name == "year" else "yes_no")
        held = self.of_field(node)
        if held.kind != _FIELD_KINDS.get(name, held.kind):
            raise FormulaError(USAGE[name], node.span)
        return _Kind("yes_no") if name in YES_NO_CALLS else held

    def choice(self, node: _Node) -> _Kind:
        """`if`: a condition and one or two results of one kind."""
        condition, *results = node["args"]
        node["args"][0] = self.statement(condition)
        kinds = [self.kind_of(part) for part in results]
        if len({k.kind for k in kinds}) > 1:
            raise FormulaError(OTHER_KIND, node.span)
        return _Kind(kinds[0].kind, self.common_unit(node, results, kinds))


def parse(text: str, fields: list[FormulaField], *, limit: int | None = MAX_CHARACTERS, beside: Tree | None = None) -> Tree:
    """The tree of a typed formula; raises `FormulaError` with the one mistake to show: structure, then names, then kinds and units.
    `beside` is the other tree of the same rule: its questions count too."""
    if not text.strip():
        raise FormulaError(EMPTY)
    if limit is not None and len(text) > limit:
        raise FormulaError(TOO_LONG, (0, len(text)))
    tree = _Parser(text).whole()
    if _too_deep(tree):
        raise FormulaError(TOO_LONG, (0, len(text)))
    questions = {node["question"] for node in walk(beside or {}) if "question" in node}
    for node in walk(tree):
        if "question" in node:
            questions.add(node["question"])
            if len(questions) > MAX_QUESTIONS:
                raise FormulaError(MANY_QUESTIONS, node.span)
    named, ids = by_name(fields), {f.id for f in fields}
    for node in walk(tree):
        if "field" in node:
            _resolve(node, named, ids)
    return _KindCheck(fields).statement(tree)
