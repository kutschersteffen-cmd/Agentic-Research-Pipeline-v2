"""Values made from the database and kept in memory until one of the tables they were made of changes.

The version of a table is the sum of its counters in `table_changes`, which a trigger moves inside each writing transaction
(revision 0052). Reading all versions takes under a millisecond, so every use of a kept value asks the database first: a
value is never older than the request, in this process or with several API workers."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Hashable, Iterable, Mapping
from functools import lru_cache, wraps
from threading import Lock
from typing import Any, Concatenate, NamedTuple, ParamSpec, TypeVar

from sqlalchemy import text

from arp.db import reads
from arp.db.engine import connections_of_its_own, get_engine

T = TypeVar("T")
P = ParamSpec("P")

_VERSIONS = text("SELECT table_name, sum(changes)::bigint FROM table_changes GROUP BY table_name")
_COUNTED = text("SELECT tgrelid::regclass::text FROM pg_trigger WHERE tgname = 'trg_table_changed' AND tgenabled <> 'D'")
_EVERY_TABLE_OR_VIEW = text("SELECT relname FROM pg_class WHERE relnamespace = current_schema()::regnamespace AND relkind IN ('r', 'v', 'm', 'p', 'f')")
# What each view is made of: tables, and other views, which have rows of their own here.
_VIEWS = text("""
    SELECT DISTINCT v.relname, t.relname FROM pg_rewrite r
    JOIN pg_class v ON v.oid = r.ev_class AND v.relkind = 'v' AND v.relnamespace = current_schema()::regnamespace
    JOIN pg_depend d ON d.classid = 'pg_rewrite'::regclass AND d.objid = r.oid AND d.refclassid = 'pg_class'::regclass
    JOIN pg_class t ON t.oid = d.refobjid AND t.oid <> v.oid""")
_NOT_DATA = {"alembic_version", "table_changes"}  # a statement that names them reads no data
_ONE_NAMESPACE = reads.document_counter("")
_MAX_KEPT = 128


class Counted(NamedTuple):
    tables: frozenset[str]  # a write to them moves their version
    views: Mapping[str, frozenset[str]]  # what each view reads
    others: frozenset[str]  # tables without the trigger: an answer that reads one is not kept


@lru_cache
def _counted(dsn: str) -> Counted:
    with get_engine(dsn).connect() as conn:
        tables = frozenset(conn.scalars(_COUNTED))
        every = frozenset(conn.scalars(_EVERY_TABLE_OR_VIEW))
        views: dict[str, frozenset[str]] = {}
        for view, source in conn.execute(_VIEWS):
            views[view] = views.get(view, frozenset()) | {source}
    return Counted(tables, views, every - tables - views.keys() - _NOT_DATA)


Versions = Mapping[str, int]


def read_versions(dsn: str) -> Versions:
    with get_engine(dsn).connect() as conn:
        return {name: changes for name, changes in conn.execute(_VERSIONS)}


def tables_among(dsn: str, words: Iterable[str]) -> frozenset[str] | None:
    """The tables among `words`; None when one of them does not count its changes."""
    counted, names = _counted(dsn), set(words)
    while views := names & counted.views.keys():
        names -= views
        names.update(*(counted.views[view] for view in views))
    if names & counted.others:
        return None
    return frozenset(name for name in names if name in counted.tables or name.startswith(_ONE_NAMESPACE))


def same(tables: Iterable[str], then: Versions, now: Versions) -> bool:
    return all(then.get(t) == now.get(t) for t in tables)


class _Slot:
    def __init__(self) -> None:
        self.lock = Lock()
        self.value: Any = None
        self.tables: frozenset[str] | None = None  # None: nothing kept
        self.versions: Versions = {}


_slots: OrderedDict[Hashable, _Slot] = OrderedDict()
_slots_lock = Lock()


def _slot(key: Hashable) -> _Slot:
    with _slots_lock:
        slot = _slots.setdefault(key, _Slot())
        _slots.move_to_end(key)
        while len(_slots) > _MAX_KEPT:
            _slots.popitem(last=False)
        return slot


def kept(make: Callable[Concatenate[str, P], T]) -> Callable[Concatenate[str, P], T]:
    """Decorator of `make(dsn, ...)`: hands out the value of the last call with the same arguments while no table it read has
    changed. The first caller makes it, the others wait. Callers share the value: nobody may change it. An error is not kept.

    `make` must depend on nothing but the database, its arguments and files of the repository."""

    @wraps(make)
    def unchanged(dsn: str, *args: P.args, **kwargs: P.kwargs) -> T:
        if not isinstance(dsn, str):  # an open connection sees what it has not committed yet
            return make(dsn, *args, **kwargs)
        slot = _slot((make, dsn, _hashable(args), _hashable(sorted(kwargs.items()))))
        with slot.lock, connections_of_its_own():
            versions = read_versions(dsn)  # before `make`: a write during it makes the value old, never wrongly new
            if slot.tables is not None and same(slot.tables, slot.versions, versions):
                reads.note(slot.tables)
                return slot.value
            with reads.noted() as words:
                value = make(dsn, *args, **kwargs)
            slot.tables, slot.versions, slot.value = tables_among(dsn, words), versions, value
            return value

    return unchanged


def _hashable(argument: Any) -> Hashable:
    return tuple(map(_hashable, argument)) if isinstance(argument, (list, tuple)) else argument


def forget() -> None:
    """Drops every kept value and what is known about the tables (tests that rebuild the database)."""
    with _slots_lock:
        _slots.clear()
    _counted.cache_clear()
