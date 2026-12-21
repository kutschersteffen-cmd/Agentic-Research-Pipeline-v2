"""The tables `0001_baseline.sql` defines. Revisions 0002 to 0015 create some of them again with `IF NOT EXISTS`, so on a
database built from the chain their downgrade must not drop them: they belong to the baseline, and a downgrade that
reaches 0001 has to leave the baseline's tables and their rows alone."""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

from alembic import op

BASELINE_SQL = Path(__file__).resolve().parents[2] / "migrations" / "versions" / "0001_baseline.sql"


@cache
def baseline_tables() -> frozenset[str]:
    return frozenset(re.findall(r"^CREATE TABLE (?:public\.)?(\w+)", BASELINE_SQL.read_text(encoding="utf-8"), flags=re.MULTILINE))


def drop_added_table(name: str) -> None:
    """The downgrade of a table a revision added: skipped for a table the baseline already defines."""
    if name not in baseline_tables():
        op.drop_table(name, if_exists=True)
