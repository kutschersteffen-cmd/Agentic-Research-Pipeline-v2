"""The environmental goal each use of proceeds serves, and the figures a report gives for other goals than CO2 (rule 16).

The goals are the six of the EU taxonomy. What the report says decides: a figure of the field `main_goal` names the goal of
one category of uses, with page and quote. Where the report says nothing, ICMA's own mapping decides, which ICMA calls
indicative. A category it does not map has no goal; ARP does not guess one."""

from __future__ import annotations

from collections import defaultdict

from arp.domains.argus.green_bonds.derived import share_known, years_of
from arp.domains.argus.green_bonds.model import (
    BondResult,
    CalculationInput,
    EnvironmentalGoal,
    Figure,
    GoalFigure,
    GoalFigureKind,
    GoalMeasure,
    GoalShare,
    Pool,
    Position,
)
from arp.domains.argus.green_bonds.money import shared_over
from arp.domains.argus.green_bonds.shares import NOT_ALLOCATED

FIELD = "main_goal"
MAPPING = "ICMA Green Project Mapping, June 2021, Annex A"
GOAL_OF_CATEGORY: dict[str, EnvironmentalGoal] = {
    "Alternative Energy": "climate", "Electricity Grids": "climate", "Energy Efficiency": "climate", "Green Building": "climate", "Low-carbon Transportation": "climate",
    "Climate Change Adaptation": "adaptation", "Sustainable Water and Wastewater Management": "water", "Circular Economy": "circular_economy",
    "Pollution Prevention and Control": "pollution", "Sustainable Management of Natural Resources": "biodiversity", "Terrestrial and Aquatic Biodiversity": "biodiversity"}
MEASURE_OF_FIELD: dict[str, GoalMeasure] = {
    "waste_avoided_t": "material_reused", "material_recycled_t": "material_reused", "waste_treated_t": "waste_treated", "water_saved_m3": "water_saved",
    "water_treated_m3": "wastewater_treated", "drinking_water_m3": "drinking_water", "land_hectares": "land_managed"}
MAIN = 0.5  # of the allocated proceeds


def stated_goals(pool: Pool) -> dict[str | None, Figure]:
    """Category -> what the report says its goal is."""
    return {f.category: f for f in pool.figures if f.field == FIELD}


def goal_of(category: str | None, stated: dict[str | None, Figure]) -> EnvironmentalGoal | None:
    said = stated.get(category)
    return said.value_text if said else GOAL_OF_CATEGORY.get(category or "")  # type: ignore[return-value]  # the import writes goals only


def goals_of(pool: Pool, uses: dict[str, float]) -> dict[EnvironmentalGoal, float]:
    stated, parts = stated_goals(pool), defaultdict(float)
    for category, part in uses.items():
        if goal := goal_of(category, stated):
            parts[goal] += part
    return dict(parts)


def main_goal(goals: dict[EnvironmentalGoal, float], uses: dict[str, float]) -> EnvironmentalGoal | None:
    """The goal at least half of the allocated proceeds serve."""
    allocated = sum(part for category, part in uses.items() if category != NOT_ALLOCATED)
    return next((goal for goal, part in goals.items() if part >= MAIN * allocated), None)


def goal_shares(bonds: list[BondResult]) -> list[GoalShare]:
    named = dict.fromkeys(goal for b in bonds for goal in b.goals)
    shares = [GoalShare(
        goal=goal, share_of_volume=sum(b.goals.get(goal, 0) * b.share_of_volume for b in bonds), bonds=sum(goal in b.goals for b in bonds),
        main_goal_of=sum(b.main_goal == goal for b in bonds)) for goal in named]
    return sorted(shares, key=lambda s: -s.share_of_volume)


def goal_figures_of(pool: Pool, position: Position, held_eur: float, data: CalculationInput) -> list[GoalFigure]:
    """What a pool's figures give for the nominal held. An average over several years is left aside where the report also has a
    yearly figure of the same measure: both can be about the same tonnes."""
    found = [line for f in pool.figures if (line := _line(f, pool, position, held_eur, data))]
    yearly = {line.measure for line in found if line.kind == "counted"}
    return [line for line in found if line.kind != "average" or line.measure not in yearly]


def _line(f: Figure, pool: Pool, position: Position, held_eur: float, data: CalculationInput) -> GoalFigure | None:
    measure, rate = MEASURE_OF_FIELD.get(f.field), data.eur_per_unit.get(f.reference_currency or "")
    if not measure or f.left_out or not f.value or f.value < 0 or not f.reference_amount or not rate:
        return None
    several = f.yearly is False and measure != "land_managed"  # land is a stock, like installed capacity
    years = years_of(f"{f.label or ''} {f.quote}") if several else 1.0
    if not years:
        return None
    kind: GoalFigureKind = "upper_limit" if not share_known(f) else "average" if several else "counted"
    amount = f.value * f.applied_share() / years * pool.allocated_share * held_eur / shared_over(f, pool, data)
    return GoalFigure(measure=measure, kind=kind, security_id=position.security_id, bond=position.name, ref=f.ref, label=f.label, stated=f.value, years=years,
                      amount=amount, document=f.document, page=f.page)
