"""House expectations of the stewardship programmes: `arp stewardship seed-expectations` loads the defaults."""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

DEFAULT_EXPECTATIONS = Path(__file__).parent / "data" / "default_expectations.json"


def seed_expectations(s: Session, path: Path = DEFAULT_EXPECTATIONS) -> tuple[int, int]:
    """Insert the default expectations; returns (inserted, already present)."""
    rows = json.loads(path.read_text(encoding="utf-8"))
    inserted = 0
    for r in rows:
        res = s.execute(
            text(
                "INSERT INTO stw_programme_expectations "
                "(expectation_id, programme_id, title, expectation_rule, ambition_level, display_order) "
                "VALUES (:expectation_id, :programme_id, :title, :expectation_rule, :ambition_level, :display_order) "
                "ON CONFLICT (expectation_id) DO NOTHING"
            ),
            r,
        )
        inserted += res.rowcount
    return inserted, len(rows) - inserted
