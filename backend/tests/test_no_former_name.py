"""The 29 Nov rule: the former statement owner's name appears nowhere in code, schema, UI or tests.

Allowed and not matched here: the `dws_vote` column name in migrations 0028/0029 (one word with the underscore),
the ticker DWSN, the E.ON report line and the "Deutsche Global Liquidity" row (all data, not code)."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FOLDERS = ("backend/arp", "backend/scripts", "backend/migrations", "backend/tests", "frontend/src", "frontend/tests")
SUFFIXES = {".py", ".ts", ".tsx", ".json", ".md", ".sql", ".sh", ".yaml", ".yml"}
NAME = re.compile(r"\b" + "d" + "ws" + r"\b", re.IGNORECASE)


def test_no_former_name_in_code_schema_ui_or_tests() -> None:
    hits = []
    for folder in FOLDERS:
        for path in (ROOT / folder).rglob("*"):
            if path.suffix not in SUFFIXES or not path.is_file() or "node_modules" in path.parts or path == Path(__file__):
                continue
            for n, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if NAME.search(line):
                    hits.append(f"{path.relative_to(ROOT)}:{n}")
    assert not hits, hits[:20]
