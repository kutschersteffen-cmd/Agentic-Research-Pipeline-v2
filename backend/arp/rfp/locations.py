"""Locations in an RFP file: `<sheet>!<cell>` in Excel, `P<n>` and `T<t>R<r>C<c>` in Word (spec, Shared definitions)."""

from __future__ import annotations

import io
import re
import zipfile
from datetime import date
from xml.etree import ElementTree

from arp.rfp.text import is_placeholder

SUFFIXES = (".xlsx", ".docx")
_CELL = re.compile(r"^([A-Z]{1,3})([1-9]\d{0,6})$")
_PARA = re.compile(r"^P(\d+)$")
_TABLE_CELL = re.compile(r"^T(\d+)R(\d+)C(\d+)$")
_MAX_ROW, _MAX_COL = 1_048_576, 16_384


def _bounds(ref: str) -> tuple[int, int, int, int]:
    """(first column, first row, last column, last row) of `A1:C3` (or `A1`)."""
    from openpyxl.utils.cell import range_boundaries

    return range_boundaries(ref)


def split_cell(location: str) -> tuple[str, str] | None:
    """(sheet, coordinate) for a well-formed Excel location, else None. The sheet is not checked."""
    from openpyxl.utils import column_index_from_string

    sheet, _, coord = location.rpartition("!")
    m = _CELL.match(coord)
    if not sheet or not m or int(m.group(2)) > _MAX_ROW or column_index_from_string(m.group(1)) > _MAX_COL:
        return None
    return sheet, coord


def paragraph_index(location: str) -> int | None:
    m = _PARA.match(location)
    return int(m.group(1)) if m else None


def table_cell_index(location: str) -> tuple[int, int, int] | None:
    m = _TABLE_CELL.match(location)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def docx_cell(doc, location: str):
    """The top-level table cell at `T<t>R<r>C<c>`, or None when it does not exist."""
    idx = table_cell_index(location)
    if idx is None:
        return None
    t, r, c = idx
    if t >= len(doc.tables) or r >= len(rows := doc.tables[t].rows) or c >= len(cells := rows[r].cells):
        return None
    return cells[c]


class Layout:
    """Every location of a file with its text, in file order. `text(location)` is None when the location does not
    exist; an Excel cell that exists but is empty reads as ""."""

    def __init__(self, data: bytes, suffix: str) -> None:
        self.suffix = suffix.lower()
        self._data = data
        self._merged: set[str] | dict | None = None  # Word: places sharing a cell, filled below; Excel: merged ranges, on first use
        self._table_cols: dict[int, int] = {}
        self._used: dict[str, tuple[int, int]] = {}
        if self.suffix == ".xlsx":
            from openpyxl import load_workbook

            wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
            self.sheets = list(wb.sheetnames)
            self.items = [
                (f"{name}!{cell.coordinate}", str(cell.value))
                for name in wb.sheetnames
                for row in wb[name].iter_rows()
                for cell in row
                if getattr(cell, "value", None) is not None and str(cell.value).strip()
            ]
        elif self.suffix == ".docx":
            from docx import Document
            from docx.oxml.ns import qn

            doc = Document(io.BytesIO(data))
            self.items = []
            self._merged, cell_places = set(), {}  # places of one cell element (kept alive here): a merged cell has several
            p = t = 0
            for child in doc.element.body.iterchildren():
                if child.tag == qn("w:p"):
                    self.items.append((f"P{p}", doc.paragraphs[p].text))
                    p += 1
                elif child.tag == qn("w:tbl"):
                    for r, row in enumerate(doc.tables[t].rows):
                        self.items += [(f"T{t}R{r}C{c}", cell.text) for c, cell in enumerate(row.cells)]
                        for c, cell in enumerate(row.cells):
                            cell_places.setdefault(cell._tc, []).append(f"T{t}R{r}C{c}")
                        self._table_cols[t] = max(self._table_cols.get(t, 0), len(row.cells))
                    t += 1
            for places in cell_places.values():
                if len(places) > 1:
                    self._merged.update(places)
        else:
            raise ValueError(f"Unsupported file type {suffix!r}: use .xlsx or .docx")
        self._text = dict(self.items)
        self.order = {loc: i for i, (loc, _) in enumerate(self.items)}

    def text(self, location: str) -> str | None:
        if self.suffix == ".xlsx":
            cell = split_cell(location)
            if cell is None or cell[0] not in self.sheets:
                return None
            return self._text.get(location, "")
        return self._text.get(location)

    # --- where an answer certainly goes (spec fast-rfp-and-reports, slice 1) ---------------------------------------

    def _merged_ranges(self) -> dict[str, list[tuple[int, int, int, int]]]:
        """Excel: per sheet the merged ranges as (first column, first row, last column, last row), read from the sheet XML
        without loading the workbook (a small file can merge millions of cells)."""
        if self._merged is None:
            self._merged = {}
            with zipfile.ZipFile(io.BytesIO(self._data)) as z:
                book = ElementTree.fromstring(z.read("xl/workbook.xml"))
                rels = {r.get("Id"): r.get("Target") for r in ElementTree.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
                for sheet in book.iterfind(".//{*}sheet"):
                    target = rels.get(sheet.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"), "")
                    path = target.lstrip("/") if target.startswith("/") else f"xl/{target}"
                    ranges = self._merged.setdefault(sheet.get("name"), [])
                    with z.open(path) as xml:
                        for _, el in ElementTree.iterparse(xml):
                            if el.tag.endswith("}mergeCell"):
                                ranges.append(_bounds(el.get("ref", "")))
                            el.clear()
        return self._merged

    def _is_merged(self, location: str) -> bool:
        """Whether a cell lies in a merged range (Excel) or shares its cell with another place (Word)."""
        if self.suffix == ".docx":
            return location in self._merged
        sheet, _, coord = location.rpartition("!")
        m = _CELL.match(coord)
        if not m:
            return False
        from openpyxl.utils import column_index_from_string

        col, row = column_index_from_string(m.group(1)), int(m.group(2))
        return any(c1 <= col <= c2 and r1 <= row <= r2 for c1, r1, c2, r2 in self._merged_ranges().get(sheet, ()))

    def _empty(self, location: str) -> bool:
        return not (self.text(location) or "").strip()

    def certain_answer_place(self, location: str) -> str | None:
        """Where the answer to the question at `location` goes, when that is certain, else None (left to the model).
        A Word paragraph: its own place. A table cell or an Excel cell: the cell to the right, else the cell below, when
        it holds a placeholder such as `[Response]`; else the cell to the right when it is empty and the only empty cell
        of its row (in a sheet with one used column: the next column). Merged cells are never certain."""
        if paragraph_index(location) is not None:
            return location
        grid = self._neighbours(location)
        if grid is None:
            return None
        right, below, row_cells, left, above = grid
        if any(self._is_merged(c) for c in (location, right, left, above, below) if c):
            return None
        for place in (right, below):
            text = self.text(place) if place else None
            if text and text.strip() and is_placeholder(text):
                return place
        if right and self._empty(right) and [c for c in row_cells if self._empty(c)] == [right]:
            return right
        return None

    def _used_columns(self, sheet: str) -> tuple[int, int]:
        """First and last column of the sheet that hold text; a sheet with one used column counts the next one too."""
        if sheet not in self._used:
            from openpyxl.utils import column_index_from_string

            cols = [column_index_from_string(_CELL.match(loc.rpartition("!")[2]).group(1))
                    for loc, _ in self.items if loc.rpartition("!")[0] == sheet]
            self._used[sheet] = (min(cols), max(cols) + (min(cols) == max(cols)))
        return self._used[sheet]

    def _neighbours(self, location: str):
        """(right, below, the row's cells within the used columns, left, above) of a cell; a neighbour is None when the
        cell has none."""
        if self.suffix == ".docx":
            idx = table_cell_index(location)
            if idx is None:
                return None
            t, r, c = idx

            def cell(row: int, col: int) -> str | None:
                return f"T{t}R{row}C{col}" if f"T{t}R{row}C{col}" in self._text else None

            return (cell(r, c + 1), cell(r + 1, c), [x for i in range(self._table_cols[t]) if (x := cell(r, i))],
                    cell(r, c - 1), cell(r - 1, c))
        from openpyxl.utils import column_index_from_string, get_column_letter

        split = split_cell(location)
        if split is None:
            return None
        sheet, coord = split
        m = _CELL.match(coord)
        col, row = column_index_from_string(m.group(1)), int(m.group(2))
        first, last = self._used_columns(sheet)

        def at(c: int, r: int) -> str | None:
            return f"{sheet}!{get_column_letter(c)}{r}" if 1 <= c <= _MAX_COL and 1 <= r <= _MAX_ROW else None

        return at(col + 1, row), at(col, row + 1), [at(c, row) for c in range(first, last + 1)], at(col - 1, row), at(col, row - 1)


def document_date(data: bytes) -> date | None:
    """The file's core property `modified`, else `created`, else None."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            root = ElementTree.fromstring(z.read("docProps/core.xml"))
    except (KeyError, zipfile.BadZipFile, ElementTree.ParseError):
        return None
    for name in ("modified", "created"):
        node = root.find(f"{{http://purl.org/dc/terms/}}{name}")
        if node is not None and node.text:
            try:
                return date.fromisoformat(node.text.strip()[:10])
            except ValueError:
                continue
    return None
