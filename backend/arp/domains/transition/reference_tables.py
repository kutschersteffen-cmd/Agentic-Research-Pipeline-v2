"""Reference tables (spec rule-core, "Reference tables"): factors and limits from outside the reports, each row with its source, in versions
that never change. Formulas read the newest version with `lookup`; they get it through the hook `reference_tables`."""

from __future__ import annotations

import math
import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import text

from arp.config import get_settings
from arp.core.rule_formula import FormulaTable, TableRow
from arp.core.rule_formula.tree import table_key
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import require_dsn
from arp.domains.transition.store import Conflict, Invalid, NotFound, now, tx
from arp.platform.hooks import table_released, table_used_by

NAMESPACE = "reference_tables"
STALE = "Someone else changed this table. Load it again."
NO_DRAFT = "There is no draft to release."
FIXED = "The key name and the kind of value are fixed after the first release."
ONE_ROW = "A table without a key name holds exactly one row."

Trimmed = StringConstraints(strip_whitespace=True)
Name = Annotated[str, Trimmed, Field(min_length=1, max_length=60, pattern=r'^[^"\r\n]*$')]


class ReferenceRow(BaseModel):
    key: Annotated[str, Trimmed, Field(max_length=100)] | None = None
    value: bool | float | Annotated[str, Trimmed, Field(max_length=300)] | None = Field(default=None, description="A number, or a text in a table of texts.")
    source: Annotated[str, Trimmed, Field(max_length=300)] = ""


class TableBody(BaseModel):
    name: Name
    key_name: Annotated[str, Trimmed, Field(min_length=1, max_length=60)] | None = Field(default=None, description="Null for a table that is a single value.")
    value_kind: Literal["number", "text"]
    unit: Annotated[str, Trimmed, Field(max_length=60)] | None = None
    rows: list[ReferenceRow] = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def _fitting(self) -> TableBody:
        self.unit = self.unit or None
        if self.unit and self.value_kind == "text":
            raise ValueError("Only numbers have a unit.")
        if not self.key_name:
            self.rows = [r.model_copy(update={"key": None}) for r in self.rows]
        return self


class SaveTable(BaseModel):
    rev: int
    body: TableBody | None


class ReleaseTable(BaseModel):
    rev: int


class TableVersion(BaseModel):
    version: int
    body: TableBody
    released_by: str
    released_at: str


class TableLine(BaseModel):
    table_id: str
    name: str
    key_name: str | None
    value_kind: Literal["number", "text"]
    unit: str | None
    version: int | None
    rows: int
    has_draft: bool


class TableList(BaseModel):
    tables: list[TableLine]


class TableView(BaseModel):
    table_id: str
    rev: int
    released: TableBody | None
    draft: TableBody | None
    versions: list[TableVersion]
    used_by: list[str]


class _Stored(BaseModel):
    """What the document of a table holds; `newest` stands apart, so that formulas read no older version."""

    rev: int = 1
    draft: TableBody | None = None
    newest: TableVersion | None = None
    older: list[TableVersion] = Field(default_factory=list)

    @property
    def names(self) -> set[str]:
        return {body.name.casefold() for body in (self.draft, self.newest and self.newest.body) if body}


def check_rows(body: TableBody) -> None:
    """Raises `Invalid` for the first row that is wrong."""
    if not body.key_name and len(body.rows) != 1:
        raise Invalid(ONE_ROW)
    seen: set[str] = set()
    for n, row in enumerate(body.rows, 1):
        key = table_key(row.key)
        if body.key_name and not key:
            raise Invalid(f"Row {n}: a key is missing.")
        if key in seen:
            raise Invalid(f"Row {n}: “{row.key}” stands there twice.")
        seen.add(key)
        if body.value_kind == "number" and (row.value is None or isinstance(row.value, bool | str) or not math.isfinite(row.value)):
            raise Invalid(f"Row {n}: the value is not a number.")
        if body.value_kind == "text" and not (isinstance(row.value, str) and row.value):
            raise Invalid(f"Row {n}: the value is not a text.")
        if not row.source:
            raise Invalid(f"Row {n}: a source is missing.")


def _repo() -> JsonDocumentRepo:
    return JsonDocumentRepo(require_dsn(get_settings()), NAMESPACE)


def _get(table_id: str) -> _Stored:
    found = _repo().get(table_id)
    if found is None:
        raise NotFound(f"Reference table {table_id} not found.")
    return _Stored.model_validate(found)


def _view(table_id: str, t: _Stored) -> TableView:
    versions = [*t.older, *([t.newest] if t.newest else [])]
    return TableView(table_id=table_id, rev=t.rev, released=t.newest and t.newest.body, draft=t.draft, versions=versions, used_by=table_used_by(table_id))


def _change(table_id: str, change, body: TableBody | None = None) -> _Stored:
    """Stores `change(table)` in one transaction; with a `body`, its name must be free, and two that take one at the same moment wait for each other."""
    repo = _repo()
    with tx() as session:
        if body:
            session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:ns), 0)"), {"ns": NAMESPACE})
            if any(body.name.casefold() in _Stored.model_validate(t).names for i, t in repo.list_items("older") if i != table_id):
                raise Conflict(f"There is already a table “{body.name}”.")
        return _Stored.model_validate(repo.update(table_id, lambda now_stored: change(now_stored).model_dump(), session))


def _at(rev: int, stored: dict | None) -> _Stored:
    if stored is None:
        raise NotFound("This reference table no longer exists.")
    found = _Stored.model_validate(stored)
    if found.rev != rev:
        raise Conflict(STALE)
    return found


def list_tables() -> TableList:
    lines = []
    for table_id, stored in _repo().list_items("older"):
        t = _Stored.model_validate(stored)
        body = t.newest.body if t.newest else t.draft
        lines.append(TableLine(table_id=table_id, name=body.name, key_name=body.key_name, value_kind=body.value_kind, unit=body.unit,
                               version=t.newest and t.newest.version, rows=len(body.rows), has_draft=t.draft is not None))
    return TableList(tables=sorted(lines, key=lambda line: line.name.casefold()))


def get_table(table_id: str) -> TableView:
    return _view(table_id, _get(table_id))


def create_table(body: TableBody) -> TableView:
    check_rows(body)
    table_id = uuid.uuid4().hex
    return _view(table_id, _change(table_id, lambda _: _Stored(draft=body), body))


def save_draft(table_id: str, rev: int, body: TableBody | None) -> TableView | None:
    """`body` None discards the draft; a table that was never released goes with it, and the answer is None."""
    if body:
        check_rows(body)

    def change(stored: dict | None) -> _Stored:
        t = _at(rev, stored)
        released = t.newest and t.newest.body
        if body and released and (body.key_name, body.value_kind) != (released.key_name, released.value_kind):
            raise Invalid(FIXED)
        return t.model_copy(update={"draft": body, "rev": rev + 1})

    if body is None and _get(table_id).newest is None:
        _repo().delete_if(table_id, lambda stored: _at(rev, stored).newest is None)
        return None
    return _view(table_id, _change(table_id, change, body))


def release(table_id: str, rev: int, by: str) -> TableView:
    """The draft becomes the next version, and what reads the table is calculated again."""
    def change(stored: dict | None) -> _Stored:
        t = _at(rev, stored)
        if t.draft is None:
            raise Conflict(NO_DRAFT)
        fresh = TableVersion(version=t.newest.version + 1 if t.newest else 1, body=t.draft, released_by=by, released_at=now())
        return _Stored(rev=rev + 1, newest=fresh, older=[*t.older, *([t.newest] if t.newest else [])])

    stored = _change(table_id, change)
    table_released(table_id)
    return _view(table_id, stored)


def released_tables() -> list[FormulaTable]:
    """The newest version of every released table, as formulas read it."""
    found = []
    for table_id, stored in _repo().list_items("older", "draft"):
        t = _Stored.model_validate(stored)
        if t.newest:
            b = t.newest.body
            rows = {table_key(r.key): TableRow(r.key, r.value, r.source) for r in b.rows}
            found.append(FormulaTable(table_id, b.name, b.key_name, b.value_kind, b.unit, t.newest.version, rows))
    return found
