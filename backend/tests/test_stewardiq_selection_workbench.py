"""stewardiq-selection-workbench-design: house expectations on an Alembic head database.

The lifecycle routes are gone (nothing called them); the tables and `arp stewardship seed-expectations` stay.
Skipped without ARP_TEST_POSTGRES_DSN. One database per module (slice 1's tables exist only after `alembic upgrade
head`); each test empties the expectations it reads.
"""

from __future__ import annotations

import os
import uuid

import pytest
from alembic import command
from sqlalchemy import create_engine, make_url, pool, text
from typer.testing import CliRunner

DSN = os.environ.get("ARP_TEST_POSTGRES_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="ARP_TEST_POSTGRES_DSN not set -- opt-in Postgres integration test")


@pytest.fixture(scope="module")
def head_dsn():
    from arp.db.migrations import alembic_config

    name = f"arp_s6_{uuid.uuid4().hex[:10]}"
    admin = create_engine(DSN, poolclass=pool.NullPool, isolation_level="AUTOCOMMIT")
    dsn = make_url(DSN).set(database=name).render_as_string(hide_password=False)
    with admin.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {name}"))
    try:
        command.upgrade(alembic_config(dsn), "head")
        yield dsn
    finally:
        from arp.db.engine import get_engine

        get_engine(dsn).dispose()
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        admin.dispose()


def _exec(dsn: str, sql: str, **params):
    engine = create_engine(dsn, poolclass=pool.NullPool)
    try:
        with engine.begin() as conn:
            res = conn.execute(text(sql), params)
            return res.all() if res.returns_rows else None
    finally:
        engine.dispose()


@pytest.fixture
def db(head_dsn, monkeypatch):
    from arp.config import get_settings

    _exec(head_dsn, "TRUNCATE stw_programme_expectations CASCADE")
    monkeypatch.setenv("ARP_POSTGRES_DSN", head_dsn)
    get_settings.cache_clear()
    yield head_dsn
    get_settings.cache_clear()


def _seed(monkeypatch, dsn: str):
    from arp.cli import app

    monkeypatch.setenv("ARP_POSTGRES_DSN", dsn)
    return CliRunner().invoke(app, ["stewardship", "seed-expectations"])


def test_ac26_seed_is_idempotent(db, monkeypatch):
    first, second = _seed(monkeypatch, db), _seed(monkeypatch, db)
    assert first.exit_code == 0 and second.exit_code == 0
    assert first.output.strip() == "Seeded 12 expectations (0 already present)"
    assert second.output.strip() == "Seeded 0 expectations (12 already present)"
    assert _exec(db, "SELECT count(*) FROM stw_programme_expectations") == [(12,)]


def test_ac46_worklist_programmes_route_untouched():
    import json
    from pathlib import Path

    from arp.api.main import app

    committed = json.loads((Path(__file__).resolve().parents[2] / "frontend/src/api/openapi.json").read_text())
    assert app.openapi()["paths"]["/api/stewardship/programmes"] == committed["paths"]["/api/stewardship/programmes"]
