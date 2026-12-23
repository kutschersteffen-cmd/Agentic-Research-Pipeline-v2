"""H12 B1-04: a route that never awaits runs on the event loop and stalls every request of the process while it works
(it queries the database, enqueues a job). Declare it `def`: FastAPI then runs it in the thread pool."""

from __future__ import annotations

import ast
from pathlib import Path

API = Path(__file__).resolve().parents[1] / "arp" / "api"
VERBS = {"get", "post", "put", "patch", "delete", "head", "options", "api_route"}  # not websocket: it must be async


def _own_nodes(fn: ast.AsyncFunctionDef):
    """The nodes of fn's own body, not those of functions nested in it."""
    todo = list(fn.body)
    while todo:
        node = todo.pop()
        yield node
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            todo.extend(ast.iter_child_nodes(node))


def _awaits(fn: ast.AsyncFunctionDef) -> bool:
    return any(isinstance(n, ast.Await | ast.AsyncFor | ast.AsyncWith) for n in _own_nodes(fn))


def _is_route(fn: ast.AsyncFunctionDef) -> bool:
    return any(isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in VERBS for d in fn.decorator_list)


def test_no_async_route_is_without_an_await():
    idle = [
        f"{path.relative_to(API)}:{fn.lineno} {fn.name}"
        for path in sorted(API.rglob("*.py"))
        for fn in ast.walk(ast.parse(path.read_text()))
        if isinstance(fn, ast.AsyncFunctionDef) and _is_route(fn) and not _awaits(fn)
    ]
    assert idle == []
