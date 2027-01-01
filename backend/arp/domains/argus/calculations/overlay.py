"""The calculated values Results, the matrix, the CSV and the data sets show (spec calculation-workbench, "Where calculated values appear").
A stored result counts only while every cell it read, and every cell of a way that was tried before, is what it was."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from arp.core.rule_formula import Read
from arp.domains.argus.calculations import store
from arp.domains.argus.calculations.model import Cell
from arp.domains.argus.calculations.solve import PICKED, fingerprint, held, picks_hold
from arp.domains.argus.calculations.tables import LOOKED_UP, Released, tables_hold


@dataclass(frozen=True)
class CalculatedValue:
    company_id: str
    year: int
    field_id: str
    value: bool | float | str
    unit: str | None
    calculation_id: str
    version: int
    case_id: str | None
    inputs: list


Alternatives = Callable[[set[str]], Mapping[str, Mapping[tuple[str, int], list[Cell]]]]  # the stored values per field and year of these companies


def current(stored: list[store.StoredResult], load_cells: Callable[[], Mapping[str, list[Cell]]], load_picked: Alternatives) -> list[store.StoredResult]:
    """The stored results whose watched cells, looked-up rows, and the values a case picked, are what they were. Every state counts: a result that is not
    current is a row the step has not replaced yet. `load_cells` is called only when there is a row, `load_picked` only when a row has a pick."""
    if not stored:
        return []
    cells, indexed, tables = load_cells(), {}, Released()
    picked = None
    found = []
    for row in stored:
        if row.company_id not in indexed:
            indexed[row.company_id] = held(cells.get(row.company_id, ()))
        seen = [w for w in row.watched if w[2] not in (PICKED, LOOKED_UP)]
        picks = [w for w in row.watched if w[2] == PICKED]
        if not tables_hold([w for w in row.watched if w[2] == LOOKED_UP], tables):
            continue
        if fingerprint(indexed[row.company_id], [Read(field_id, year=year, all_rows=all_rows) for field_id, year, all_rows, _ in seen]) != seen:
            continue
        if picks:
            picked = picked if picked is not None else load_picked({r.company_id for r in stored if any(w[2] == PICKED for w in r.watched)})
            if not picks_hold(picks, picked.get(row.company_id, {})):
                continue
        found.append(row)
    return found


def calculated_values(project_id: str, addon_id: str | None, load_cells: Callable[[], Mapping[str, list[Cell]]], load_picked: Alternatives) -> list[CalculatedValue]:
    """The current results in state `calculated` of the calculations that fill a field of this schema. `load_cells` is called only when
    there is one, so a project without calculations pays nothing."""
    rows = store.calculated_rows(project_id, addon_id)
    fields = {stored.calculation_id: calculation.field_id for calculation, stored in rows}
    return [CalculatedValue(
        stored.company_id, stored.year, fields[stored.calculation_id], stored.result["value"], stored.result["unit"], stored.calculation_id,
        stored.version, stored.case_id, stored.result["inputs"])
        for stored in current([stored for _, stored in rows if stored.result["value"] is not None], load_cells, load_picked)]
