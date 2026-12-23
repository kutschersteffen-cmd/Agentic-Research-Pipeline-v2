"""Pure leaf SQLAlchemy Engine cache for Postgres.

Kept separate from `arp.db.schema_check` and `arp.db.session` so low-level
repositories (such as `JsonDocumentRepo`) can open sessions without introducing
import cycles into the schema migration layer.
"""

from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING

from arp.core.errors import NotConfigured

if TYPE_CHECKING:
    from sqlalchemy import Connection, Engine


class PostgresExtraNotInstalled(NotConfigured):
    def __init__(self, exc: Exception) -> None:
        super().__init__(
            "sqlalchemy/psycopg/pgvector aren't installed; they are required dependencies: "
            f"pip install -e . Original import error: {exc}"
        )


_CONNECT_TIMEOUT_SECONDS = 10


def get_engine(dsn: str | Connection) -> Engine | Connection:
    """One pooled Engine per DSN for the process lifetime. A store built on an open Connection instead of a DSN works
    inside that connection's transaction: its own commits reach the database only when the owner commits."""
    return _pooled_engine(dsn) if isinstance(dsn, str) else dsn


@lru_cache
def _pooled_engine(dsn: str) -> Engine:
    try:
        from sqlalchemy import create_engine, event
    except ImportError as exc:  # pragma: no cover - exercised only without the optional extra
        raise PostgresExtraNotInstalled(exc) from exc
    from arp.config import get_settings

    settings = get_settings()
    connect_args = {} if "connect_timeout" in dsn else {"connect_timeout": _CONNECT_TIMEOUT_SECONDS}
    engine = create_engine(
        dsn,
        pool_pre_ping=True,
        connect_args=connect_args,
        pool_size=settings.postgres_pool_size,
        max_overflow=settings.postgres_max_overflow,
    )
    event.listen(engine, "connect", _without_jit)
    return engine


def _without_jit(connection, _record) -> None:
    """Postgres compiles a query it takes for expensive before it runs it. Ours run for milliseconds and compiling the
    meeting list took 0.7 s of its 0.8 s. A `SET` rather than a connection option, which PgBouncer refuses."""
    connection.execute("SET jit = off")
    connection.commit()  # a rollback would undo it
