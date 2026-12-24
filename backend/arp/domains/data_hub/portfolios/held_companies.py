"""What we hold of each registry company on given days, over all portfolios together: value and financed emissions
(spec `engagement-desk`, decision 5). The formula for one euro million is `facts.py`'s `financed_12`."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from arp.db.session import transaction
from arp.domains.data_hub.portfolios.facts import (
    FactBook,
    PortfolioPosition,
    Snapshot,
    held_lines,
    portfolio_heads,
    positions_of,
    universe_keys,
)


@dataclass
class HeldCompany:
    held_eur: float = 0.0
    financed_t: float | None = None  # Scope 1 + 2; None when no holding of it has a value
    portfolios: int = 0
    simulated: bool = False


@dataclass
class HeldOn:
    as_of: str | None = None  # the newest snapshot used
    companies: dict[str, HeldCompany] = field(default_factory=dict)  # by registry id


def held_companies(dsn: str, days: list[str], portfolios: list[str] | None = None) -> dict[str, HeldOn]:
    """For each day every portfolio's latest snapshot on or before it, with the facts known at that snapshot. `portfolios`
    keeps only these."""
    with transaction(dsn) as session:
        used = {day: [Snapshot(h.portfolio_id, h.as_of) for h in portfolio_heads(session, until=day)
                      if h.as_of and (portfolios is None or h.portfolio_id in portfolios)] for day in days}
        held = held_lines(session, sorted({s for snapshots in used.values() for s in snapshots}))
        book = FactBook(session, universe_keys(held), ("financed_12",))
    positions = {snapshot: positions_of(lines, book, snapshot.as_of)[0] for snapshot, lines in held.items()}
    return {day: _together([(s, positions[s]) for s in snapshots]) for day, snapshots in used.items()}


def _together(snapshots: list[tuple[Snapshot, list[PortfolioPosition]]]) -> HeldOn:
    by_company: dict[str, list[PortfolioPosition]] = defaultdict(list)
    for _, positions in snapshots:
        for position in positions:
            if position.company_id:
                by_company[position.company_id].append(position)
    return HeldOn(max((s.as_of for s, _ in snapshots), default=None), {key: _company(same) for key, same in by_company.items()})


def _company(positions: list[PortfolioPosition]) -> HeldCompany:
    """The holdings of one company, at most one position per portfolio."""
    financed = [p.market_value_eur / 1e6 * p.financed_12 for p in positions if p.financed_12 is not None]
    return HeldCompany(
        held_eur=sum(p.market_value_eur for p in positions), financed_t=sum(financed) if financed else None, portfolios=len(positions), simulated=any(p.simulated for p in positions))
