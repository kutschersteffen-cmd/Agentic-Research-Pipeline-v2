"""The 29 Nov rule: the former statement owner's name appears nowhere in code, schema, UI, tests or file names.

Matches the name inside identifiers too (`<name>_vote`, `ingest_<name>_vds`, `<name>Vote`), but not as the tail of
a longer word. Not matched: the ticker DWSN (data) and the E.ON report line and "Deutsche Global Liquidity" row (data).
Allowed files: the historic column in migration 0028, its rename in 0035 and the test of that rename."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FOLDERS = ("backend/arp", "backend/scripts", "backend/migrations", "backend/tests", "frontend/src", "frontend/tests")
SUFFIXES = {".py", ".ts", ".tsx", ".json", ".md", ".sql", ".sh", ".yaml", ".yml"}
NAME = re.compile("(?<![a-z])" + "d" + "ws" + "(?!n)", re.IGNORECASE)
ALLOWED = {
    "backend/migrations/versions/0028_vds_voting_analytics.py",
    "backend/migrations/versions/0035_vds_neutral_vote_column.py",
    "backend/tests/test_alembic_pg.py",
    "backend/tests/test_no_former_name.py",
}


def test_no_former_name_in_code_schema_ui_tests_or_file_names() -> None:
    hits = []
    for folder in FOLDERS:
        for path in (ROOT / folder).rglob("*"):
            rel = str(path.relative_to(ROOT))
            if not path.is_file() or "node_modules" in path.parts or rel in ALLOWED:
                continue
            if NAME.search(rel):
                hits.append(rel)
            if path.suffix not in SUFFIXES:
                continue
            for n, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if NAME.search(line):
                    hits.append(f"{rel}:{n}")
    assert not hits, hits[:20]
