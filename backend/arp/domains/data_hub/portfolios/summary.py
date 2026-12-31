"""The figures of whole portfolios: one row per portfolio, and the financed emissions per month. The formulas are the
spec's ("Figures"); `figures.ts` has the same ones for the browser, and both are tested on one stored fixture."""

from __future__ import annotations

from collections import defaultdict
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import text

from arp.db.session import transaction
from arp.db.table_versions import kept
from arp.domains.data_hub.portfolios.facts import (
    CASH_KEY,
    PortfolioPosition,
    Snapshot,
    fact_book,
    held_lines,
    portfolio_heads,
    positions_of,
)
from arp.domains.data_hub.portfolios.labels import legal_entity_of, style_of
from arp.platform.hooks import PortfolioEmissions

HISTORY_MONTHS = 12


class PortfolioSummary(BaseModel):
    portfolio_id: str
    name: str
    legal_entity: str | None
    style: str | None
    as_of: str | None
    market_value_eur: float
    holdings: int
    esg: float | None
    waci: float | None
    financed_emissions_tco2e: float | None
    financed_per_eur_m: float | None
    coverage: float | None
    esg_coverage: float | None
    waci_coverage: float | None
    by_sector: dict[str, float]
    by_region: dict[str, float]
    simulated: bool


class EmissionsPoint(BaseModel):
    as_of: str
    financed_emissions_tco2e: float | None


class EmissionsHistory(BaseModel):
    portfolio_id: str
    name: str
    points: list[EmissionsPoint]


def _ratio(part: float, whole: float) -> float | None:
    return part / whole if whole else None


def weighted_mean(positions: list[PortfolioPosition], fact: Literal["esg", "intensity"]) -> float | None:
    """The market-value-weighted mean over the positions that have the fact."""
    known = [(value, p.market_value_eur) for p in positions if (value := getattr(p, fact)) is not None]
    return _ratio(sum(value * mv for value, mv in known), sum(mv for _, mv in known))


def known_share(positions: list[PortfolioPosition], fact: Literal["esg", "intensity"]) -> float | None:
    """The share of the market value that has the fact: with it the means of several portfolios can be joined into one."""
    known = sum(p.market_value_eur for p in positions if getattr(p, fact) is not None)
    return _ratio(known, sum(p.market_value_eur for p in positions))


def financed_emissions(positions: list[PortfolioPosition]) -> float | None:
    """PCAF, Scope 1 + 2, in tCO2e; None when no position has a factor."""
    known = [p.market_value_eur / 1_000_000 * p.financed_12 for p in positions if p.financed_12 is not None]
    return sum(known) if known else None


def _by(positions: list[PortfolioPosition], group: Literal["sector", "region"]) -> dict[str, float]:
    values: dict[str, float] = defaultdict(float)
    for p in positions:
        values[getattr(p, group)] += p.market_value_eur
    return dict(values)


def totals(positions: list[PortfolioPosition]) -> dict[str, float | None]:
    """The key figures of a group of positions, as `totals` in figures.ts."""
    volume = sum(p.market_value_eur for p in positions)
    covered = sum(p.market_value_eur for p in positions if p.financed_12 is not None)
    financed = financed_emissions(positions)
    return {
        "market_value_eur": volume,
        "holdings": sum(p.key != CASH_KEY for p in positions),  # cash is not a holding
        "esg": weighted_mean(positions, "esg"),
        "waci": weighted_mean(positions, "intensity"),
        "financed_emissions_tco2e": financed,
        "financed_per_eur_m": None if financed is None else _ratio(financed, covered / 1_000_000),
        "coverage": _ratio(covered, volume),
    }


@kept
def portfolio_summaries(dsn: str) -> list[PortfolioSummary]:
    """`GET /summary`: each portfolio at its latest snapshot, the largest volume first."""
    with transaction(dsn) as session:
        heads = portfolio_heads(session)
        held = held_lines(session, [Snapshot(h.portfolio_id, h.as_of) for h in heads if h.as_of])
    rows, book = [], fact_book(dsn)
    for head in heads:
        lines = held[Snapshot(head.portfolio_id, head.as_of)] if head.as_of else []
        positions, simulated = positions_of(lines, book, head.as_of)
        rows.append(PortfolioSummary(
            portfolio_id=head.portfolio_id, name=head.name, legal_entity=legal_entity_of(head.tags),
            style=style_of(head.tags), as_of=head.as_of, simulated=simulated, by_sector=_by(positions, "sector"),
            by_region=_by(positions, "region"), esg_coverage=known_share(positions, "esg"),
            waci_coverage=known_share(positions, "intensity"), **totals(positions),
        ))  # fmt: skip
    return sorted(rows, key=lambda r: (-r.market_value_eur, r.portfolio_id))


@kept
def portfolio_emissions(dsn: str, as_of: str | None = None) -> dict[str, PortfolioEmissions]:
    """The financed emissions of `GET /summary` for the alert rules, at each portfolio's latest snapshot on or before
    `as_of`. A portfolio without a covered company is absent."""
    with transaction(dsn) as session:
        held = held_lines(session, [Snapshot(h.portfolio_id, h.as_of) for h in portfolio_heads(session, until=as_of) if h.as_of])
    found, book = {}, fact_book(dsn, ("financed_12",))
    for snapshot, lines in held.items():
        positions, simulated = positions_of(lines, book, snapshot.as_of)
        if (tco2e := financed_emissions(positions)) is not None:
            factors = {p.key: factor for p in positions if (factor := p.financed_12) is not None}
            found[snapshot.portfolio_id] = PortfolioEmissions(snapshot.as_of, tco2e, factors, simulated)
    return found


def _month_ends(session, portfolio_ids: list[str]) -> list[Snapshot]:
    """The last snapshot of each calendar month, the newest 12 months of each portfolio, oldest first."""
    rows = session.execute(text("""
        SELECT portfolio_id, as_of FROM (
            SELECT portfolio_id, MAX(as_of_date) AS as_of,
                   ROW_NUMBER() OVER (PARTITION BY portfolio_id ORDER BY MAX(as_of_date) DESC) AS nr
            FROM holdings WHERE kind = 'portfolio' AND portfolio_id = ANY(:ids)
            GROUP BY portfolio_id, left(as_of_date, 7)
        ) months WHERE nr <= :months ORDER BY portfolio_id, as_of"""), {"ids": portfolio_ids, "months": HISTORY_MONTHS})
    return [Snapshot(portfolio_id, as_of) for portfolio_id, as_of in rows]


@kept
def emissions_history(dsn: str, portfolio_id: str) -> list[EmissionsHistory]:
    """`GET /emissions-history`: one series per portfolio (`all`: every portfolio), each point with the facts of its date."""
    with transaction(dsn) as session:
        heads = portfolio_heads(session, portfolio_id)
        held = held_lines(session, _month_ends(session, [h.portfolio_id for h in heads]))
    book = fact_book(dsn, ("financed_12",))
    points: dict[str, list[EmissionsPoint]] = defaultdict(list)
    for snapshot, lines in held.items():
        positions, _ = positions_of(lines, book, snapshot.as_of)
        points[snapshot.portfolio_id].append(EmissionsPoint(
            as_of=snapshot.as_of, financed_emissions_tco2e=financed_emissions(positions)))
    return [EmissionsHistory(portfolio_id=h.portfolio_id, name=h.name, points=points[h.portfolio_id]) for h in heads]
