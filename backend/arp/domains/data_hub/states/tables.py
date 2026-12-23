"""Lists of the Data Hub as CSV."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Mapping

from arp.core.csv_safe import csv_row


def table_csv(rows: Iterable[Mapping], columns: Iterable[str]) -> str:
    """A list within a cell reads `a, b`."""
    columns, out = list(columns), io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(columns)
    for row in rows:
        cells = (row.get(column) for column in columns)
        writer.writerow(csv_row(", ".join(map(str, cell)) if isinstance(cell, list) else cell for cell in cells))
    return out.getvalue()
