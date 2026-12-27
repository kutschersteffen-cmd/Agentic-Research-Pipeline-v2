"""Published factors for the conservative estimate, in grams CO2e per kWh. Each constant names its source.

Read from the sources on 2026-12-27; the ones that age are the two electricity columns."""

from __future__ import annotations

# Country -> (combined margin for wind and solar, average of all power generated).
# Combined margin: EIB Project Carbon Footprint Methodologies v11.4 (March 2026), Table A1.3, from the IFI dataset v3.2.
# Average: Ember, Yearly Electricity Data, year 2025 (CC BY 4.0).
ELECTRICITY: dict[str, tuple[float, float]] = {
    "AT": (194, 117),
    "AU": (663, 518),
    "BE": (204, 151),
    "BG": (755, 275),
    "BR": (234, 109),
    "CA": (312, 192),
    "CH": (38, 39),
    "CL": (499, 291),
    "CZ": (736, 401),
    "DE": (523, 334),
    "DK": (284, 112),
    "EE": (895, 319),
    "ES": (329, 154),
    "FI": (209, 59),
    "FR": (124, 41),
    "GB": (320, 218),
    "GR": (447, 325),
    "HR": (247, 159),
    "HU": (257, 162),
    "IE": (309, 261),
    "IN": (822, 666),
    "IT": (343, 285),
    "JP": (448, 474),
    "LT": (170, 138),
    "LV": (194, 135),
    "MX": (467, 481),
    "NL": (280, 254),
    "NO": (36, 28),
    "PL": (717, 591),
    "PT": (329, 128),
    "RO": (414, 259),
    "SE": (52, 36),
    "SI": (494, 183),
    "SK": (269, 95),
    "US": (352, 384),
}

# For a place the report does not name: Nordic Public Sector Issuers, Position Paper 2024, p. 25 (EU, United Kingdom, Norway).
UNKNOWN_PLACE = 191.0

# Life-cycle emissions of the plant itself, median: IPCC AR5 WG III, Annex III, Table A.III.2. The highest one named in a label counts.
# Plants that burn waste carry the value of dedicated biomass: the source has none for them, and part of waste is fossil.
LIFE_CYCLE: dict[str, float] = {
    "solar": 48, "photovoltaic": 48, "pv": 48, "wind": 11, "offshore": 12, "hydro": 24, "geothermal": 38, "biomass": 230, "bioenergy": 230, "waste": 230,
}
LIFE_CYCLE_UNKNOWN = 48.0  # solar, the highest of the technologies without a fuel

# Heat from natural gas, the cleanest common heating fuel: 56.1 t CO2 per TJ, IPCC 2006 Guidelines, Volume 2, Table 1.4.
SAVED_HEAT = 202.0
