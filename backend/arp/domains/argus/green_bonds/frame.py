"""What power plants and grids can physically do: the range each figure of a report must stand in to the others.

Ranges are the 5th to 95th percentile of the plants built in 2024, widened by `MARGIN` because older plants and years with little
wind or sun lie outside. They stop a figure for a second look; no figure is ever replaced by a calculated one."""

from __future__ import annotations

import re
from dataclasses import dataclass

IRENA = "IRENA, Renewable Power Generation Costs in 2024 (2025)"
MARGIN = 1.5
HOURS = 8760
MOST_LOAD = 0.95  # no plant runs without a stop


@dataclass(frozen=True)
class Technology:
    name: str
    words: re.Pattern | None
    load: tuple[float, float]  # the part of the year at full power
    usd_per_kw: tuple[float, float] | None  # building a plant: the 5th percentile of 2024, and the average of 2010, when it was dearest
    source: str


def _words(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.IGNORECASE)


OFFSHORE = Technology("offshore wind", _words(r"offshore"), (0.33, 0.50), (1520, 5518),
                      f"{IRENA}, p. 118 and 121; lowest cost: average in China, the lowest of all markets")
TECHNOLOGIES = (
    OFFSHORE,
    Technology("solar", _words(r"solar|photovolt|\bpv\b"), (0.115, 0.226), (489, 5315), f"{IRENA}, p. 92 and 99; 2010: 691 in 2024 is 87 % less"),
    Technology("onshore wind", _words(r"wind"), (0.24, 0.56), (727, 2324), f"{IRENA}, p. 69 and 75"),
    Technology("hydropower", _words(r"hydro(?!gen)"), (0.32, 0.67), None, f"{IRENA}, p. 150"),
)
ANY = Technology("power plants", None, (0.075, 0.95), (489, 5923), f"The widest range of the technologies; dearest: small hydropower in 2016, {IRENA}, p. 146")
# Tonnes of CO2 a MWh avoids: Ember, Yearly Electricity Data 2024, gives 0.02 (Ethiopia) to 1.31 (Turkmenistan) as country averages;
# the lower end stands above the cleanest grids, where a saving is rarely claimed and a unit read wrong is more likely.
TONNES_PER_MWH = (0.05, 1.35)
TONNES_PER_MWH_SAVED = (0.02, 1.35)  # heat saved in buildings on district heating or heat pumps avoids less

# kWh a year and m². German energy certificates (GEG, Anlage 10) class homes from A+, up to 30, to H, above 250. Twice that stands for
# the worst buildings, and no refurbishment saves more than a building used.
MOST_SAVED_PER_M2 = 500


def technology_of(text: str) -> Technology:
    found = [t for t in TECHNOLOGIES if t.words and t.words.search(text)]
    if OFFSHORE in found and "onshore" not in text.lower():
        found = [OFFSHORE]
    return found[0] if len(found) == 1 else ANY


def hours_at_full_power(technology: Technology) -> tuple[float, float]:
    low, high = technology.load
    return low / MARGIN * HOURS, min(high * MARGIN, MOST_LOAD) * HOURS


def cost_per_mw(technology: Technology, eur_per_usd: float | None) -> tuple[float, float] | None:
    """EUR for each MW: below the first the money cannot have paid for the whole plant, above the second it paid for more than plants."""
    if not technology.usd_per_kw or not eur_per_usd:
        return None
    least, most = technology.usd_per_kw
    return least * 1000 / MARGIN * eur_per_usd, most * 1000 * MARGIN * eur_per_usd
