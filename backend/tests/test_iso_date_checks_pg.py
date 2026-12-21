"""Slice 5 of run-inputs-in-postgres: ten CHECK constraints keep the text date columns ISO (revision 0036, audit B4-11)."""

from __future__ import annotations

import io

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, pool, text
from sqlalchemy.exc import DBAPIError

from arp.db.migrations import alembic_config, current_revision
from tests.postgres_helpers import fresh_database

BEFORE, AFTER = "0035_vds_neutral_vote_column", "0036_iso_date_checks"
DATE, TIMESTAMP = "2026-12-15", "2026-12-15T10:00:00+00:00"
COLUMNS = [  # (table, column, a valid value, nullable)
    ("holdings", "as_of_date", DATE, False),
    ("holdings_revisions", "as_of_date", DATE, False),
    ("published_facts", "period_end", DATE, False),
    ("fact_events", "period_end", DATE, False),
    ("portfolio_observations", "observed_at", TIMESTAMP, False),
    ("published_facts", "observed_at", TIMESTAMP, False),
    ("published_facts", "reconfirmed_at", TIMESTAMP, True),
    ("releases", "published_at", TIMESTAMP, False),
    ("releases", "withdrawn_at", TIMESTAMP, True),
    ("security_resolutions", "resolved_at", TIMESTAMP, False),
]
NAMES = [f"ck_{table}_{column}_iso" for table, column, _v, _n in COLUMNS]
FILLERS = {"integer": "1", "bigint": "1", "smallint": "1", "numeric": "1", "double precision": "1", "real": "1", "boolean": "false",
           "jsonb": "'{}'", "json": "'{}'", "timestamp with time zone": "now()", "timestamp without time zone": "now()", "date": "now()"}


def _insert(conn, table: str, values: dict[str, str | None]) -> None:
    """One row of `table`: `values` for the columns under test, a filler of the right type for every other required column."""
    required = conn.execute(text(
        "SELECT column_name, data_type FROM information_schema.columns WHERE table_name = :t AND is_nullable = 'NO' AND column_default IS NULL"
    ), {"t": table}).all()
    row = {name: FILLERS.get(kind, "'x'") for name, kind in required}
    columns = list(dict.fromkeys([*row, *values]))
    params = {f"p{i}": values[c] for i, c in enumerate(columns) if c in values}
    markers = [f":p{i}" if c in values else row[c] for i, c in enumerate(columns)]
    conn.execute(text(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join(markers)})"), params)


def _constraints(dsn: str) -> tuple[int, int]:
    """(all, validated) among the ten named constraints."""
    engine = create_engine(dsn, poolclass=pool.NullPool)
    try:
        with engine.connect() as conn:
            row = conn.execute(text(
                "SELECT count(*), count(*) FILTER (WHERE convalidated) FROM pg_constraint WHERE conname = ANY(:names)"
            ), {"names": NAMES}).one()
        return row[0], row[1]
    finally:
        engine.dispose()


def _valid(table: str, **override: str | None) -> dict[str, str | None]:
    """Valid values for every column under test in `table`, `override` replacing some."""
    return {**{c: v for t, c, v, _n in COLUMNS if t == table}, **override}


def _seed_valid_rows(dsn: str) -> None:
    engine = create_engine(dsn, poolclass=pool.NullPool)
    with engine.begin() as conn:
        conn.execute(text("SET session_replication_role = replica"))  # the rows need no parents
        for table in dict.fromkeys(t for t, *_ in COLUMNS):
            _insert(conn, table, _valid(table))
    engine.dispose()


@pytest.mark.parametrize(("table", "column", "valid", "nullable"), COLUMNS)
def test_a_value_that_is_not_an_iso_date_is_refused_and_a_valid_one_is_stored(pg, table, column, valid, nullable):  # AC-69, AC-70
    engine = create_engine(pg, poolclass=pool.NullPool)
    try:
        with engine.begin() as conn:
            conn.execute(text("SET session_replication_role = replica"))
            _insert(conn, table, _valid(table))
        if nullable:
            with engine.begin() as conn:
                conn.execute(text("SET session_replication_role = replica"))
                conn.execute(text(f"DELETE FROM {table}"))  # the filler key is the same for every row
                _insert(conn, table, _valid(table, **{column: None}))
        with pytest.raises(DBAPIError) as refused, engine.begin() as conn:
            conn.execute(text("SET session_replication_role = replica"))
            conn.execute(text(f"DELETE FROM {table}"))
            _insert(conn, table, _valid(table, **{column: "15.12.2026"}))
        assert f"ck_{table}_{column}_iso" in str(refused.value)
    finally:
        engine.dispose()


def test_the_upgrade_validates_all_ten_constraints_over_existing_rows(pg):  # AC-71, AC-72
    with fresh_database(pg) as dsn:
        command.upgrade(alembic_config(dsn), BEFORE)
        assert _constraints(dsn) == (0, 0)
        _seed_valid_rows(dsn)
        command.upgrade(alembic_config(dsn), AFTER)
        assert current_revision(dsn) == AFTER
        assert _constraints(dsn) == (10, 10)
        command.upgrade(alembic_config(dsn), AFTER)  # re-running adds nothing
        assert _constraints(dsn) == (10, 10)


def test_a_bad_row_stops_the_upgrade_and_changes_nothing(pg):  # AC-73, AC-74
    with fresh_database(pg) as dsn:
        command.upgrade(alembic_config(dsn), BEFORE)
        engine = create_engine(dsn, poolclass=pool.NullPool)
        with engine.begin() as conn:
            conn.execute(text("SET session_replication_role = replica"))
            _insert(conn, "holdings", _valid("holdings", as_of_date="15.12.2026"))
            _insert(conn, "releases", _valid("releases", published_at="yesterday"))
        engine.dispose()
        with pytest.raises(DBAPIError) as stopped:
            command.upgrade(alembic_config(dsn), AFTER)
        message = str(stopped.value.orig)
        assert message.startswith("holdings.as_of_date: 1 row(s) are not ISO dates, e.g. (")
        assert "releases.published_at: 1 row(s) are not ISO dates" in message
        assert current_revision(dsn) == BEFORE
        assert _constraints(dsn) == (0, 0)


def test_a_downgrade_drops_the_ten_constraints(pg):
    with fresh_database(pg) as dsn:
        command.upgrade(alembic_config(dsn), AFTER)
        assert _constraints(dsn) == (10, 10)
        command.downgrade(alembic_config(dsn), BEFORE)
        assert _constraints(dsn) == (0, 0)


def test_there_is_one_alembic_head(pg):  # AC-75
    assert len(ScriptDirectory.from_config(alembic_config(pg)).get_heads()) == 1


def test_the_revision_also_runs_as_offline_sql(pg):
    """Like every revision: `alembic upgrade 0035:0036 --sql` prints one DO block that counts, then adds the ten constraints."""
    cfg = alembic_config(pg)
    cfg.output_buffer = io.StringIO()
    command.upgrade(cfg, f"{BEFORE}:{AFTER}", sql=True)
    sql = cfg.output_buffer.getvalue()
    assert sql.count("DO $$") == 1
    assert all(f"ADD CONSTRAINT {name} CHECK" in sql for name in NAMES)
