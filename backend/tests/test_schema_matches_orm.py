"""The ORM and the migrations describe one schema: a model change without a revision (or the reverse) fails here."""

from __future__ import annotations

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Column, Integer, create_engine

from arp.db.postgres_models import Base


def _differences(dsn: str) -> list[str]:
    import arp.db.agent_models  # noqa: F401  (every ORM module registers its tables on the shared Base)
    import arp.db.models  # noqa: F401
    import arp.db.plan_models  # noqa: F401
    import arp.db.trace_models  # noqa: F401

    def flat(items):
        for item in items:
            yield from flat(item) if isinstance(item, list) else [item]

    with create_engine(dsn).connect() as conn:
        context = MigrationContext.configure(conn, opts={"compare_type": True})
        return [repr(d) for d in flat(compare_metadata(context, Base.metadata))]


def test_the_orm_matches_the_migrations(pg):  # AC-61
    assert _differences(pg) == []


def test_a_model_column_without_a_migration_fails_and_names_the_column(pg):  # AC-62
    table = Base.metadata.tables["run_inputs"]
    table.append_column(Column("not_in_any_migration", Integer))
    try:
        found = _differences(pg)
    finally:
        table._columns.remove(table.c.not_in_any_migration)
    assert len(found) == 1 and "not_in_any_migration" in found[0]
