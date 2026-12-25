"""A dated list as a sheet with one row per bond. Files are untrusted; every wrong cell is named with its row."""

from __future__ import annotations

import re
from collections import defaultdict
from statistics import median

from pydantic import BaseModel, ValidationError

from arp.domains.argus.green_bonds.package import BondEntry, PositionEntry
from arp.domains.argus.projects.store import Invalid

NEEDED = ("isin", "name", "issuer", "currency", "nominal", "market_value_eur")
OPTIONAL = ("price", "coupon_pct", "maturity", "issue_size", "issue_year", "green_label")
_NUMBERS = ("nominal", "market_value_eur", "price", "coupon_pct", "issue_size", "issue_year")
_MOST_ERRORS = 5
# "1,250,000.5" is a number; "1,5" stays as it is and is refused, since it could mean 1.5 or 15
_THOUSANDS = re.compile(r"-?\d{1,3}(,\d{3})+(\.\d+)?")


class ListFile(BaseModel):
    bonds: list[BondEntry]
    positions: list[PositionEntry]


def _header(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_").removesuffix("_pct").replace("coupon", "coupon_pct")


def _cells(row: dict) -> dict:
    cells = {name: value for header, value in row.items() if (name := _header(header)) in NEEDED + OPTIONAL and value not in (None, "")}
    for name in _NUMBERS:
        if isinstance(cells.get(name), str):
            text = cells[name].replace(" ", "")
            cells[name] = text.replace(",", "") if _THOUSANDS.fullmatch(text) else text
    if "maturity" in cells:
        cells["maturity"] = str(cells["maturity"])[:10]
    return cells


def _problem(error: ValidationError) -> str:
    first = error.errors()[0]
    return f"{'.'.join(str(p) for p in first['loc'])}: {first['msg'].removeprefix('Value error, ')}"


def read_list(sheet: list[tuple[int, dict]]) -> ListFile:
    """The bonds and positions of a sheet, given as (row number, cells by header), or an `Invalid` that names the wrong rows."""
    rows = [(n, _cells(row)) for n, row in sheet]
    if not rows:
        raise Invalid("The file has no rows.")
    missing = [name for name in NEEDED if all(name not in cells for _, cells in rows)]
    if missing:
        raise Invalid(f"The file has no column {', '.join(missing)}.")
    bonds, positions, problems = [], [], []
    for n, cells in rows:
        try:
            positions.append(PositionEntry(**{k: v for k, v in cells.items() if k in PositionEntry.model_fields}))
            bonds.append(BondEntry(**{k: v for k, v in cells.items() if k in BondEntry.model_fields}))
        except ValidationError as error:
            problems.append(f"Row {n}, {_problem(error)}")
    if problems:
        more = len(problems) - _MOST_ERRORS
        raise Invalid("; ".join(problems[:_MOST_ERRORS]) + (f"; and {more} more rows" if more > 0 else ""))
    return ListFile(bonds=bonds, positions=positions)


def rates_from_prices(file: ListFile) -> dict[str, float]:
    """Currency -> euros per unit, from market value, nominal and price of the bonds in it. Accrued interest is not in a
    fund report's market value, so the middle of all bonds of a currency is the day's rate."""
    found: dict[str, list[float]] = defaultdict(list)
    for bond, position in zip(file.bonds, file.positions, strict=True):
        if bond.currency != "EUR" and position.price:
            found[bond.currency].append(position.market_value_eur / (position.nominal * position.price / 100))
    return {currency: median(rates) for currency, rates in found.items()}
