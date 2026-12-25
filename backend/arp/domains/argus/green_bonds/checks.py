"""Whether the figures of a report fit together. A doubt excludes nothing: it says that a person should look at the page again,
most often because a unit was read a thousand times too large or too small."""

from __future__ import annotations

from collections import defaultdict

from arp.domains.argus.green_bonds.model import Figure, Pool

MILLION = 1e6
HOURS = 8760
TONNES_PER_MWH = (0.05, 1.35)  # from a grid that is almost clean to one that burns only coal
FULL_LOAD = (0.05, 0.95)  # the part of the year a plant runs at full power
LEAST_PER_MILLION = 0.05  # tonnes a year; the lowest of the figures checked by hand, 0.09, lies above it


def tonnes_per_million(figure: Figure, eur_per_unit: dict[str, float]) -> float | None:
    """Tonnes for each EUR 1 million behind the figure; without an amount of its own, the whole one it relates to."""
    amount = figure.allocated_amount or figure.reference_amount
    rate = eur_per_unit.get(figure.reference_currency or "")
    if not amount or not rate or figure.value is None:
        return None
    return figure.value * (figure.financing_share or 1) / (amount * rate) * MILLION


def doubts(pool: Pool, eur_per_unit: dict[str, float]) -> dict[str, str]:
    """Figure ref -> what does not fit."""
    found = {}
    for own in _same_projects(pool):
        co2, energy, power = (own.get(name) for name in ("ghg_avoided", "re_generation", "re_capacity"))
        if co2 and energy and (why := _tonnes_for_energy(co2, energy)):
            found[co2.ref] = found[energy.ref] = why
        if energy and power and _same_part(energy, power) and not _within((load := energy.value / (power.value * HOURS)), FULL_LOAD):
            found[energy.ref] = found[power.ref] = f"The plants would run at {load:.1%} of full power; {FULL_LOAD[0]:.0%} to {FULL_LOAD[1]:.0%} is usual"
    for f in pool.figures:
        least = tonnes_per_million(f, eur_per_unit) if f.field == "ghg_avoided" and f.value else None
        if least is not None and least < LEAST_PER_MILLION:
            found.setdefault(f.ref, f"Less than {LEAST_PER_MILLION} t per EUR 1 million")
    return found


def _same_projects(pool: Pool) -> list[dict[str, Figure]]:
    """Field -> figure, for each group of projects and year the report names; a field named twice for it is left aside."""
    groups: dict[tuple, dict[str, list[Figure]]] = defaultdict(lambda: defaultdict(list))
    for f in pool.figures:
        if f.value and not f.left_out:
            groups[(f.label or "").lower(), f.year][f.field].append(f)
    return [{field: figures[0] for field, figures in g.items() if len(figures) == 1} for g in groups.values()]


def _tonnes_for_energy(co2: Figure, energy: Figure) -> str | None:
    ratio = co2.value / energy.value
    least = TONNES_PER_MWH[0] if _same_part(co2, energy) else 0  # the financed part of the CO2 beside the energy of whole plants
    if _within(ratio, (least, TONNES_PER_MWH[1])):
        return None
    return f"{ratio:.2g} t of CO2 for each MWh; {TONNES_PER_MWH[0]} to {TONNES_PER_MWH[1]} is usual"


def _same_part(a: Figure, b: Figure) -> bool:
    return a.whole_project == b.whole_project


def _within(value: float, limits: tuple[float, float]) -> bool:
    return limits[0] <= value <= limits[1]
