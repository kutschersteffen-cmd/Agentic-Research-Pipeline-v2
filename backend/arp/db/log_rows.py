"""Append-only logs in the `app_log_rows` table (spec run-inputs-in-postgres, slice 3): one INSERT per event, so
two writers never rewrite each other's rows, and a read folds only its own log (and scope)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sqlalchemy import delete, insert, select, text
from sqlalchemy.orm import Session

from arp.db.engine import get_engine
from arp.db.postgres_models import AppLogRowModel as Row


class LogRows:
    def __init__(self, dsn: str, log: str, scope: str = "") -> None:
        self.dsn = dsn
        self.log = log
        self.scope = scope

    def append(self, *bodies: Any) -> None:
        """All of `bodies` in one statement, so they land whole or not at all."""
        if bodies:
            with Session(get_engine(self.dsn)) as s, s.begin():
                s.execute(insert(Row), [{"log": self.log, "scope": self.scope, "body": b} for b in bodies])

    def rows(self) -> list[Any]:
        with Session(get_engine(self.dsn)) as s:
            return [b for b in s.scalars(select(Row.body).where(Row.log == self.log, Row.scope == self.scope).order_by(Row.id))]

    def update(self, compute: Callable[[list[Any]], list[Any]]) -> None:
        """Reads the rows, lets `compute` answer the events to add (it may raise to add none), and appends them, all
        under one lock for this log and scope, so two writers deciding on the same rows take turns."""
        with Session(get_engine(self.dsn)) as s, s.begin():
            s.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"app_log:{self.log}:{self.scope}"})
            rows = [b for b in s.scalars(select(Row.body).where(Row.log == self.log, Row.scope == self.scope).order_by(Row.id))]
            if bodies := compute(rows):
                s.execute(insert(Row), [{"log": self.log, "scope": self.scope, "body": b} for b in bodies])

    def replace(self, bodies: list[Any]) -> None:
        """The whole log becomes `bodies`, in one transaction: a failed insert leaves the old rows."""
        with Session(get_engine(self.dsn)) as s, s.begin():
            s.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"app_log:{self.log}:{self.scope}"})
            s.execute(delete(Row).where(Row.log == self.log, Row.scope == self.scope))
            if bodies:
                s.execute(insert(Row), [{"log": self.log, "scope": self.scope, "body": b} for b in bodies])


def rows_by_scope(dsn: str, log: str, prefix: str) -> dict[str, list[Any]]:
    """scope -> its rows in `id` order, for every scope of `log` that starts with `prefix`."""
    out: dict[str, list[Any]] = {}
    with Session(get_engine(dsn)) as s:
        for scope, body in s.execute(select(Row.scope, Row.body).where(Row.log == log, Row.scope.startswith(prefix, autoescape=True)).order_by(Row.id)):
            out.setdefault(scope, []).append(body)
    return out
