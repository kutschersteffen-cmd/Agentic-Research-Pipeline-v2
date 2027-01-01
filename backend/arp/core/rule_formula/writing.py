"""From the tree back to the text, and to the sentence a person reads."""

from __future__ import annotations

import json
from collections.abc import Mapping

from arp.core.rule_formula.tree import NO_TABLES, YES_NO_CALLS, FormulaField, FormulaTable, Tree, by_name
from arp.core.rule_formula.units import Unit, number_text

LEVEL = {"+": 1, "-": 1, "*": 2, "/": 2, "neg": 3, "^": 4}
_ALONE = 5


def _is_chain(node: Tree) -> bool:
    """`20 <= [X] <= 300`: two comparisons that share the middle part."""
    parts = node.get("all", ())
    return len(parts) == 2 and all("op" in p for p in parts) and _same_part(parts[0]["right"], parts[1]["left"])


def _same_part(a: Tree, b: Tree) -> bool:
    """Compared as JSON, because `no` equals 0 and `yes` equals 1 in Python."""
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


class _Writer:
    """The order of a calculation, which the text and the sentence share. A part stands in parentheses where the order needs them."""

    signs: dict[str, str]

    def __init__(self, fields: list[FormulaField], tables: Mapping[str, FormulaTable] = NO_TABLES) -> None:
        self.fields, self.tables = fields, tables
        self.names = {f.id: f.name for f in fields}

    def write(self, node: Tree) -> str:
        raise NotImplementedError

    def level(self, node: Tree) -> int:
        """How tightly a part holds together; 0: always in parentheses inside a calculation."""
        if "calc" in node:
            return LEVEL[node["calc"]]
        return 0 if node.keys() & {"all", "any", "not", "op"} else _ALONE

    def inside(self, node: Tree, least: int) -> str:
        return self.write(node) if self.level(node) >= least else f"({self.write(node)})"

    def calculation(self, node: Tree) -> str:
        sign, args = node["calc"], node["args"]
        if sign == "neg":
            return f"{self.signs['-']}{self.inside(args[0], LEVEL['neg'])}"
        if sign == "^":
            return f"{self.inside(args[0], _ALONE)} ^ {self.inside(args[1], LEVEL['neg'])}"
        level = LEVEL[sign]
        return f" {self.signs[sign]} ".join([self.inside(args[0], level), *(self.inside(a, level + 1) for a in args[1:])])


class _Text(_Writer):
    signs = {"+": "+", "-": "-", "*": "*", "/": "/"}

    def __init__(self, fields: list[FormulaField], tables: Mapping[str, FormulaTable] = NO_TABLES) -> None:
        super().__init__(fields, tables)
        self.named = by_name(fields)

    def name(self, field_id: str) -> str:
        name = self.names.get(field_id, field_id).strip()
        alone = len(self.named.get(name.casefold(), ())) == 1
        return f"[{name}]" if alone and not set("[]") & set(name) else f"[{field_id}]"

    def statement(self, node: Tree, *inside: str) -> str:
        """A part of `and`, `or` or `not`, in parentheses when it is one of `inside`."""
        return f"({self.write(node)})" if node.keys() & set(inside) and not _is_chain(node) else self.write(node)

    def side(self, node: Tree) -> str:
        """One side of a comparison."""
        return self.inside(node, 1)

    def write(self, node: Tree) -> str:
        if _is_chain(node):
            first, second = node["all"]
            return f"{self.write(first)} {second['op']} {self.side(second['right'])}"
        if "all" in node:
            return " and ".join(self.statement(p, "all", "any") for p in node["all"])
        if "any" in node:
            return " or ".join(self.statement(p, "any") for p in node["any"])
        if "not" in node:
            return f"not {self.statement(node['not'], 'all', 'any')}"
        if "op" in node:
            return f"{self.side(node['left'])} {node['op']} {self.side(node['right'])}"
        if "calc" in node:
            return self.calculation(node)
        if "call" in node:
            return self.call(node)
        for named in ("step", "group"):  # of a calculation
            if named in node:
                return f"[{node[named]}]"
        return self.name(node["field"]) if "field" in node else self.constant(node["value"])

    def constant(self, value: bool | float | str) -> str:
        if isinstance(value, str):
            return f'"{value}"'
        return ("yes" if value else "no") if isinstance(value, bool) else number_text(value)

    def call(self, node: Tree) -> str:
        parts = [self.name(node["field"])] if "field" in node else [str(node["n"])] if "n" in node else []
        parts += [f'"{self.tables[node["table"]].name}"'] if "table" in node else []
        parts += [self.write(a) for a in node.get("args", [])]
        parts += [number_text(node[k]) + unit for k, unit in (("years", ""), ("abs", ""), ("pct", " %")) if k in node]
        parts += [f'"{node["question"]}"'] if "question" in node else []
        parts += [f'"{word}"' for word in node.get("words", [])]
        return f"{node['call']}({', '.join(parts)})"


_RELATIONS = {
    "<=": "is not larger than", "<": "is smaller than", ">=": "is not smaller than", ">": "is larger than", "=": "is", "!=": "is not",
}


class _Sentence(_Writer):
    signs = {"+": "+", "-": "−", "*": "×", "/": "÷"}

    def level(self, node: Tree) -> int:
        return 0 if node.get("call") in {*YES_NO_CALLS, "abs", "if"} else super().level(node)

    def compared(self, node: Tree) -> str:
        return self.write(node) if node.get("call") == "abs" else self.inside(node, 1)

    def name(self, field_id: str) -> str:
        return self.names.get(field_id, field_id)

    def statement(self, node: Tree) -> str:
        apart = (node.keys() & {"all", "any"} and not self.between(node)) or node.get("call") == "if"
        return f"({self.write(node)})" if apart else self.write(node)

    def between(self, node: Tree) -> bool:
        return _is_chain(node) and all(p["op"] == "<=" for p in node["all"])

    def write(self, node: Tree) -> str:
        if self.between(node):
            low, high = node["all"]
            return f"{self.compared(low['right'])} is between {self.compared(low['left'])} and {self.compared(high['right'])}"
        if "all" in node:
            return " and ".join(map(self.statement, node["all"]))
        if "any" in node:
            return ", or ".join(map(self.statement, node["any"]))
        if "not" in node:
            return f"it is not so that {self.statement(node['not'])}"
        if "op" in node:
            return f"{self.compared(node['left'])} {_RELATIONS[node['op']]} {self.compared(node['right'])}"
        if "calc" in node:
            return self.calculation(node)
        if "call" in node:
            return self.call(node)
        if "step" in node:
            return node["step"]
        return self.name(node["field"]) if "field" in node else shown(node["value"])

    def call(self, node: Tree) -> str:
        call, args = node["call"], node.get("args", [])
        if call == "about":
            within = f"{shown(node['pct'])} %" if "pct" in node else shown(node["abs"])
            return f"{self.compared(args[0])} equals {self.compared(args[1])}, give or take {within}"
        if call == "if":
            return self.choice(*args)
        if call == "at_least":
            return f"at least {node['n']} of these hold: {', '.join(f'({self.write(a)})' for a in args)}"
        if call in ("min", "max"):
            return f"the {'smallest' if call == 'min' else 'largest'} of ({', '.join(map(self.compared, args))})"
        if call == "sum_found":
            return f"the sum of the reported parts ({', '.join(map(self.compared, args))})"
        if call == "abs":
            gap = args[0].get("calc") == "-" and len(args[0]["args"]) == 2
            return f"the gap between {' and '.join(map(self.compared, args[0]['args']))}" if gap else f"the size of {self.inside(args[0], _ALONE)}"
        if call == "lookup":
            return " for ".join([self.tables[node["table"]].name, *(self.inside(a, _ALONE) for a in args)])
        if call == "answer":
            return f"the report says yes to “{node['question']}”"
        return self.field_call(node)

    def choice(self, condition: Tree, result: Tree, otherwise: Tree | None = None) -> str:
        last = "nothing" if otherwise is None else self.write(otherwise) if otherwise.get("call") == "if" else self.statement(otherwise)
        return f"{self.statement(result)} if {self.statement(condition)}, otherwise {last}"

    def field_call(self, node: Tree) -> str:
        """A function of one field."""
        call = node["call"]
        name = self.name(node["field"])
        if call == "value_in":
            return f"{name} in {self.inside(node['args'][0], _ALONE)}"
        if call == "contains":
            words = [f"“{word}”" for word in node["words"]]
            return f"{name} contains {'one of ' if len(words) > 1 else ''}{', '.join(words)}"
        if call in ("falls", "rises"):
            return f"{name} {call} over {node['years']} years"
        return {"year_before": f"{name} a year earlier", "total": f"the total of all {name} rows", "found": f"{name} is reported",
                "year": f"the year of {name}"}[call]


def shown(value: bool | float | str) -> str:
    """A value as sentences and details show it."""
    if isinstance(value, str):
        return value
    return ("yes" if value else "no") if isinstance(value, bool) else number_text(value, digits=15)


def write(tree: Tree, fields: list[FormulaField], tables: Mapping[str, FormulaTable] = NO_TABLES) -> str:
    """The formula as text, on one line."""
    return _Text(fields, tables).write(tree)


def say(tree: Tree, fields: list[FormulaField], tables: Mapping[str, FormulaTable] = NO_TABLES) -> str:
    """The tree in words, without a capital at the start."""
    return _Sentence(fields, tables).write(tree)


def rule_sentence(test: Tree, only_if: Tree | None, sectors: list[str], fields: list[FormulaField]) -> str:
    text = (f"if {say(only_if, fields)}: " if only_if else "") + say(test, fields)
    return text[0].upper() + text[1:] + (f" (only sectors {', '.join(sectors)})" if sectors else "")


def at_power(part: Tree, unit: Unit, fields: list[FormulaField], tables: Mapping[str, FormulaTable] = NO_TABLES) -> str:
    return f"{say(part, fields, tables)} is in {unit.short()}. Only numbers without a unit can stand at ^."
