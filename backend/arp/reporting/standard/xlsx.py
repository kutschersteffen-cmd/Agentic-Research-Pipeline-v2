"""The Excel file of a standard report (spec fast-rfp-and-reports, slice 3): one sheet, plain tables, numbers stored as
numbers. `cells` is the one place that says which value stands in which cell; the writer and the release check use it."""

from __future__ import annotations

import io
from dataclasses import dataclass

from openpyxl import Workbook
from openpyxl.cell.cell import ERROR_CODES
from openpyxl.styles import Font

from arp.reporting.standard.blocks import blocks, clean, grid, shown
from arp.reporting.standard.content import Cell, Num, ReportContent, excel_format

SHEET = "Report"
MAX_WIDTH = 60


@dataclass(frozen=True)
class Slot:
    row: int
    col: int
    value: str | float  # what the cell holds: text, or the raw value of a number
    num: Num | None = None
    bold: bool = False


def _slot(row: int, col: int, cell: Cell | str, bold: bool = False) -> Slot:
    if isinstance(cell, Num):
        return Slot(row, col, cell.value, cell, bold)
    return Slot(row, col, clean(shown(cell)), None, bold)


def cells(content: ReportContent) -> list[Slot]:
    """Every cell of the sheet, top down: a block starts after one empty row."""
    out: list[Slot] = []
    row = 1
    for block in blocks(content):
        if block.kind == "table":
            for r, values in enumerate(grid(block.table)):
                out += [_slot(row + r, c + 1, v, bold=r == 0) for c, v in enumerate(values)]
            row += len(block.table.rows) + 2
        else:
            out.append(Slot(row, 1, clean(block.text), None, block.kind in ("title", "heading", "part")))
            row += 1
    return out


def _write(ws, slot: Slot) -> None:
    cell = ws.cell(row=slot.row, column=slot.col, value=slot.value)
    if isinstance(slot.value, str) and (slot.value.startswith("=") or slot.value in ERROR_CODES):
        cell.data_type = "s"  # text that looks like a formula or an Excel error (#N/A) stays text
    if slot.num is not None:
        cell.number_format = excel_format(slot.num)
    if slot.bold:
        cell.font = Font(bold=True)


def render(content: ReportContent) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    width: dict[int, int] = {}
    for slot in cells(content):
        _write(ws, slot)
        if slot.col > 1 or isinstance(slot.value, str) and len(slot.value) < MAX_WIDTH:
            width[slot.col] = max(width.get(slot.col, 8), min(len(str(slot.value)) + 2, MAX_WIDTH))
    for col, w in width.items():
        ws.column_dimensions[ws.cell(row=1, column=col).column_letter].width = w
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()

