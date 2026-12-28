"""What power plants and grids can physically do at most: the limits the figures of a report must keep to one another. Only
limits against too much impact: a figure that looks small is the issuer's own and no reason to stop it (decided 2026-12-26).

They come from the 5th to 95th percentile of the plants built in 2024, widened by `MARGIN` because older plants and years with much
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
    most_load: float  # the part of the year at full power
    least_usd_per_kw: float | None  # building a plant: the 5th percentile of 2024
    source: str


def _words(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.IGNORECASE)


OFFSHORE = Technology("offshore wind", _words(r"offshore"), 0.50, 1520,
                      f"{IRENA}, p. 118 and 121; lowest cost: average in China, the lowest of all markets")
TECHNOLOGIES = (
    OFFSHORE,
    Technology("solar", _words(r"solar|photovolt|\bpv\b"), 0.226, 489, f"{IRENA}, p. 92 and 99"),
    Technology("onshore wind", _words(r"wind"), 0.56, 727, f"{IRENA}, p. 69 and 75"),
    Technology("hydropower", _words(r"hydro(?!gen)"), 0.67, None, f"{IRENA}, p. 150"),
)
ANY = Technology("power plants", None, 0.95, 489, "The widest limits of the technologies")
# Tonnes of CO2 a MWh avoids: Ember, Yearly Electricity Data 2024, gives 1.31 (Turkmenistan) as the highest country average.
MOST_TONNES_PER_MWH = 1.35

# kWh a year and m². German energy certificates (GEG, Anlage 10) class homes from A+, up to 30, to H, above 250. Twice that stands for
# the worst buildings, and no refurbishment saves more than a building used.
MOST_SAVED_PER_M2 = 500
# MWh a year for each EUR 1 million. European Commission, Comprehensive study of building energy renovation activities (November 2019),
# Tables 5, 8, 11 and 13, pages 23, 27, 31 and 34 of the file: primary energy saved for the money in light, medium and deep renovations
# of 27 countries, 2012 to 2016. The 95th percentile of the 158 values is 2,448; the average deep renovation of homes saves 557.
MOST_SAVED_PER_MILLION = 2448 * MARGIN


def technology_of(text: str) -> Technology:
    found = [t for t in TECHNOLOGIES if t.words and t.words.search(text)]
    if OFFSHORE in found and "onshore" not in text.lower():
        found = [OFFSHORE]
    return found[0] if len(found) == 1 else ANY


def most_hours_at_full_power(technology: Technology) -> float:
    return min(technology.most_load * MARGIN, MOST_LOAD) * HOURS


def least_cost_per_mw(technology: Technology, eur_per_usd: float | None) -> float | None:
    """EUR for each MW below which the money cannot have paid for the whole plant."""
    if not technology.least_usd_per_kw or not eur_per_usd:
        return None
    return technology.least_usd_per_kw * 1000 / MARGIN * eur_per_usd
