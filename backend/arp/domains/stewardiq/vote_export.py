"""The vote lines as a CSV or Excel file with readable column names and values (spec voting-dashboards, slice F)."""

from __future__ import annotations

import csv
import io
from typing import Any

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font

from arp.core.csv_safe import csv_text
from arp.domains.stewardiq.vote_labels import GUIDELINES
from arp.domains.stewardiq.vote_names import category_name, country_name, vote_name

HEADER = (
    "Meeting date", "Company", "ISIN", "Country", "Item no.", "Item", "Category", "Proposed by", "Management", "Our vote",
    "Against management", "Published reason", "Guideline", "Our guideline expects",
)  # fmt: skip
_WIDTHS = (13, 32, 15, 18, 9, 60, 24, 13, 13, 12, 13, 70, 40, 60)  # characters


def _guideline_name(guideline: dict[str, Any]) -> str:
    return GUIDELINES[guideline["id"]][0] + ("" if guideline["section"] else " (derived)")


def _values(line: dict[str, Any]) -> tuple[object, ...]:
    return (
        line["meeting_date"], line["company"], line["isin"], country_name(line["country"]), line["item_number"], line["description"],
        "; ".join(category_name(c) for c in line["categories"]), "Shareholder" if line["proponent"] == "shareholder" else "Management",
        vote_name(line["management_recommendation"]), vote_name(line["vote"]), "Yes" if line["against_management"] else "No",
        line["rationale"], "; ".join(_guideline_name(g) for g in line["guidelines"]), "; ".join(g["expects"] for g in line["guidelines"]),
    )  # fmt: skip


def _cell(value: object) -> str:
    """Text a spreadsheet cannot read as a formula and an Excel file accepts."""
    return "" if value is None else csv_text(ILLEGAL_CHARACTERS_RE.sub("", str(value)))


def rows(lines: list[dict[str, Any]]) -> list[list[str]]:
    return [[_cell(v) for v in _values(line)] for line in lines]


def to_csv(rows: list[list[str]]) -> bytes:
    """With a byte order mark, so that Excel reads the umlauts."""
    out = io.StringIO()
    csv.writer(out).writerows([HEADER, *rows])
    return out.getvalue().encode("utf-8-sig")


def to_xlsx(rows: list[list[str]]) -> bytes:
    book = Workbook(write_only=True)
    sheet = book.create_sheet("Votes")
    for letter, width in zip("ABCDEFGHIJKLMN", _WIDTHS, strict=True):
        sheet.column_dimensions[letter].width = width
    sheet.freeze_panes = "A2"
    header = [WriteOnlyCell(sheet, value=name) for name in HEADER]
    for cell in header:
        cell.font = Font(bold=True)
    sheet.append(header)
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
