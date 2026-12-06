"""Read-only comparison of a database with the ORM and the Alembic head: `arp db check-postgres` and the
startup check (`arp.db.session.require_cutover`). Changes nothing, so it is safe to point at production."""

from __future__ import annotations

from typing import TYPE_CHECKING

from arp.db.company_rekey import unmatched_company_rows
from arp.db.engine import get_engine
from arp.db.migrations import current_revision, head_revision

if TYPE_CHECKING:
    from sqlalchemy import Connection


def _models():
    import arp.db.models  # noqa: F401  (registers the company-foundation tables on Base)
    from arp.db.postgres_models import Base

    return Base.metadata.sorted_tables


def _missing(conn: Connection) -> tuple[list[str], list[str]]:
    """(missing tables, missing "table.column" strings): what the models define and the database lacks."""
    from sqlalchemy import inspect

    inspector = inspect(conn)
    existing = set(inspector.get_table_names())
    tables, columns = [], []
    for table in _models():
        if table.name not in existing:
            tables.append(table.name)
            continue
        have = {col["name"] for col in inspector.get_columns(table.name)}
        columns.extend(f"{table.name}.{col.name}" for col in table.columns if col.name not in have)
    return sorted(tables), columns


def schema_gaps(dsn: str) -> tuple[list[str], list[str], str | None, str]:
    """(missing tables, missing "table.column" strings, recorded Alembic revision, script head), as
    `schema_report` lists them, without its row scan."""
    with get_engine(dsn).connect() as conn:
        tables, columns = _missing(conn)
    return tables, columns, current_revision(dsn), head_revision()


def _drift(conn: Connection) -> list[str]:
    """Differences nothing here acts on (a column the models no longer define, a nullability mismatch)."""
    from sqlalchemy import inspect

    inspector = inspect(conn)
    existing = set(inspector.get_table_names())
    drift: list[str] = []
    for table in sorted(_models(), key=lambda t: t.name):
        if table.name not in existing:
            continue
        db_columns = {col["name"]: col for col in inspector.get_columns(table.name)}
        for column in table.columns:
            db_column = db_columns.get(column.name)
            if db_column is not None and db_column["nullable"] and not column.nullable:
                drift.append(f"{table.name}.{column.name} is nullable in the database, NOT NULL in the model")
        for name in sorted(set(db_columns) - {c.name for c in table.columns}):
            drift.append(f"{table.name}.{name} exists in the database but not in the models")
    return drift


def schema_report(dsn: str) -> dict:
    """What this database has versus what the models and the Alembic head define. `current` is True when the
    pgvector extension is present, the revision is the head and no table or column is missing."""
    from sqlalchemy import text

    with get_engine(dsn).connect() as conn:
        tables, columns = _missing(conn)
        has_vector = bool(conn.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")).first())
        drift = _drift(conn)
        unmatched = unmatched_company_rows(conn) if "companies" not in tables else {}
    revision, head = current_revision(dsn), head_revision()
    return {
        "vector_extension": has_vector,
        "revision": revision,
        "head": head,
        "missing_tables": tables,
        "missing_columns": columns,
        "drift": drift,
        "unmatched_company_rows": unmatched,
        "current": has_vector and revision == head and not (tables or columns),
    }
