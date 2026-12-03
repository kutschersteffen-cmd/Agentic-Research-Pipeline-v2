"""Theme catalog: the gap report of EXIOBASE sectors that no taxonomy covers (spec theme-catalog, slice 5)."""

from __future__ import annotations

from typing import NamedTuple

from arp.core.nace import exiobase_sector_codes
from arp.schemas.taxonomy import Taxonomy


class SectorGaps(NamedTuple):
    uncovered: dict[str, list[str]]  # sector -> its NACE 2 codes, sorted by sector
    covered: int
    total: int

    @property
    def lines(self) -> list[str]:
        gap_lines = [f"{sector}  NACE {', '.join(codes)}" for sector, codes in self.uncovered.items()]
        return [*gap_lines, f"covered {self.covered} of {self.total} sectors"]


def sector_gaps(taxonomies: list[Taxonomy]) -> SectorGaps:
    """A sector is covered when an activity of a taxonomy's latest version names it, with the exact table spelling, in
    `core_sectors`. `taxonomies` holds the latest version of each taxonomy."""
    named = {s for t in taxonomies for a in t.theme.activities for s in a.core_sectors}
    sectors = exiobase_sector_codes()
    uncovered = {s: sectors[s] for s in sorted(sectors) if s not in named}
    return SectorGaps(uncovered, len(sectors) - len(uncovered), len(sectors))
