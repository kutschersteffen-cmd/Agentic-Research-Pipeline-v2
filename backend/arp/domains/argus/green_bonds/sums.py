"""Shows how the avoided CO2 of a list adds up, bond by bond, and which UN goals the reports name. It decides nothing itself."""

from __future__ import annotations

from collections import defaultdict

from pydantic import BaseModel, Field

from arp.domains.argus.green_bonds.calculation import calculate, counted_figures, financed, held_part
from arp.domains.argus.green_bonds.model import BondResult, CalculationInput, Figure, Level, Pool, Position
from arp.domains.argus.green_bonds.money import shared_over


class ReportPage(BaseModel):
    document: str
    page: int


class SumLine(BaseModel):
    """The figures of a report that relate to one amount: held / (shared_over or reference) x allocated x stated = amount."""

    stated: float = Field(description="Tonnes a year in the report, the financed part where it states whole projects.")
    financed_part: bool = Field(description="The report states whole projects, and `stated` is the part it says is financed.")
    reference_amount: float
    reference_currency: str
    reference_eur: float
    shared_over: float | None = Field(description="The proceeds of the bonds in EUR where they are more than the reference: they take its place, so that the bonds together get at most the whole figure.")
    amount: float
    pages: list[ReportPage]


class BondSum(BaseModel):
    security_id: str
    name: str
    level: Level
    held_eur: float
    allocated_share: float
    amount: float
    lines: list[SumLine]


class ImpactSums(BaseModel):
    """The bonds with avoided CO2, the largest amounts first."""

    total: float
    bonds: list[BondSum]


class Goal(BaseModel):
    goal: int = Field(description="Number of the UN Sustainable Development Goal.")
    bonds: int
    share_of_volume: float


class Goals(BaseModel):
    """A bond can name several goals, so the goals overlap and are never added up."""

    bonds: int = Field(description="Bonds whose report names at least one goal.")
    goals: list[Goal]


def sums(data: CalculationInput) -> ImpactSums:
    result = calculate(data)
    counted = [_bond_sum(p, b, data) for p, b in zip(data.positions, result.bonds, strict=True) if b.state == "counted"]
    return ImpactSums(total=result.totals["ghg_avoided"].amount, bonds=sorted(counted, key=lambda b: -b.amount))


def _bond_sum(position: Position, bond: BondResult, data: CalculationInput) -> BondSum:
    pool = data.pools[bond.pool_id or ""]
    held_eur = position.nominal * data.eur_per_unit[position.currency]
    related: dict[tuple[float, str], list[Figure]] = defaultdict(list)
    for f in counted_figures(pool, "ghg_avoided", data):
        related[f.reference_amount or 0, f.reference_currency or ""].append(f)
    lines = [_line(figures, pool, held_eur, data) for figures in related.values()]
    return BondSum(security_id=bond.security_id, name=bond.name, level=pool.level, held_eur=held_eur, allocated_share=pool.allocated_share,
                   amount=bond.measures["ghg_avoided"].amount, lines=lines)


def _line(figures: list[Figure], pool: Pool, held_eur: float, data: CalculationInput) -> SumLine:
    amount, currency = figures[0].reference_amount or 0, figures[0].reference_currency or ""
    reference_eur = amount * data.eur_per_unit[currency]
    pages = dict.fromkeys((f.document, f.page) for f in figures)
    return SumLine(
        stated=sum(financed(f) for f in figures), financed_part=any(f.financing_share not in (None, 1) for f in figures),
        reference_amount=amount, reference_currency=currency, reference_eur=reference_eur, shared_over=over if (over := shared_over(figures[0], pool, data)) > reference_eur else None,
        amount=sum(held_part(f, pool, held_eur, data) for f in figures), pages=[ReportPage(document=d, page=p) for d, p in pages])


def goals(data: CalculationInput) -> Goals:
    named: dict[int, list[Position]] = defaultdict(list)
    for position in data.positions:
        covering = [data.pools[link.pool_id] for link in position.pools if link.relation == "covers"]
        for goal in {int(f.value) for p in covering for f in p.figures if f.field == "sdg_link" and f.value}:
            named[goal].append(position)
    found = [Goal(goal=g, bonds=len(ps), share_of_volume=sum(p.market_value_eur for p in ps) / data.volume_eur) for g, ps in named.items()]
    return Goals(bonds=len({p.security_id for ps in named.values() for p in ps}), goals=sorted(found, key=lambda g: (-g.share_of_volume, g.goal)))
