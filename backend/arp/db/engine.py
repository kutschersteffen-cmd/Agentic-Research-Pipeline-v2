"""Pure leaf SQLAlchemy Engine cache for Postgres.

Kept separate from `arp.db.schema_check` and `arp.db.session` so low-level
repositories (such as `JsonDocumentRepo`) can open sessions without introducing
import cycles into the schema migration layer.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from typing import TYPE_CHECKING

from arp.core.errors import NotConfigured
from arp.db import reads

if TYPE_CHECKING:
    from sqlalchemy import Connection, Engine
    from sqlalchemy.orm import Session


class PostgresExtraNotInstalled(NotConfigured):
    def __init__(self, exc: Exception) -> None:
        super().__init__(
            "sqlalchemy/psycopg/pgvector aren't installed; they are required dependencies: "
            f"pip install -e . Original import error: {exc}"
        )


_CONNECT_TIMEOUT_SECONDS = 10
_POOL_OF_ITS_OWN = {"pool_size": 1, "max_overflow": 3}
_level: ContextVar[int] = ContextVar("level", default=0)  # how many `connections_of_its_own` are open inside each other


@contextmanager
def connections_of_its_own() -> Iterator[None]:
    """Connections opened inside come from another pool. For work that others wait for while they hold a connection: from the
    same pool, a crowd of waiting requests would leave none for the work they wait for."""
    token = _level.set(_level.get() + 1)
    try:
        yield
    finally:
        _level.reset(token)


def get_engine(dsn: str | Connection) -> Engine | Connection:
    """One pooled Engine per DSN for the process lifetime, and one more per level of `connections_of_its_own`. A store built on
    an open Connection instead of a DSN works inside that connection's transaction: its own commits reach the database only
    when the owner commits."""
    return _pooled_engine(dsn, _level.get()) if isinstance(dsn, str) else dsn


def dsn_of(session: Session) -> str:
    """The DSN of a session, for a value kept per database. What is read with it does not see what the session has not
    committed yet."""
    return session.get_bind().get_execution_options()["dsn"]


@lru_cache
def _pooled_engine(dsn: str, level: int = 0) -> Engine:
    try:
        from sqlalchemy import create_engine, event
    except ImportError as exc:  # pragma: no cover - exercised only without the optional extra
        raise PostgresExtraNotInstalled(exc) from exc
    from arp.config import get_settings

    settings = get_settings()
    connect_args = {} if "connect_timeout" in dsn else {"connect_timeout": _CONNECT_TIMEOUT_SECONDS}
    pool = _POOL_OF_ITS_OWN if level else {"pool_size": settings.postgres_pool_size, "max_overflow": settings.postgres_max_overflow}
    engine = create_engine(
        dsn,
        pool_pre_ping=True,
        connect_args=connect_args,
        **pool,
        execution_options={"dsn": dsn},
    )
    event.listen(engine, "connect", _without_jit)
    event.listen(engine, "before_cursor_execute", _tell_readers)
    return engine


def _without_jit(connection, _record) -> None:
    """Postgres compiles a query it takes for expensive before it runs it. Ours run for milliseconds and compiling the
    meeting list took 0.7 s of its 0.8 s. A `SET` rather than a connection option, which PgBouncer refuses."""
    connection.execute("SET jit = off")
    connection.commit()  # a rollback would undo it


def _tell_readers(_connection, _cursor, statement: str, parameters, *_rest) -> None:
    reads.note_statement(statement, parameters)
