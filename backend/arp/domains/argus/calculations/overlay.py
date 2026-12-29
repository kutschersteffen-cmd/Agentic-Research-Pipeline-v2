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


def calculated_values(project_id: str, addon_id: str | None, load_cells: Callable[[], Mapping[str, list[Cell]]]) -> list[CalculatedValue]:
    """The current results in state `calculated` of the calculations that fill a field of this schema. `load_cells` is called only when
    there is one, so a project without calculations pays nothing."""
    rows = store.calculated_rows(project_id, addon_id)
    if not rows:
        return []
    cells, indexed = load_cells(), {}
    found = []
    for calculation, stored in rows:
        if stored.company_id not in indexed:
            indexed[stored.company_id] = held(cells.get(stored.company_id, ()))
        reads = [Read(field_id, year=year, all_rows=all_rows) for field_id, year, all_rows, _ in stored.watched]
        if fingerprint(indexed[stored.company_id], reads) == stored.watched and stored.result["value"] is not None:
            found.append(CalculatedValue(
                stored.company_id, stored.year, calculation.field_id, stored.result["value"], stored.result["unit"], stored.calculation_id,
                stored.version, stored.case_id))
    return found
