"""Whether the figures of a report fit together. A doubt excludes nothing by itself: it says what does not fit and which other reading
would, so that a second look searches the report for exactly that, and a person decides what the report leaves open."""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Iterator

from arp.domains.argus.green_bonds.frame import (
    HOURS,
    MOST_SAVED_PER_M2,
    TONNES_PER_MWH,
    TONNES_PER_MWH_SAVED,
    cost_per_mw,
    hours_at_full_power,
    technology_of,
)
from arp.domains.argus.green_bonds.model import Figure, Pool, Rules
from arp.domains.argus.green_bonds.money import money_doubts
from arp.extraction.second_look import OpenPoint

MILLION = 1e6
LEAST_PER_MILLION = 0.05  # tonnes a year; the lowest of the figures checked by hand, 0.09, lies above it
LIFETIME = (2, 60)  # years a figure for several years can cover
_BUILDINGS = re.compile(r"building|housing|residential|office|homes?\b|real estate|mortgage", re.I)
PROMISED_SHARE = "promised_share"  # field of a statement: the framework or its review says that only the financed part is reported
SLIP = 1000  # a unit read wrong: kWh for MWh, kt for t

Own = dict[str, Figure]  # field -> the figure of one group of projects and year
Misfit = tuple[tuple[Figure, ...], str]


def tonnes_per_million(figure: Figure, eur_per_unit: dict[str, float]) -> float | None:
    """Tonnes for each EUR 1 million behind the figure; without an amount of its own, the whole one it relates to."""
    amount = figure.allocated_amount or figure.reference_amount
    rate = eur_per_unit.get(figure.reference_currency or "")
    if not amount or not rate or figure.value is None:
        return None
    return figure.value * (figure.financing_share or 1) / (amount * rate) * MILLION


def highest_believed(figure: Figure, rules: Rules) -> float:
    """Tonnes a year for each EUR 1 million above which the figure is not believed."""
    buildings = _BUILDINGS.search(f"{figure.category or ''} {figure.label or ''}")
    return rules.highest_avoided_per_million_buildings if buildings else rules.highest_avoided_per_million


def doubts(pool: Pool, eur_per_unit: dict[str, float]) -> dict[str, str]:
    """Figure ref -> what does not fit."""
    found: dict[str, str] = {}
    for own in _same_projects(pool):
        for figures, why in _misfits(own, eur_per_unit):
            for f in figures:
                found.setdefault(f.ref, why)
    for f, why in money_doubts(pool, eur_per_unit):
        found.setdefault(f.ref, why)
    for f in pool.figures:
        least = tonnes_per_million(f, eur_per_unit) if f.field == "ghg_avoided" and f.value else None
        if least is not None and least < LEAST_PER_MILLION:
            found.setdefault(f.ref, f"Less than {LEAST_PER_MILLION} t per EUR 1 million")
    for f, why in _against_the_framework(pool):
        found.setdefault(f.ref, why)
    return found


def _against_the_framework(pool: Pool) -> Iterator[tuple[Figure, str]]:
    """What the framework says is only a plan: it never decides what a figure stands for, it only sends a person to look."""
    promise = next((f for f in pool.figures if f.field == PROMISED_SHARE), None)
    if promise:
        for f in pool.figures:
            if f.value and f.whole_project and not f.financing_share:
                yield f, f"{promise.label} (page {promise.page}) promises only the financed share; the report gives the whole project"


def open_points(pool: Pool, eur_per_unit: dict[str, float]) -> dict[str, list[OpenPoint]]:
    """Figure ref -> the other readings of this one figure with which its group would fit."""
    found: dict[str, list[OpenPoint]] = {}
    for own in _same_projects(pool):
        for figures, why in _misfits(own, eur_per_unit):
            for f in figures:
                fitting = [s for s, other in _other_readings(f, why) if not list(_misfits({**own, f.field: other}, eur_per_unit))]
                if fitting:
                    found.setdefault(f.ref, fitting)
    return found


def _other_readings(f: Figure, why: str) -> Iterator[tuple[OpenPoint, Figure]]:
    if f.field != "re_capacity" and f.yearly is not False:
        yield OpenPoint("span", "total", why), f.model_copy(update={"yearly": False})
    if f.whole_project is not True:
        yield OpenPoint("share", "whole_project", why), f.model_copy(update={"whole_project": True})
    for suspected, factor in ((f"{SLIP:,} times larger", SLIP), (f"{SLIP:,} times smaller", 1 / SLIP)):
        yield OpenPoint("unit", suspected, why), f.model_copy(update={"value": f.value * factor})


def _same_projects(pool: Pool) -> list[Own]:
    """The figures of each group of projects and year the report names; a field named twice for it is left aside."""
    groups: dict[tuple, dict[str, list[Figure]]] = defaultdict(lambda: defaultdict(list))
    for f in pool.figures:
        if f.value and not f.left_out:
            groups[(f.label or "").lower(), f.year][f.field].append(f)
    return [{field: figures[0] for field, figures in g.items() if len(figures) == 1} for g in groups.values()]


def _misfits(own: Own, eur_per_unit: dict[str, float]) -> Iterator[Misfit]:
    co2, energy, power, saved, area = (own.get(name) for name in ("ghg_avoided", "re_generation", "re_capacity", "energy_savings", "certified_area_m2"))
    if co2 and (of := energy or saved):
        limits = TONNES_PER_MWH if energy else TONNES_PER_MWH_SAVED
        if not _fits(co2, of, limits):
            yield (co2, of), f"{co2.value / of.value:.2g} t of CO2 for each MWh; {limits[0]} to {limits[1]} is usual"
    if saved and area and saved.value * 1000 / area.value > MOST_SAVED_PER_M2:
        yield (saved, area), f"{saved.value * 1000 / area.value:,.0f} kWh saved for each m²; not even the worst buildings use more than {MOST_SAVED_PER_M2}"
    if power:
        yield from _plant_misfits(power, energy, eur_per_unit)
    if energy and (bought := _energy_for_the_money(energy, eur_per_unit)):
        least, most = bought
        if energy.value > most and energy.whole_project is False and energy.yearly is not False:
            yield (energy,), f"New {technology_of(energy.label or '').name} for this money can generate at most {most:,.0f} MWh a year"
        elif energy.value < least:
            yield (energy,), f"New {technology_of(energy.label or '').name} for this money generates at least {least:,.0f} MWh a year"


def _plant_misfits(power: Figure, energy: Figure | None, eur_per_unit: dict[str, float]) -> Iterator[Misfit]:
    technology = technology_of(power.label or "")
    hours = hours_at_full_power(technology)
    if energy and not _fits(energy, power, hours):
        usual = f"{hours[0] / HOURS:.0%} to {hours[1] / HOURS:.0%} is usual for {technology.name}"
        yield (energy, power), f"The plants would run at {energy.value / (power.value * HOURS):.1%} of full power; {usual}"
    cost, rate = cost_per_mw(technology, eur_per_unit.get("USD")), eur_per_unit.get(power.reference_currency or "")
    if cost and rate and power.allocated_amount:
        paid = power.allocated_amount * rate / power.value
        if (paid < cost[0] and power.whole_project is False) or paid > cost[1]:
            yield (power,), f"EUR {paid / MILLION:,.2f} million for each MW; building {technology.name} costs {cost[0] / MILLION:.2f} to {cost[1] / MILLION:.2f}"


def _energy_for_the_money(energy: Figure, eur_per_unit: dict[str, float]) -> tuple[float, float] | None:
    """MWh a year of the plants the amount can pay for: the dearest at the worst place, and the cheapest at the best."""
    technology, rate = technology_of(energy.label or ""), eur_per_unit.get(energy.reference_currency or "")
    cost, (low, high) = cost_per_mw(technology, eur_per_unit.get("USD")), hours_at_full_power(technology)
    if not cost or not rate or not energy.allocated_amount:
        return None
    paid = energy.allocated_amount * rate
    return paid / cost[1] * low, paid / cost[0] * high


def _fits(a: Figure, b: Figure, usual: tuple[float, float]) -> bool:
    """Whether a / b lies in the usual range, given what each figure stands for: one year or several, whole plants or a financed part."""
    low, high = usual
    if (a.yearly is False) != (several := b.yearly is False and b.field != "re_capacity"):
        low, high = (low / LIFETIME[1], high / LIFETIME[0]) if several else (low * LIFETIME[0], high * LIFETIME[1])
    if a.whole_project != b.whole_project:
        low, high = low if a.whole_project and not a.financing_share else 0, high if b.whole_project else math.inf
    return low <= a.value / b.value <= high
