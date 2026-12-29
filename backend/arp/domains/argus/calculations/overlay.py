"""The calculated values Results, the matrix, the CSV and the data sets show (spec calculation-workbench, "Where calculated values appear").
A stored result counts only while every cell it read, and every cell of a way that was tried before, is what it was."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from arp.core.rule_formula import Read
from arp.domains.argus.calculations import store
from arp.domains.argus.calculations.model import Cell
from arp.domains.argus.calculations.solve import fingerprint, held


@dataclass(frozen=True)
class CalculatedValue:
    company_id: str
    year: int
    field_id: str
    value: float | str
    unit: str | None
    calculation_id: str
    version: int
    case_id: str | None
    inputs: list


def current(stored: list[store.StoredResult], load_cells: Callable[[], Mapping[str, list[Cell]]]) -> list[store.StoredResult]:
    """The stored results whose watched cells are what they were. Every state counts: a result that is not current is a row the step has
    not replaced yet. `load_cells` is called only when there is a row."""
    if not stored:
        return []
    cells, indexed = load_cells(), {}
    found = []
    for row in stored:
        if row.company_id not in indexed:
            indexed[row.company_id] = held(cells.get(row.company_id, ()))
        if fingerprint(indexed[row.company_id], [Read(field_id, year=year, all_rows=all_rows) for field_id, year, all_rows, _ in row.watched]) == row.watched:
            found.append(row)
    return found


def calculated_values(project_id: str, addon_id: str | None, load_cells: Callable[[], Mapping[str, list[Cell]]]) -> list[CalculatedValue]:
    """The current results in state `calculated` of the calculations that fill a field of this schema. `load_cells` is called only when
    there is one, so a project without calculations pays nothing."""
    rows = store.calculated_rows(project_id, addon_id)
    fields = {stored.calculation_id: calculation.field_id for calculation, stored in rows}
    return [CalculatedValue(
        stored.company_id, stored.year, fields[stored.calculation_id], stored.result["value"], stored.result["unit"], stored.calculation_id,
        stored.version, stored.case_id, stored.result["inputs"])
        for stored in current([stored for _, stored in rows if stored.result["value"] is not None], load_cells)]
