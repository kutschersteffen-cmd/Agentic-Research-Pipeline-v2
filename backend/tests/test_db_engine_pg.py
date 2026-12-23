"""The pooled engine of `arp.db.engine`."""

from __future__ import annotations

from sqlalchemy import text

from arp.db.engine import get_engine


def test_queries_run_without_jit_also_after_a_rollback(pg):
    with get_engine(pg).connect() as conn:
        assert conn.scalar(text("SHOW jit")) == "off"
        conn.rollback()
        assert conn.scalar(text("SHOW jit")) == "off"
