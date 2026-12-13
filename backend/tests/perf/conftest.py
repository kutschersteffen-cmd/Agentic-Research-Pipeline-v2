"""A fresh, migrated database for each budget check, so its counts never depend on what other tests left in the shared one."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


@pytest.fixture
def fresh_db(_pg_schema):
    """The DSN of a new empty database on the test server (migrations run by the check itself); dropped afterwards."""
    name = f"perf_gate_{uuid.uuid4().hex[:12]}"
    server = create_engine(_pg_schema, isolation_level="AUTOCOMMIT")
    with server.connect() as conn:
        conn.execute(text(f"create database {name}"))
    try:
        yield make_url(_pg_schema).set(database=name).render_as_string(hide_password=False)
    finally:
        with server.connect() as conn:
            conn.execute(text(f"drop database if exists {name} with (force)"))
        server.dispose()
