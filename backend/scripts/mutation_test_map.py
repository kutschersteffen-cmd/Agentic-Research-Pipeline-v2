#!/usr/bin/env python3
"""Which test files run each `arp/` module: the map `mutation_check.py --test-map` picks tests from.

Usage (from backend/): python scripts/mutation_test_map.py OUT.json COVERAGE_DB...
Each COVERAGE_DB comes from `pytest --cov=arp --cov-context=test`: coverage then records, per line, the test that ran it.
The map says `arp/x.py` -> [`tests/test_a.py`, ...], the test files with a test that executed a line of it. This replaces
"the test files that import it" (audit B6-04): a module reached through a router, a facade or the app is covered by the
tests that go there, and one that many tests only import (`api/main.py`) no longer gets all of them. Lines run at import
time belong to no test and count for none.
"""

import json
import sys
from pathlib import Path

from coverage import CoverageData


def module_of(path: str) -> str | None:
    """`/runner/work/r/r/backend/arp/x.py` -> `arp/x.py`; None for anything outside arp/."""
    parts = Path(path).parts
    return "/".join(parts[parts.index("arp"):]) if "arp" in parts and path.endswith(".py") else None


def tests_of(contexts) -> set[str]:
    """Test files named by coverage contexts such as `tests/test_a.py::test_b|run`; the empty context is import time."""
    return {c.split("::")[0] for c in contexts if "::" in c}


def build(databases: list[str]) -> dict[str, list[str]]:
    tests: dict[str, set[str]] = {}
    for db in databases:
        data = CoverageData(basename=db)
        data.read()
        for path in data.measured_files():
            if (module := module_of(path)) is None:
                continue
            for contexts in data.contexts_by_lineno(path).values():
                tests.setdefault(module, set()).update(tests_of(contexts))
    return {module: sorted(found) for module, found in sorted(tests.items()) if found}


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 2
    mapping = build(argv[2:])
    Path(argv[1]).write_text(json.dumps(mapping, indent=0))
    print(f"test map: {len(mapping)} modules, {sum(map(len, mapping.values()))} module-test pairs")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
