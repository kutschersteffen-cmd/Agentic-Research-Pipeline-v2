"""What a portfolio's bonds achieve on a date. It takes its data and reads nothing, so the same input gives the same result.

A figure counts per EUR 1 of the amount its report relates it to, times the nominal held and the part of the proceeds that is
allocated: money the issuer has not spent yet achieves nothing. Further rules, decided on 2026-12-25: no
estimate of our own, no figure of an older bond, no figure for several years, and a bond without a figure counts as not
reported, never as zero."""

from __future__ import annotations

from collections import defaultdict

from arp.domains.argus.green_bonds.checks import MILLION, doubts, highest_believed, per_million
from arp.domains.argus.green_bonds.derived import derived_of
from arp.domains.argus.green_bonds.environmental_goals import goal_figures_of, goal_shares, goals_of, main_goal
from arp.domains.argus.green_bonds.figure_statements import about_figure
from arp.domains.argus.green_bonds.financed_share import share_open
from arp.domains.argus.green_bonds.model import (
    MEASURES,
    BondResult,
    BondState,
    CalculationInput,
    DerivedFigure,
    Figure,
    GoalFigure,
    ImpactResult,
    LevelTotal,
    Measure,
    MeasureOfBond,
    Pool,
    PortfolioPart,
    Position,
    Rules,
    StageLine,
    StateCount,
    Total,
)
from arp.domains.argus.green_bonds.money import position_doubt, shared_over
from arp.domains.argus.green_bonds.rulebook import (
    BELOW_ZERO,
    NO_AMOUNT,
    NO_RATE,
    OTHER_AMOUNT,
    SEVERAL_YEARS,
    SHARE_UNKNOWN,
    TOO_MUCH,
)
from arp.domains.argus.green_bonds.shares import regions_of, uses_of
from arp.domains.argus.green_bonds.stages import STAGES, stage_parts

ROUNDING = 1.02  # printed amounts of projects add up to a little more than their printed total


def why_not_counted(figure: Figure, rules: Rules, eur_per_unit: dict[str, float]) -> str | None:
    """The reason a figure stays out of the sum; null when it counts."""
    if figure.left_out:
        return figure.left_out
    if figure.value is None or not figure.reference_amount or not figure.reference_currency:
        return NO_AMOUNT
    if figure.value < 0:
        return BELOW_ZERO
    if figure.yearly is False and figure.field != "re_capacity":  # installed capacity is a stock, not a yearly flow
        return SEVERAL_YEARS
    if figure.whole_project is not False and not figure.financing_share:
        return SHARE_UNKNOWN
    if figure.reference_currency not in eur_per_unit:
        return f"{NO_RATE} {figure.reference_currency}"
    if _above_belief(figure, rules, eur_per_unit):
        return f"{TOO_MUCH} {highest_believed(figure, rules):,.0f} t per EUR 1 million"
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
            reasons |= {f.ref: OTHER_AMOUNT for f in figures}
    return reasons


def _spent(pool: Pool, currency: str) -> float:
    return sum(f.value or 0 for f in pool.figures if f.field == "use_of_proceeds" and f.unit == currency)


def financed(figure: Figure) -> float:
    return (figure.value or 0) * figure.applied_share()


def held_part(figure: Figure, pool: Pool, held_eur: float, data: CalculationInput) -> float:
    """What a counted figure adds for a nominal of `held_eur`."""
    return financed(figure) * pool.allocated_share * held_eur / shared_over(figure, pool, data)


def _above_belief(figure: Figure, rules: Rules, eur_per_unit: dict[str, float]) -> bool:
    tonnes = per_million(figure, eur_per_unit) if figure.field == "ghg_avoided" else None
    return tonnes is not None and tonnes > highest_believed(figure, rules)


def counted_figures(pool: Pool, field: Measure, data: CalculationInput) -> list[Figure]:
    left_out = not_counted(pool, data.rules, data.eur_per_unit)
    return [f for f in pool.figures if f.field == field and f.ref not in left_out]


def _measure(pool: Pool, field: Measure, held_eur: float, data: CalculationInput) -> MeasureOfBond | None:
    amount = low = high = confirmed = 0.0
    figures = counted_figures(pool, field, data)
    for f in figures:
        added = held_part(f, pool, held_eur, data)
        amount += added
        confirmed += added if f.confirmed_by and all(s.confirmed_by for s in about_figure(f, pool)) else 0
        part = (f.allocated_amount or 0) / f.reference_amount
        low += part
        high += part if f.allocated_amount is not None else float(bool(f.value))
    if not any(f.value for f in figures):
        return None
    return MeasureOfBond(amount=amount, covered_low=min(low, 1) * pool.allocated_share, covered_high=min(high, 1) * pool.allocated_share,
                         confirmed=confirmed)


def _doubtful(pool: Pool, data: CalculationInput) -> int:
    doubted = doubts(pool, data.eur_per_unit)
    return sum(f.ref in doubted and not f.confirmed_by for m in MEASURES for f in counted_figures(pool, m, data))


def _state(pools: list[Pool], bond: Position, counted: bool, older_read: bool) -> BondState:
    """Why a bond has a figure for avoided CO2, or has none. `older_read`: somebody read a report about an older bond; one that
    nobody could open proves nothing about the bonds it covers."""
    if counted:
        return "counted"
    if not bond.pools:
        return "not_read"
    if not pools:
        return "older_bond_only" if older_read else "not_accessible"
    if any(f.field == "ghg_avoided" for p in pools for f in p.figures):
        return "not_usable"
    if any(p.report_state == "read" for p in pools):
        return "not_reported"
    return pools[0].report_state  # type: ignore[return-value]  # `read` was handled above


def _bond(position: Position, data: CalculationInput) -> BondResult:
    links = [link for link in position.pools if link.relation == "covers" or data.rules.count_older_bonds]
    pools = [data.pools[link.pool_id] for link in links]
    result = BondResult(
        **position.model_dump(exclude={"pools", "issue_size"}), share_of_volume=position.market_value_eur / data.volume_eur, state="not_read",
        list_doubt=position_doubt(position, data.eur_per_unit))
    rate = data.eur_per_unit.get(position.currency)
    if rate is not None:
        held_eur = position.nominal * rate
        for pool in pools:
            found = {m: v for m in MEASURES if (v := _measure(pool, m, held_eur, data))}
            if found and not result.measures:  # two reports about the same bond are never added up
                result.measures, result.level, result.pool_id, result.doubtful = found, pool.level, pool.pool_id, _doubtful(pool, data)
                result.share_open = sum(held_part(f, pool, held_eur, data) for f in counted_figures(pool, "ghg_avoided", data) if share_open(f, pool))
    for pool in pools:
        if not result.uses and (uses := uses_of(pool)):
            result.uses = uses
            if data.rules.goals:
                result.goals = goals_of(pool, uses)
                result.main_goal = main_goal(result.goals, uses)
        if not result.regions:
            result.regions = regions_of(pool, result.uses)
    result.state = _state(pools, position, "ghg_avoided" in result.measures, any(data.pools[link.pool_id].report_state == "read" for link in position.pools))
    if result.state in ("not_usable", "not_reported") and result.main_goal not in (None, "climate"):
        result.state = "other_goal"  # a missing CO2 figure is a gap only where the money is for the climate
    return result


def _beside(bonds: list[BondResult], data: CalculationInput) -> tuple[list[DerivedFigure], list[GoalFigure]]:
    """What the reports about the bonds say beside the total, for CO2 and for other goals. Two reports about the same bond are
    never added up."""
    positions = {p.security_id: p for p in data.positions}
    derived: list[DerivedFigure] = []
    for_goals: list[GoalFigure] = []
    for bond in bonds:
        position, rate = positions[bond.security_id], data.eur_per_unit.get(bond.currency)
        covering = [data.pools[link.pool_id] for link in position.pools if link.relation == "covers"]
        if rate:
            held_eur, counted = position.nominal * rate, bond.state == "counted"
            derived += next((found for p in covering if (found := derived_of(p, position, held_eur, data, counted))), [])
            if data.rules.goals:
                for_goals += next((found for p in covering if (found := goal_figures_of(p, position, held_eur, data))), [])
    return derived, for_goals


def _total(bonds: list[BondResult], measure: Measure, volume_eur: float) -> Total:
    found = [(b.share_of_volume, b.measures[measure]) for b in bonds if measure in b.measures]
    amount = sum(m.amount for _, m in found)
    return Total(
        amount=amount, per_million=amount / volume_eur * MILLION, bonds=len(found),
        covered_low=sum(share * m.covered_low for share, m in found), covered_high=sum(share * m.covered_high for share, m in found),
        confirmed=sum(m.confirmed for _, m in found))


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


def _stages(bonds: list[BondResult], data: CalculationInput) -> list[StageLine]:
    """The avoided CO2 of the total, figure by figure and stage by stage."""
    nominal = {p.security_id: p.nominal for p in data.positions}
    lines = []
    for bond in (b for b in bonds if b.pool_id and "ghg_avoided" in b.measures):
        pool, held_eur = data.pools[bond.pool_id or ""], nominal[bond.security_id] * data.eur_per_unit[bond.currency]
        for f in counted_figures(pool, "ghg_avoided", data):
            amount = held_part(f, pool, held_eur, data)
            lines += [StageLine(security_id=bond.security_id, bond=bond.name, ref=f.ref, label=f.label, amount=amount * p.part, **p.model_dump()) for p in stage_parts(f, pool)]
    return sorted(lines, key=lambda line: (STAGES.index(line.stage), -line.amount))


def calculate(data: CalculationInput) -> ImpactResult:
    bonds = [_bond(p, data) for p in data.positions]
    derived, for_goals = _beside(bonds, data)
    return ImpactResult(
        portfolio_id=data.portfolio_id, portfolio=data.portfolio, as_of_date=data.as_of_date, volume_eur=data.volume_eur, rules=data.rules,
        totals={m: _total(bonds, m, data.volume_eur) for m in MEASURES}, by_level=_by_level(bonds), by_state=_by_state(bonds),
        uses=_shares(bonds, "uses"), regions=_shares(bonds, "regions"), bonds=bonds, derived=derived,
        goals=goal_shares(bonds), goal_figures=for_goals, stages=_stages(bonds, data) if data.rules.stages else [])
