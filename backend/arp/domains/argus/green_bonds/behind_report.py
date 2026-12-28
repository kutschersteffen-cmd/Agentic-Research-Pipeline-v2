"""Which figures and statements of the issuers' reports the investor report rests on, beside the avoided CO2.

For the largest positions a person confirms each of them, because the report shows them one by one. For all others the report shows
sums, and a sum may be released once most of what it adds up is confirmed."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass

from arp.domains.argus.green_bonds.calculation import calculate, counted_figures
from arp.domains.argus.green_bonds.environmental_goals import FIELD as MAIN_GOAL
from arp.domains.argus.green_bonds.estimate import estimate_lines
from arp.domains.argus.green_bonds.model import MEASURES, BondResult, CalculationInput, Figure, ImpactResult, Pool, Position
from arp.domains.argus.green_bonds.shares import regions_of, uses_of
from arp.domains.argus.green_bonds.statements import largest, measured_of, report_of, statements_of
from arp.domains.argus.green_bonds.taxonomy import FIELDS as TAXONOMY
from arp.domains.argus.green_bonds.taxonomy import taxonomy
from arp.domains.argus.green_bonds.workbook import GOALS, NAMES

SPLIT = ("use_of_proceeds", "pool_amount", MAIN_GOAL)


@dataclass
class Part:
    """What one bond adds to one sum of the report."""

    sum_name: str
    amount: float
    position: Position
    pool: Pool
    figures: list[Figure]


def parts(data: CalculationInput) -> list[Part]:
    """Bond by bond what stands behind the sums of the report, avoided CO2 aside."""
    result = calculate(data)
    beside = _beside(result, data)
    return [part for position, bond in zip(data.positions, result.bonds, strict=True) for part in [*_of_bond(position, bond, data), *_lines(position, data, beside)] if part.figures]


def _plain(name: str) -> str:
    """The name of a sum without its unit."""
    return name.rsplit(", ", 1)[0]


def _of_bond(position: Position, bond: BondResult, data: CalculationInput) -> Iterator[Part]:
    for measure in (m for m in MEASURES if m != "ghg_avoided" and m in bond.measures):
        pool = data.pools[bond.pool_id or ""]
        yield Part(_plain(NAMES[measure]), bond.measures[measure].amount, position, pool, counted_figures(pool, measure, data))
    covering = [data.pools[link.pool_id] for link in position.pools if link.relation == "covers"]
    # as in the calculation, the first report that says it decides
    for name, says, fields in (("Use of the money", uses_of, SPLIT), ("Regions", lambda p: regions_of(p, {}), ("project_region",)), ("EU Taxonomy", taxonomy, TAXONOMY)):
        if pool := next((p for p in covering if says(p)), None):
            yield Part(name, position.market_value_eur, position, pool, [f for f in pool.figures if f.field in fields])


def _beside(result: ImpactResult, data: CalculationInput) -> dict[str, list[tuple[str, float, str]]]:
    """Bond -> sum, amount and ref of the lines the report shows beside the total, and of the output the estimate recalculates with."""
    lines = [(d.security_id, ("Enabled by power grids", d.amount, d.ref)) for d in result.derived if d.kind == "enabled"]
    lines += [(g.security_id, (_plain(GOALS[g.measure]), g.amount, g.ref)) for g in result.goal_figures if g.kind == "counted"]
    lines += [(x.security_id, ("Conservative estimate", x.reported, x.output_ref)) for x in estimate_lines(data) if x.output_ref]
    found: dict[str, list[tuple[str, float, str]]] = defaultdict(list)
    for bond, line in lines:
        found[bond].append(line)
    return found


def _lines(position: Position, data: CalculationInput, beside: dict[str, list[tuple[str, float, str]]]) -> Iterator[Part]:
    for name, amount, ref in beside.get(position.security_id, []):
        pool, figure = next((pool, f) for link in position.pools for pool in [data.pools[link.pool_id]] for f in pool.figures if f.ref == ref)
        yield Part(name, amount, position, pool, [figure])


def shown_one_by_one(data: CalculationInput, behind: list[Part]) -> list[tuple[Position, Pool, Figure]]:
    """Every figure and sentence of the reports of the largest positions, once, with the largest position it is shown for."""
    found: dict[str, tuple[Position, Pool, Figure]] = {}
    for position in largest(data):
        if link := report_of(position):
            pool = data.pools[link.pool_id]
            split = [f for f in pool.figures if f.field in SPLIT]
            for f in [*measured_of(pool, data), *statements_of(pool), *split]:
                found.setdefault(f.ref, (position, pool, f))
        for part in (p for p in behind if p.position.security_id == position.security_id):
            for f in part.figures:
                found.setdefault(f.ref, (position, part.pool, f))
    return list(found.values())


def sums_to_confirm(data: CalculationInput, behind: list[Part], least: float) -> list[str]:
    """The sums with less than `least` confirmed. What the largest positions add is asked for one by one, so it is no reason here."""
    asked = {f.ref for _, _, f in shown_one_by_one(data, behind)}
    whole: dict[str, float] = defaultdict(float)
    seen: dict[str, float] = defaultdict(float)
    for part in behind:
        whole[part.sum_name] += part.amount
        seen[part.sum_name] += part.amount if all(f.confirmed_by or f.ref in asked for f in part.figures) else 0
    return [name for name, amount in whole.items() if seen[name] < least * amount]
