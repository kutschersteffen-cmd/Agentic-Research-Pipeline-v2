"""What a portfolio's bonds achieve on a date. It takes its data and reads nothing, so the same input gives the same result.

A figure counts per EUR 1 of the amount its report relates it to, times the nominal held (rules decided on 2026-12-25):
no estimate of our own, no figure of an older bond, no figure for several years, and a bond without a figure counts as
not reported, never as zero."""

from __future__ import annotations

import re
from collections import defaultdict

from arp.domains.argus.green_bonds.model import (
    MEASURES,
    BondResult,
    BondState,
    CalculationInput,
    Figure,
    ImpactResult,
    LevelTotal,
    Measure,
    MeasureOfBond,
    Pool,
    PortfolioPart,
    Position,
    Rules,
    StateCount,
    Total,
)
from arp.domains.argus.green_bonds.shares import regions_of, uses_of

MILLION = 1e6
ROUNDING = 1.02  # printed amounts of projects add up to a little more than their printed total
_BUILDINGS = re.compile(r"building|housing|residential|office|homes?\b|real estate|mortgage", re.I)


def why_not_counted(figure: Figure, rules: Rules, eur_per_unit: dict[str, float]) -> str | None:
    """The reason a figure stays out of the sum; null when it counts."""
    if figure.left_out:
        return figure.left_out
    if figure.value is None or not figure.reference_amount or not figure.reference_currency:
        return "The report gives no amount the figure relates to"
    if figure.yearly is False and figure.field != "re_capacity":  # installed capacity is a stock, not a yearly flow
        return "The figure covers several years"
    if figure.whole_project is not False and not figure.financing_share:
        return "The report does not say which part of the project is financed"
    if figure.reference_currency not in eur_per_unit:
        return f"No exchange rate for {figure.reference_currency}"
    if _above_belief(figure, rules, eur_per_unit):
        return f"More than {_highest(figure, rules):,.0f} t per EUR 1 million"
    return None


def not_counted(pool: Pool, rules: Rules, eur_per_unit: dict[str, float]) -> dict[str, str]:
    """Figure ref -> why it stays out of the sum, for the impact figures of a pool that do. Beside each figure's own reason,
    the figures must fit together: a report whose projects cost more than the amount the figures are divided by is about a
    larger pool than that amount."""
    reasons = {f.ref: why for f in pool.figures if f.field in MEASURES and (why := why_not_counted(f, rules, eur_per_unit))}
    one_amount = len({f.reference_amount for f in pool.figures if f.reference_amount}) == 1  # else the uses can belong to another one
    related: dict[tuple, list[Figure]] = defaultdict(list)
    for f in pool.figures:
        if f.field in MEASURES and f.ref not in reasons:
            related[f.field, f.reference_amount, f.reference_currency].append(f)
    for (_, reference, currency), figures in related.items():
        projects = sum(f.allocated_amount or 0 for f in figures) or (_spent(pool, currency) if one_amount else 0)
        if projects > ROUNDING * reference:
            reasons |= {f.ref: "The projects cost more than the amount the figure relates to" for f in figures}
    return reasons


def _spent(pool: Pool, currency: str) -> float:
    return sum(f.value or 0 for f in pool.figures if f.field == "use_of_proceeds" and f.unit == currency)


def _financed(figure: Figure) -> float:
    return (figure.value or 0) * (figure.financing_share or 1)


def _above_belief(figure: Figure, rules: Rules, eur_per_unit: dict[str, float]) -> bool:
    amount = figure.allocated_amount or figure.reference_amount  # without an amount of its own, the whole one it relates to
    if figure.field != "ghg_avoided" or not amount or figure.reference_currency is None:
        return False
    return _financed(figure) / (amount * eur_per_unit[figure.reference_currency]) * MILLION > _highest(figure, rules)


def _highest(figure: Figure, rules: Rules) -> float:
    buildings = _BUILDINGS.search(f"{figure.category or ''} {figure.label or ''}")
    return rules.highest_avoided_per_million_buildings if buildings else rules.highest_avoided_per_million


def _measure(pool: Pool, field: Measure, held_eur: float, data: CalculationInput) -> MeasureOfBond | None:
    amount = low = high = 0.0
    found = False
    left_out = not_counted(pool, data.rules, data.eur_per_unit)
    for f in pool.figures:
        if f.field != field or f.ref in left_out or not f.reference_amount or not f.reference_currency:
            continue
        amount += _financed(f) * held_eur / (f.reference_amount * data.eur_per_unit[f.reference_currency])
        part = (f.allocated_amount or 0) / f.reference_amount
        low += part
        high += part if f.allocated_amount is not None else float(bool(f.value))
        found = found or bool(f.value)
    return MeasureOfBond(amount=amount, covered_low=min(low, 1), covered_high=min(high, 1)) if found else None


def _state(pools: list[Pool], bond: Position, counted: bool) -> BondState:
    """Why a bond has a figure for avoided CO2, or has none."""
    if counted:
        return "counted"
    if not bond.pools:
        return "not_read"
    if not pools:
        return "older_bond_only"
    if any(f.field == "ghg_avoided" for p in pools for f in p.figures):
        return "not_usable"
    if any(p.report_state == "read" for p in pools):
        return "not_reported"
    return pools[0].report_state  # type: ignore[return-value]  # `read` was handled above


def _bond(position: Position, data: CalculationInput) -> BondResult:
    links = [link for link in position.pools if link.relation == "covers" or data.rules.count_older_bonds]
    pools = [data.pools[link.pool_id] for link in links]
    result = BondResult(
        **position.model_dump(exclude={"pools"}), share_of_volume=position.market_value_eur / data.volume_eur, state="not_read")
    rate = data.eur_per_unit.get(position.currency)
    if rate is not None:
        held_eur = position.nominal * rate
        for pool in pools:
            found = {m: v for m in MEASURES if (v := _measure(pool, m, held_eur, data))}
            if found and not result.measures:  # two reports about the same bond are never added up
                result.measures, result.level = found, pool.level
    for pool in pools:
        if not result.uses and (uses := uses_of(pool)):
            result.uses = uses
        if not result.regions:
            result.regions = regions_of(pool, result.uses)
    result.state = _state(pools, position, "ghg_avoided" in result.measures)
    return result


def _total(bonds: list[BondResult], measure: Measure, volume_eur: float) -> Total:
    found = [(b.share_of_volume, b.measures[measure]) for b in bonds if measure in b.measures]
    amount = sum(m.amount for _, m in found)
    return Total(
        amount=amount, per_million=amount / volume_eur * MILLION, bonds=len(found),
        covered_low=sum(share * m.covered_low for share, m in found), covered_high=sum(share * m.covered_high for share, m in found))


def _shares(bonds: list[BondResult], field: str) -> list[PortfolioPart]:
    sums: dict[str, float] = defaultdict(float)
    for bond in bonds:
        for name, part in getattr(bond, field).items():
            sums[name] += part * bond.share_of_volume
    return [PortfolioPart(name=n, share_of_volume=s) for n, s in sorted(sums.items(), key=lambda item: -item[1])]


def _by_level(bonds: list[BondResult]) -> list[LevelTotal]:
    counted = [b for b in bonds if b.state == "counted"]
    return [
        LevelTotal(level=level, bonds=len(of_level), avoided=sum(b.measures["ghg_avoided"].amount for b in of_level))
        for level in ("bond", "issue_year", "portfolio") if (of_level := [b for b in counted if b.level == level])]


def _by_state(bonds: list[BondResult]) -> list[StateCount]:
    groups: dict[BondState, list[BondResult]] = defaultdict(list)
    for bond in bonds:
        groups[bond.state].append(bond)
    counts = [StateCount(state=s, bonds=len(g), share_of_volume=sum(b.share_of_volume for b in g)) for s, g in groups.items()]
    return sorted(counts, key=lambda c: (c.state != "counted", -c.share_of_volume))


def calculate(data: CalculationInput) -> ImpactResult:
    bonds = [_bond(p, data) for p in data.positions]
    return ImpactResult(
        portfolio_id=data.portfolio_id, portfolio=data.portfolio, as_of_date=data.as_of_date, volume_eur=data.volume_eur, rules=data.rules,
        totals={m: _total(bonds, m, data.volume_eur) for m in MEASURES}, by_level=_by_level(bonds), by_state=_by_state(bonds),
        uses=_shares(bonds, "uses"), regions=_shares(bonds, "regions"), bonds=bonds)
