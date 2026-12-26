"""Whether the money of a report and of a list adds up. Like every doubt, one of these stops a figure for a person and changes none."""

from __future__ import annotations

from collections.abc import Iterator

from arp.domains.argus.green_bonds.model import Figure, Pool, Position

SAME = 0.01  # rounding: in 51 reports the uses add up to 99.4 to 100.2 % of the printed amount
SAME_BOND = 0.05  # a report relates to the net proceeds, a bond is known by its nominal, and the rates of two days differ
SMALLEST_PART = 0.005  # of a pool: the smallest that the bonds of one issuer in a list make up is 6.6 %
USUAL_PRICE = (0.4, 1.6)  # of the nominal; long bonds with a low coupon stand at 0.68


def money_doubts(pool: Pool, eur_per_unit: dict[str, float]) -> Iterator[tuple[Figure, str]]:
    yield from _uses_and_total(pool)
    yield from _parts_and_whole(pool)
    yield from _bonds_and_reference(pool, eur_per_unit)


def _uses_and_total(pool: Pool) -> Iterator[tuple[Figure, str]]:
    """The uses of the proceeds, "not allocated" among them, are the whole amount."""
    totals = [f for f in pool.figures if f.field == "pool_amount" and f.value]
    if len(totals) != 1:
        return
    (total,) = totals
    uses = [f for f in pool.figures if f.field == "use_of_proceeds" and f.value and f.unit == total.unit]
    spent = sum(f.value for f in uses)
    if uses and abs(spent / total.value - 1) > SAME:
        for f in (total, *uses):
            yield f, f"The uses add up to {spent / total.value:.1%} of the amount of the report"


def _parts_and_whole(pool: Pool) -> Iterator[tuple[Figure, str]]:
    """Regions, and uses in percent, are parts of one amount. Less than all of it is usual: many reports name the main regions only."""
    amount = max((f.value or 0 for f in pool.figures if f.field == "pool_amount"), default=0)
    for field, name in (("project_region", "regions"), ("use_of_proceeds", "uses")):
        parts = [f for f in pool.figures if f.field == field and f.value and not f.left_out]
        percent = bool(parts) and parts[0].unit == "pct"
        whole = 100 if percent else amount if field == "project_region" else 0  # `_uses_and_total` has the uses in money
        if whole and len({f.unit for f in parts}) == 1 and (share := sum(f.value for f in parts) / whole) > 1 + SAME:
            for f in parts:
                yield f, f"The {name} add up to {share:.1%} of the amount of the report"


def _bonds_and_reference(pool: Pool, eur_per_unit: dict[str, float]) -> Iterator[tuple[Figure, str]]:
    """Each bond gets its part of a figure. The parts of all bonds together must not be more than the figure."""
    if not pool.issued or not all(currency in eur_per_unit for currency in pool.issued):
        return
    bonds = sum(size * eur_per_unit[currency] for currency, size in pool.issued.items()) * pool.allocated_share
    low = 1 - SAME_BOND if pool.level == "bond" else SMALLEST_PART
    for f in pool.figures:
        rate = eur_per_unit.get(f.reference_currency or "")
        if f.reference_amount and rate and not low <= (part := bonds / (f.reference_amount * rate)) <= 1 + SAME_BOND:
            yield f, f"The allocated proceeds of the bonds are {part:.3g} times the amount the figure relates to"


def position_doubt(position: Position, eur_per_unit: dict[str, float]) -> str | None:
    """What cannot be right about one line of a list."""
    if position.issue_size and position.nominal > position.issue_size:
        return "The list holds more of this bond than was issued"
    rate = eur_per_unit.get(position.currency)
    price = position.market_value_eur / (position.nominal * rate) if rate and position.nominal and position.market_value_eur else None
    if price is not None and not USUAL_PRICE[0] <= price <= USUAL_PRICE[1]:
        return f"The market value is {price:.3g} times the nominal"
    return None
