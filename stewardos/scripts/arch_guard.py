"""Architecture & import-cycle guard mirroring Agentic-Research-Pipeline-v2 rules.

Run: python scripts/arch_guard.py --strict
"""

from __future__ import annotations

import ast
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "backend" / "stewardos"
DOMAINS = {"ontology", "semantic", "proxy_beacon", "engagement", "governance"}

ALLOWED_LAYER_IMPORTS: dict[str, set[str]] = {
    "core": {"core"},
    "platform": {"platform", "core"},
    "domains": {"domains", "platform", "core"},
    "runtime": {"runtime", "domains", "platform", "core"},
    "api": {"api", "runtime", "domains", "platform", "core"},
    "worker": {"worker", "runtime", "domains", "platform", "core"},
    "cli": {"cli", "api", "runtime", "domains", "platform", "core"},
    "agents": {"agents", "core"},
}


def module_name_for(path: Path) -> str:
    rel = path.relative_to(ROOT.parent).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def layer_of(mod: str) -> str:
    parts = mod.split(".")
    if len(parts) < 2:
        return "root"
    return parts[1]


def domain_of(mod: str) -> str | None:
    parts = mod.split(".")
    if len(parts) >= 3 and parts[1] == "domains":
        return parts[2]
    return None


def collect_imports(py_file: Path) -> list[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    imports: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("stewardos"):
                    imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module.startswith("stewardos"):
                imports.append(node.module)
    return imports


def detect_cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    visited: set[str] = set()
    stack: list[str] = []
    on_stack: set[str] = set()
    cycles: list[list[str]] = []

    def dfs(node: str) -> None:
        visited.add(node)
        stack.append(node)
        on_stack.add(node)
        for nxt in sorted(graph.get(node, set())):
            if nxt not in visited:
                dfs(nxt)
            elif nxt in on_stack:
                idx = stack.index(nxt)
                cycles.append(stack[idx:] + [nxt])
        stack.pop()
        on_stack.remove(node)

    for n in sorted(graph):
        if n not in visited:
            dfs(n)
    return cycles


def main() -> int:
    if not ROOT.exists():
        print(f"ERROR: {ROOT} does not exist")
        return 1

    violations: list[str] = []
    graph: dict[str, set[str]] = defaultdict(set)

    for py_file in sorted(ROOT.rglob("*.py")):
        src_mod = module_name_for(py_file)
        src_layer = layer_of(src_mod)
        src_domain = domain_of(src_mod)
        graph.setdefault(src_mod, set())

        for dst_mod in collect_imports(py_file):
            if dst_mod == src_mod:
                continue
            graph[src_mod].add(dst_mod)
            dst_layer = layer_of(dst_mod)
            dst_domain = domain_of(dst_mod)

            if src_layer in ALLOWED_LAYER_IMPORTS and dst_layer in ALLOWED_LAYER_IMPORTS:
                if dst_layer not in ALLOWED_LAYER_IMPORTS[src_layer]:
                    violations.append(
                        f"LAYER VIOLATION: {src_mod} ({src_layer}) -> {dst_mod} ({dst_layer})"
                    )

            # Any external caller (other domain, api, runtime, worker) must enter via domains.<B>.public
            if dst_domain and src_domain != dst_domain:
                parts = dst_mod.split(".")
                if len(parts) < 4 or parts[3] != "public":
                    violations.append(
                        f"DOMAIN BOUNDARY VIOLATION: {src_mod} must import "
                        f"stewardos.domains.{dst_domain}.public, not {dst_mod}"
                    )

            # Worker must never import API
            if src_layer == "worker" and dst_layer == "api":
                violations.append(f"WORKER->API VIOLATION: {src_mod} -> {dst_mod}")

            # Agents must only talk to FastAPI via HTTP or core/platform schemas
            if src_layer == "agents" and dst_layer in {"domains", "runtime", "api", "worker"}:
                violations.append(
                    f"AGENT BOUNDARY VIOLATION: {src_mod} must call API over HTTP, not {dst_mod}"
                )

    for cycle in detect_cycles(graph):
        violations.append("IMPORT CYCLE: " + " -> ".join(cycle))

    if violations:
        print(f"arch_guard FAILED ({len(violations)} violation(s)):")
        for v in violations:
            print("  -", v)
        return 1

    print(f"arch_guard PASSED ({len(graph)} modules checked, 0 violations, 0 cycles).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
