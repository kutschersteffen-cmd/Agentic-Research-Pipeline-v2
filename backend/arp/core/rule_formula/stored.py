"""Trees that come from a request or the database instead of a typed text."""

from __future__ import annotations

import sys
from typing import Any

from arp.core.rule_formula.reading import parse
from arp.core.rule_formula.tree import (
    COMPARE,
    MAX_NODES,
    MAX_TREE_DEPTH,
    TOO_LONG,
    FormulaError,
    FormulaField,
    Tree,
    children,
    is_number,
    misfit,
)
from arp.core.rule_formula.writing import LEVEL, write

_CALL_KEYS = {
    "about": ({"args", "pct"}, {"args", "abs"}), "abs": ({"args"},), "sum_found": ({"args"},), "falls": ({"field", "years"},),
    "rises": ({"field", "years"},), "year_before": ({"field"},), "total": ({"field"},), "found": ({"field"},), "answer": ({"question"},),
}
_NODE_KEYS = ({"field"}, {"value"}, {"calc", "args"}, {"left", "op", "right"}, {"all"}, {"any"}, {"not"})
_KNOWN_KEYS = {"call"}.union(*_NODE_KEYS, *(keys for forms in _CALL_KEYS.values() for keys in forms))


def _right_count(node: Tree) -> bool:
    """Whether a list of parts has a length the text could give it."""
    parts = next((node[k] for k in ("args", "all", "any") if k in node), None)
    if parts is None:
        return True
    name = node.get("calc") or node.get("call")
    exact = {"neg": 1, "abs": 1, "^": 2, "about": 2}.get(name)
    return isinstance(parts, list) and (len(parts) == exact if exact else len(parts) >= (1 if name == "sum_found" else 2))


def _right_values(node: Tree) -> bool:
    value, question, years = node.get("value", 0), node.get("question", ""), node.get("years", 2)
    if not isinstance(value, (bool, int, float, str)) or not isinstance(question, str) or any('"' in t for t in (value, question) if isinstance(t, str)):
        return False
    numbers = [node.get("pct", 0), node.get("abs", 0), *([] if isinstance(value, (bool, str)) else [value])]
    return (all(is_number(n) and 0 <= n <= sys.float_info.max for n in numbers) and type(years) is int and 2 <= years <= 10 and isinstance(node.get("field", ""), str)
            and node.get("op", "=") in COMPARE and node.get("calc", "+") in tuple(LEVEL))  # a tuple, because what was sent may be a list


def check_stored(node: Any, deep: int = 1) -> int:
    """How many nodes the tree has; raises `FormulaError` for one with keys, forms or values that no text gives."""
    if deep > MAX_TREE_DEPTH:
        raise FormulaError(TOO_LONG)
    if not isinstance(node, dict):
        raise FormulaError(misfit(str(node)))
    for key in node:
        if key not in _KNOWN_KEYS:
            raise FormulaError(misfit(key))
    forms = [{"call", *keys} for keys in _CALL_KEYS.get(str(node["call"]), ())] if "call" in node else _NODE_KEYS
    if set(node) not in forms or not _right_values(node) or not _right_count(node):
        raise FormulaError(misfit(", ".join(node) or "{}"))
    size = 1 + sum(check_stored(child, deep + 1) for child in children(node))
    if size > MAX_NODES:
        raise FormulaError(TOO_LONG)
    return size


def check_tree(tree: Tree, fields: list[FormulaField], beside: Tree | None = None) -> None:
    """Raises the `FormulaError` the same formula gets as text."""
    parse(write(tree, fields), fields, limit=None, beside=beside)
