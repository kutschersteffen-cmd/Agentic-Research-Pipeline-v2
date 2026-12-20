"""H12 B1-04: a route that never awaits runs on the event loop and stalls every request of the process while it works
(it queries the database, enqueues a job). Declare it `def`: FastAPI then runs it in the thread pool."""

from __future__ import annotations

import ast
from pathlib import Path

ROUTERS = Path(__file__).resolve().parents[1] / "arp" / "api" / "routers"


def _awaits(fn: ast.AsyncFunctionDef) -> bool:
    return any(isinstance(n, ast.Await | ast.AsyncFor | ast.AsyncWith) for n in ast.walk(fn) if n is not fn)


def _is_route(fn: ast.AsyncFunctionDef) -> bool:
    return any(isinstance(d, ast.Call) and ast.unparse(d.func).startswith("router.") for d in fn.decorator_list)


def test_no_async_route_is_without_an_await():
    idle = [
        f"{path.name}:{fn.lineno} {fn.name}"
        for path in sorted(ROUTERS.glob("*.py"))
        for fn in ast.walk(ast.parse(path.read_text()))
        if isinstance(fn, ast.AsyncFunctionDef) and _is_route(fn) and not _awaits(fn)
    ]
    assert idle == []
