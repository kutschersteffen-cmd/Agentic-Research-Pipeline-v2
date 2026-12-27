"""What the investor report takes from the reports of the largest positions: figures, and sentences word for word, so that no text
about an issuer is ARP's own.

The sentences are stored like every statement of a report: a figure of the field `report_statement` whose category is the topic, with document,
page and quote. A person confirms them in the same way as a number, and a result is released only when all of them are confirmed."""

from __future__ import annotations

from arp.domains.argus.green_bonds.calculation import not_counted
from arp.domains.argus.green_bonds.model import MEASURES, BondPool, CalculationInput, Figure, Pool, Position

FIELD = "report_statement"
TOPICS = {"money": "What the money finances", "effect": "What it achieves", "method": "How the issuer calculates", "check": "Who checked it", "limits": "Limits the report names"}
LARGEST = 10  # positions the investor report shows one by one
FIGURES_SHOWN = 6  # of each of them; the Excel file holds all


def statements_of(pool: Pool) -> list[Figure]:
    said = [f for f in pool.figures if f.field == FIELD and f.category in TOPICS and not f.left_out]
    return sorted(said, key=lambda f: list(TOPICS).index(f.category or ""))


def measured_of(pool: Pool, data: CalculationInput) -> list[Figure]:
    """What the report measures, avoided CO2 first and then the largest, without the figures a rule or a person keeps out."""
    kept_out = not_counted(pool, data.rules, data.eur_per_unit)
    measured = [f for f in pool.figures if f.field in MEASURES and f.value and f.ref not in kept_out]
    return sorted(measured, key=lambda f: (f.field != "ghg_avoided", -(f.value or 0)))[:FIGURES_SHOWN]


def largest(data: CalculationInput) -> list[Position]:
    return sorted(data.positions, key=lambda p: -p.market_value_eur)[:LARGEST]


def report_of(position: Position) -> BondPool | None:
    """The report that covers the bond, else one about an older bond."""
    return min(position.pools, key=lambda link: link.relation != "covers", default=None)


def quoted(data: CalculationInput) -> list[tuple[Position, Pool, Figure]]:
    """Every figure and sentence the investor report takes from a report of the largest positions, once, with the largest position it is quoted for."""
    found: dict[str, tuple[Position, Pool, Figure]] = {}
    for position in largest(data):
        if link := report_of(position):
            pool = data.pools[link.pool_id]
            for f in [*measured_of(pool, data), *statements_of(pool)]:
                found.setdefault(f.ref, (position, pool, f))
    return list(found.values())
