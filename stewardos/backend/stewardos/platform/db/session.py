"""Database engine, session factory, and Postgres RLS scope helper."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from stewardos.core.types import AudienceScope


class Base(DeclarativeBase):
    pass


def make_engine(database_url: str):
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    return create_engine(database_url, future=True, pool_pre_ping=True, connect_args=connect_args)


def make_session_factory(database_url: str) -> sessionmaker[Session]:
    engine = make_engine(database_url)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def apply_rls_scope(session: Session, scopes: list[AudienceScope]) -> None:
    """Apply Postgres session-local RLS access_scope via set_config (safe parameterized SQL)."""
    dialect = session.bind.dialect.name if session.bind is not None else ""
    if dialect == "postgresql":
        scope_csv = ",".join(s.value for s in scopes)
        session.execute(
            text("SELECT set_config('app.access_scopes', :scopes, true)"),
            {"scopes": scope_csv},
        )


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
