"""Theme catalog: the gap report of EXIOBASE sectors that no taxonomy covers (spec theme-catalog, slice 5)."""

from __future__ import annotations

from typing import NamedTuple

from arp.core.nace import exiobase_sector_codes, sector_name
from arp.schemas.taxonomy import Taxonomy


class SectorGaps(NamedTuple):
    uncovered: dict[str, list[str]]  # sector -> its NACE 2 codes, sorted by sector
    covered: int
    total: int


def sector_gaps(taxonomies: list[Taxonomy]) -> SectorGaps:
    """A sector is covered when an activity of a taxonomy's latest version names it in `core_sectors`, ignoring the
    trailing " (NN)" the table adds to some names (`core_sectors` hold the suffix-free name). `taxonomies` holds the
    latest version of each taxonomy."""
    named = {sector_name(s) for t in taxonomies for a in t.theme.activities for s in a.core_sectors}
    sectors = exiobase_sector_codes()
    uncovered = {s: sectors[s] for s in sorted(sectors) if sector_name(s) not in named}
    return SectorGaps(uncovered, len(sectors) - len(uncovered), len(sectors))
