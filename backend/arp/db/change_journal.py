"""Changes that can be undone as a whole (spec data-hub, slice 1).

Inside `recording`, a trigger on every table writes each inserted, updated and deleted row to `change_journal`, whatever
code or SQL caused it. `undo` plays those rows backwards in one transaction. A row somebody changed since is "in the
way": then nothing is undone, and `InTheWay` names the later changes. Rows the change never touched stay as they are."""

from __future__ import annotations

import json
from collections.abc import Callable, Collection, Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from graphlib import CycleError, TopologicalSorter
from itertools import groupby
from typing import NamedTuple
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import Row, func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from arp.core.auth import Principal
from arp.core.errors import ClientInputError
from arp.db.models import ChangeJournalRow, DataChange

RELEASE = "release"  # undone only by going back on the page Release

# Whose a security or holding is does not wait for a release: undoing a later merge or match sets it on rows the release
# wrote. Such a write belongs to no change, and is not in the way of going back.
OWNER_COLUMNS = {"holdings": {"company_id"}, "securities": {"company_id", "company_uuid"}}

# (table, old row, new row, row now) -> the columns to write, or None when the row stays in the way.
Mend = Callable[[str, dict, dict, dict], dict | None]


class UnknownChange(ClientInputError):
    status_code = 404


class AlreadyUndone(ClientInputError):
    status_code = 409


class Blocker(BaseModel):
    """A later change that touched a row this one would restore; without an id, an edit outside any change."""

    change_id: UUID | None = None
    kind: str | None = None
    title: str


class InTheWay(ClientInputError):
    status_code = 409

    def __init__(self, blocked_by: list[Blocker]) -> None:
        super().__init__(f"{len(blocked_by)} later changes are in the way.")
        self.blocked_by = blocked_by


def _set_recorder(session: Session, change_id: UUID | None) -> None:
    session.execute(select(func.set_config("arp.change_id", str(change_id or ""), True)))  # True: until the transaction ends


@contextmanager
def recording(session: Session, kind: str, title: str, by: Principal, payload: dict | None = None) -> Iterator[DataChange]:
    """Everything this session writes inside the block belongs to the new change it yields."""
    if session.scalar(select(func.current_setting("arp.change_id", True))):
        raise RuntimeError("a change is already being recorded in this transaction")
    change = DataChange(kind=kind, title=title, by_id=by.user_id, by_name=by.name, payload=payload or {})
    session.add(change)
    session.flush()  # also writes what was pending before the block, which is not part of the change
    _set_recorder(session, change.change_id)
    yield change
    session.flush()
    _set_recorder(session, None)  # after an error the transaction is rolled back, and the setting with it


def undo(
    session: Session, change_id: UUID, by: Principal, *, keep_inserted: Collection[str] = (), mend: Mend | None = None,
) -> DataChange:  # fmt: skip
    """Takes a change back, or raises and leaves every row as it is. Rows it added to a table of `keep_inserted` stay.
    `mend` may put an updated row back that somebody edited since, when the edit was about something else."""
    change = session.get(DataChange, change_id, with_for_update=True)
    if change is None:
        raise UnknownChange("Unknown change.")
    if change.undone_at is not None:
        raise AlreadyUndone("Already undone.")
    session.flush()
    timezone = session.scalar(select(func.current_setting("timezone")))
    try:
        with session.begin_nested():  # when it fails, this also puts the time zone back
            session.execute(select(func.set_config("timezone", "UTC", True)))  # as in the journal
            if blocked := _play_back(session, change, keep_inserted, mend):
                raise InTheWay(blocked)
            session.execute(select(func.set_config("timezone", timezone, True)))
    except IntegrityError as exc:  # a unique value is taken again, or a later row still needs one of these
        raise InTheWay(_later_changes(session, change_id, exc.orig.diag.table_name or "the data")) from None  # type: ignore[union-attr]
    session.expire_all()  # the rows were written with SQL
    change.undone_at, change.undone_by_name = func.clock_timestamp(), by.name
    session.flush()
    session.refresh(change)
    return change


def recent(session: Session, kind: str | None, limit: int, before: datetime | None) -> list[DataChange]:
    """The changes, newest first, also the undone ones."""
    stmt = select(DataChange).order_by(DataChange.at.desc()).limit(limit)
    if kind is not None:
        stmt = stmt.where(DataChange.kind == kind)
    if before is not None:
        stmt = stmt.where(DataChange.at < before)
    return list(session.scalars(stmt))


def _play_back(session: Session, change: DataChange, keep_inserted: Collection[str], mend: Mend | None) -> list[Blocker]:
    """Reverses the journal rows, newest first, and returns what is in the way."""
    J, change_id = ChangeJournalRow, change.change_id
    rows = session.execute(select(J.id, J.table_name, J.op).where(J.change_id == change_id).order_by(J.id.desc())).all()
    blocked: dict[tuple[UUID | None, str], Blocker] = {}
    for table_name, op, ids in _runs(session, rows):
        if op == "I" and table_name in keep_inserted:
            continue
        table = _read_table(session, table_name)
        if change.kind == RELEASE:
            table = table._replace(owner_columns=OWNER_COLUMNS.get(table_name, ()))
        if op == "D":
            _insert_again(session, table, ids)
        elif op == "I":
            for journal_id in set(ids) - _delete_inserted(session, table, ids):
                later = _later_changes(session, change_id, table_name, _key_of(session, table, journal_id))
                if not (_only_owner_edits(later, table) and _delete_inserted(session, table, [journal_id], table.owner_columns)):
                    _add(blocked, later)
        else:
            for journal_id in ids:  # one at a time: a run may update the same row twice
                if _update_back(session, table, journal_id) or (mend and _mend_row(session, table, journal_id, mend)):
                    continue
                later = _later_changes(session, change_id, table_name, _key_of(session, table, journal_id))
                if not (_only_owner_edits(later, table) and _update_back(session, table, journal_id, table.owner_columns)):
                    _add(blocked, later)
    return list(blocked.values())


def _runs(session: Session, rows: Sequence[Row]) -> Iterator[tuple[str, str, list[int]]]:
    """The journal rows in runs of one table and one kind of write. A load adds rows to several tables in turn, which would be a
    statement per row: inserts that follow each other are taken table by table instead, a table before those it points at."""
    order = _tables_by_reference(session, {r.table_name for r in rows if r.op == "I"})
    for inserted, stretch in groupby(rows, key=lambda r: r.op == "I" and r.table_name in order):
        taken = list(stretch)
        if inserted:
            taken.sort(key=lambda r: order[r.table_name])  # within a table the newest stays first
        for (table_name, op), run in groupby(taken, key=lambda r: (r.table_name, r.op)):
            yield table_name, op, [r.id for r in run]


def _tables_by_reference(session: Session, names: set[str]) -> dict[str, int]:
    """The place of each table: one that has a foreign key comes before the table it points at. Empty when they point at each other."""
    points_at = session.execute(text("""
        SELECT DISTINCT conrelid::regclass::text, confrelid::regclass::text FROM pg_constraint
        WHERE contype = 'f' AND conrelid <> confrelid AND conrelid::regclass::text = ANY(:names) AND confrelid::regclass::text = ANY(:names)"""),
        {"names": list(names)}).all()  # fmt: skip
    sorter = TopologicalSorter({name: {child for child, parent in points_at if parent == name} for name in names})
    try:
        return {name: place for place, name in enumerate(sorter.static_order())}
    except CycleError:
        return {}


def _only_owner_edits(later: list[Blocker], table: _Table) -> bool:
    """No recorded change touched the row since, so another owner may be all that differs."""
    return bool(table.owner_columns) and all(b.change_id is None for b in later)


def _add(blocked: dict[tuple[UUID | None, str], Blocker], found: list[Blocker]) -> None:
    blocked.update({(b.change_id, b.title): b for b in found})


def _later_changes(session: Session, change_id: UUID, table_name: str, key: dict | None = None) -> list[Blocker]:
    """The changes after `change_id`, not undone, that touched the row `key` of the table (any row without a key)."""
    J, C = ChangeJournalRow, DataChange
    last = select(func.max(J.id)).where(J.change_id == change_id).scalar_subquery()
    stmt = select(C.change_id, C.kind, C.title).join(J, J.change_id == C.change_id).where(
        J.table_name == table_name, J.id > last, C.undone_at.is_(None))
    if key is not None:
        stmt = stmt.where(or_(J.old_row.contains(key), J.new_row.contains(key)))
    found = [Blocker(change_id=i, kind=kind, title=title) for i, kind, title in session.execute(stmt.distinct())]
    return found or [Blocker(title=f"Edited in {table_name}")]


# --- one table ---


class _Table(NamedTuple):
    name: str
    columns: list[str]  # without the generated ones
    json_columns: set[str]
    key: list[str]
    owner_columns: Collection[str] = ()  # set only while a release is undone

    def same_key(self, row: str) -> str:
        return " AND ".join(f't."{c}" = {row}."{c}"' for c in self.key)

    def old_value(self, column: str) -> str:
        """The column of the old row `r` of journal row `j`, with JSON null and SQL NULL told apart."""
        if column not in self.json_columns:
            return f'r."{column}"'
        return f"""CASE WHEN '{column}' = ANY(j.old_json_nulls) THEN 'null'::jsonb ELSE NULLIF(r."{column}", 'null'::jsonb) END"""


def _read_table(session: Session, name: str) -> _Table:
    rows = session.execute(text("""
        SELECT a.attname, a.atttypid = 'jsonb'::regtype, a.attnum = ANY(i.indkey) FROM pg_attribute a
        JOIN pg_index i ON i.indrelid = a.attrelid AND i.indisprimary
        WHERE a.attrelid = to_regclass(quote_ident(:name)) AND a.attnum > 0 AND NOT a.attisdropped AND a.attgenerated = ''
        ORDER BY a.attnum"""), {"name": name}).all()  # fmt: skip
    return _Table(name, [c for c, _, _ in rows], {c for c, is_json, _ in rows if is_json}, [c for c, _, is_key in rows if is_key])


def _key_of(session: Session, table: _Table, journal_id: int) -> dict:
    new_row = session.scalars(select(ChangeJournalRow.new_row).where(ChangeJournalRow.id == journal_id)).one() or {}
    return {c: new_row.get(c) for c in table.key}


def _insert_again(session: Session, table: _Table, ids: list[int]) -> None:
    then = set(session.scalars(text("SELECT jsonb_object_keys(old_row) FROM change_journal WHERE id = :id"), {"id": ids[0]}))
    columns = [c for c in table.columns if c in then]  # a column added since gets its default
    session.execute(text(f"""
        INSERT INTO "{table.name}" ({", ".join(f'"{c}"' for c in columns)}) OVERRIDING SYSTEM VALUE
        SELECT {", ".join(map(table.old_value, columns))}
        FROM change_journal j, LATERAL jsonb_populate_record(NULL::"{table.name}", j.old_row) r
        WHERE j.id = ANY(:ids) ORDER BY j.id DESC"""), {"ids": ids})


def _delete_inserted(session: Session, table: _Table, ids: list[int], ignored: Collection[str] = ()) -> set[int]:
    """Deletes the rows that are still as they were inserted, `ignored` columns aside, and returns their journal ids."""
    return set(session.scalars(text(f"""
        DELETE FROM "{table.name}" t
        USING change_journal j, LATERAL jsonb_populate_record(NULL::"{table.name}", j.new_row) n
        WHERE j.id = ANY(:ids) AND {table.same_key("n")} AND (to_jsonb(t) = j.new_row OR j.new_row - CAST(:ignored AS text[]) = (
            SELECT jsonb_object_agg(c.key, c.value) FROM jsonb_each(to_jsonb(t)) c
            WHERE jsonb_exists(j.new_row, c.key) AND c.key <> ALL(:ignored)))  -- a column added since does not count
        RETURNING j.id"""), {"ids": ids, "ignored": list(ignored)}))


def _update_back(session: Session, table: _Table, journal_id: int, ignored: Collection[str] = ()) -> bool:
    """Gives the columns the update altered, except the `ignored` ones, their old values, if they still hold what it wrote."""
    altered = set(session.scalars(text("""
        SELECT o.key FROM change_journal j, LATERAL jsonb_each(j.old_row) o
        WHERE j.id = :id AND o.value IS DISTINCT FROM j.new_row -> o.key"""), {"id": journal_id}))
    columns = [c for c in table.columns if c in altered and c not in ignored]
    if not columns:
        return True
    return session.scalar(text(f"""
        UPDATE "{table.name}" t SET {", ".join(f'"{c}" = {table.old_value(c)}' for c in columns)}
        FROM change_journal j, LATERAL jsonb_populate_record(NULL::"{table.name}", j.old_row) r,
             LATERAL jsonb_populate_record(NULL::"{table.name}", j.new_row) n
        WHERE j.id = :id AND {table.same_key("n")}
          AND {" AND ".join(f"to_jsonb(t) -> '{c}' IS NOT DISTINCT FROM j.new_row -> '{c}'" for c in columns)}
        RETURNING j.id"""), {"id": journal_id}) is not None  # fmt: skip


def _mend_row(session: Session, table: _Table, journal_id: int, mend: Mend) -> bool:
    of_row = f"""change_journal j, LATERAL jsonb_populate_record(NULL::"{table.name}", j.new_row) n
        WHERE j.id = :id AND {table.same_key("n")}"""
    found = session.execute(text(f"""
        SELECT j.old_row, j.new_row, to_jsonb(t) FROM "{table.name}" t, {of_row} FOR UPDATE OF t"""), {"id": journal_id}).first()  # fmt: skip
    columns = mend(table.name, *found) if found else None
    if columns is None:
        return False
    session.execute(text(f"""
        UPDATE "{table.name}" t SET {", ".join(f'"{c}" = m."{c}"' for c in columns)}
        FROM jsonb_populate_record(NULL::"{table.name}", CAST(:columns AS jsonb)) m, {of_row}"""),
        {"id": journal_id, "columns": json.dumps(columns)})  # fmt: skip
    return True
