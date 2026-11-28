"""Engine and transaction helpers for the company-foundation tables."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TypeVar

from sqlalchemy import Engine
from sqlalchemy.exc import DisconnectionError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.orm import Session

from arp.config import get_settings
from arp.db.postgres import get_engine as _raw_get_engine
from arp.errors import NotConfigured

logger = logging.getLogger(__name__)
T = TypeVar("T")
_WRITE_RETRIES = 3
_RETRY_BACKOFF_S = 0.5


def get_engine(dsn: str | None = None) -> Engine:
    return _raw_get_engine(dsn or require_dsn(get_settings()))


def require_dsn(settings) -> str:
    if not settings.postgres_dsn:
        raise NotConfigured("ARP_POSTGRES_DSN is required: Postgres is the system of record.")
    return settings.postgres_dsn


def require_postgres(settings) -> str:
    """Startup check (app lifespan, CLI root): a DSN is set and Postgres answers `SELECT 1`.
    The error names the DSN tried, password masked."""
    from sqlalchemy import make_url, text

    dsn = require_dsn(settings)
    try:
        with engine(dsn).connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 - any failure to connect stops startup
        reason = str(getattr(exc, "orig", None) or exc).splitlines()[0]
        masked = make_url(dsn).render_as_string(hide_password=True)
        raise NotConfigured(f"Postgres unreachable at {masked}: {reason}") from exc
    return dsn


def require_cutover(settings) -> None:
    """Startup check (app lifespan, every CLI command but `arp db ...`): the Postgres schema has no
    missing table, column or pending step. `ARP_SKIP_CUTOVER_CHECK=1` skips it."""
    from arp.db.postgres_schema import schema_gaps

    if settings.skip_cutover_check:
        return
    dsn = require_dsn(settings)
    missing, columns, pending = schema_gaps(dsn)
    if not (missing or columns or pending):
        return
    problem = (
        f"the database schema is not current (missing tables: {missing}, missing columns: {columns}, "
        f"pending steps: {pending})"
    )
    raise RuntimeError(
        f"Not cut over to Postgres: {problem}. Run `arp db upgrade` or `arp db init-postgres` "
        "(docs/INSTALLATION.md); set ARP_SKIP_CUTOVER_CHECK=1 to start anyway."
    )


def engine(dsn: str | None = None) -> Engine:
    return get_engine(dsn)


@contextmanager
def transaction(dsn: str | None = None) -> Iterator[Session]:
    """Session that commits on exit and rolls back on exception."""
    with Session(engine(dsn)) as session, session.begin():
        yield session


def retrying(fn: Callable[..., T], *args, **kwargs) -> T:
    """`fn(*args, **kwargs)`, retried with backoff while the database is unreachable, its pool
    exhausted or its connection dropped (spec §5); any other error propagates at once. Only for
    writes that are safe to repeat, and never inside a held RunStore.lock: a retry can't revive a
    dead outer transaction."""
    # ponytail: a commit whose confirmation was lost is written twice (progress counted twice, an
    # error row stored twice); idempotency keys are the upgrade path.
    for attempt in range(_WRITE_RETRIES + 1):
        try:
            return fn(*args, **kwargs)
        except (OperationalError, PoolTimeout, DisconnectionError):
            if attempt == _WRITE_RETRIES:
                raise
            logger.warning("Database write %s failed; retrying", getattr(fn, "__name__", fn), exc_info=True)
            time.sleep(_RETRY_BACKOFF_S * 2**attempt)
    raise AssertionError("unreachable")
