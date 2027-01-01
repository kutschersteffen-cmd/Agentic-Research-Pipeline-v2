"""Pure GICS CSV reference and company-code loaders, and the GICS name of a stored sector."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

GICS_SECTORS = (
    "Communication Services", "Consumer Discretionary", "Consumer Staples", "Energy", "Financials", "Health Care",
    "Industrials", "Information Technology", "Materials", "Real Estate", "Utilities",
)

# The classification of the older company list names some GICS sectors differently from the rest.
_SECTOR_ALIASES = {"tech": "Information Technology", "technology": "Information Technology",
                   "telecommunications": "Communication Services", "unknown": "Unclassified"}


def sector_name(sector: str | None) -> str:
    """The GICS name of a stored sector; `Unclassified` when there is none."""
    return _SECTOR_ALIASES.get((sector or "").lower(), sector) or "Unclassified"


@dataclass
class GicsReferenceEntry:
    code: str
    label: str
    level: str


def load_gics_reference(path: Path) -> list[GicsReferenceEntry]:
    entries: list[GicsReferenceEntry] = []
    with path.open(newline="") as f:
        for row in csv.DictReader(f):
            entries.append(
                GicsReferenceEntry(
                    code=row["code"].strip(),
                    label=row["label"].strip(),
                    level=row.get("level", "").strip(),
                )
            )
    return entries


def load_company_gics(path: Path) -> dict[str, str]:
    """company_id -> GICS code, from a user-supplied CSV (company_id,gics_code)."""
    with path.open(newline="") as f:
        return {row["company_id"].strip(): row["gics_code"].strip() for row in csv.DictReader(f)}
