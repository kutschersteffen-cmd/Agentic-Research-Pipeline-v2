"""The reference tables a calculation reads with `lookup` (spec rule-core, "Reference tables"). They belong to another domain and come
through the hook `reference_tables`; they are read once per `Released`, and only when a formula names one."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from functools import cached_property

from arp.core.rule_formula import FormulaTable, Read, TableRow
from arp.platform.hooks import reference_tables

LOOKED_UP = "lookup"  # in the place of `all_rows` in a watched entry that is a value of a table


class Released(Mapping[str, FormulaTable]):
    """The newest released version of every table, by id."""

    @cached_property
    def _tables(self) -> dict[str, FormulaTable]:
        return {t.id: t for t in reference_tables()}

    def __getitem__(self, table_id: str) -> FormulaTable:
        return self._tables[table_id]

    def __iter__(self) -> Iterator[str]:
        return iter(self._tables)

    def __len__(self) -> int:
        return len(self._tables)


def row_read(tables: Mapping[str, FormulaTable], read: Read) -> TableRow | None:
    table = tables.get(read.table or "")
    return table.row(read.row) if table else None


def _seen(tables: Mapping[str, FormulaTable], table_id: str, key: str | None) -> list | None:
    row = row_read(tables, Read(None, table=table_id, row=key))
    return None if row is None else [row.value, tables[table_id].unit]


def table_watch(tables: Mapping[str, FormulaTable], reads: Iterable[Read]) -> list:
    """What the newest version says about each key that was looked up; a result stays right only while that is the same."""
    return [[r.table, r.row, LOOKED_UP, _seen(tables, r.table, r.row)] for r in reads if r.table]


def tables_hold(watched: Iterable[list], tables: Mapping[str, FormulaTable]) -> bool:
    """Whether every watched entry (from `table_watch`) still says what it did."""
    return all(_seen(tables, table_id, key) == seen for table_id, key, _, seen in watched)
