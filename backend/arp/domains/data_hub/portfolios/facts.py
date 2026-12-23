"""One row per held company with its facts, the data every figure of the Portfolios workspace is computed from.
Owns the reading: holdings snapshots, company, sector and country, and the stored observations. The formulas over the
rows are in `summary.py` and, for the browser, in `frontend/src/features/data_hub/portfolios/figures.ts`."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from typing import NamedTuple

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from arp.core.gics import sector_name
from arp.core.regions import NOT_LINKED, country_name, region_of
from arp.db.session import transaction
from arp.domains.data_hub.portfolios.labels import UnknownPortfolio, legal_entity_of, style_of
from arp.portfolio.climate.factors import financed_per_eur_m, number
from arp.portfolio.climate.schemas import FIELD_CARBON_INTENSITY, FIELD_EVIC, FIELD_SCOPE1, FIELD_SCOPE2, FIELD_SCOPE3
from arp.portfolio.datapoint_mapping import resolve_observations
from arp.portfolio.monitoring.evaluator import is_cash
from arp.storage.postgres_portfolio_records import Observed, observation_history

ALL = "all"  # the id of all portfolios together
CASH_KEY, CASH_NAME, CASH_SECTOR = "cash", "Cash, funds and derivatives", "Cash and other"
_CASH_LIKE = ("fund", "future", "option", "derivative")


class PortfolioPosition(BaseModel):
    """One held company, or one security without a company. A missing fact is null, never 0."""

    key: str
    company_id: str | None = None
    universe_keys: list[str] = []  # the ids that alerts name this company by
    name: str
    sector: str
    country: str
    region: str
    market_value_eur: float
    esg: float | None = None
    esg_e: float | None = None
    esg_s: float | None = None
    esg_g: float | None = None
    controversy: float | None = None
    norms_violation: bool | None = None
    controversial_weapons: bool | None = None
    transition_grade: str | None = None
    coal: float | None = None
    oil_gas: float | None = None
    tobacco: float | None = None
    weapons: float | None = None
    green: float | None = None
    intensity: float | None = None
    financed_12: float | None = None
    financed_3: float | None = None


class PortfolioPositions(BaseModel):
    portfolio_id: str
    name: str
    legal_entity: str | None
    style: str | None
    as_of: str | None
    simulated: bool
    positions: list[PortfolioPosition]


# --- facts of one universe key ---


class Fact(NamedTuple):
    value: float | bool | str
    simulated: bool


def _flag(obs: Observed | None) -> bool | None:
    return obs.value if obs is not None and isinstance(obs.value, bool) else None


def _grade(obs: Observed | None) -> str | None:
    return str(obs.value) if obs is not None and obs.value in tuple("ABCDEF") else None


def _capped_sum(*shares: Observed | None) -> float | None:
    known = [share for obs in shares if (share := number(obs)) is not None]
    return min(1.0, sum(known)) if known else None


def _financed(evic: Observed | None, *scopes: Observed | None) -> float | None:
    return financed_per_eur_m(number(evic), *map(number, scopes))


# fact of a position -> how it is read, and the fields the reader takes, in its order
_READERS: dict[str, tuple[Callable[..., float | bool | str | None], tuple[str, ...]]] = {
    "esg": (number, ("esg_score",)),
    "esg_e": (number, ("esg_e_score",)),
    "esg_s": (number, ("esg_s_score",)),
    "esg_g": (number, ("esg_g_score",)),
    "controversy": (number, ("controversy_level",)),
    "norms_violation": (_flag, ("norms_violation",)),
    "controversial_weapons": (_flag, ("controversial_weapons",)),
    "transition_grade": (_grade, ("transition_grade",)),
    "coal": (number, ("coal_revenue_pct",)),
    "oil_gas": (_capped_sum, ("oil_revenue_pct", "gas_revenue_pct")),
    "tobacco": (number, ("tobacco_revenue_pct",)),
    "weapons": (number, ("weapons_revenue_pct",)),
    "green": (number, ("green_revenue_pct",)),
    "intensity": (number, (FIELD_CARBON_INTENSITY,)),
    "financed_12": (_financed, (FIELD_EVIC, FIELD_SCOPE1, FIELD_SCOPE2)),
    "financed_3": (_financed, (FIELD_EVIC, FIELD_SCOPE3)),
}
_WEIGHTED = ("intensity", "financed_12", "financed_3")  # a mean over the universe keys of a company; the rest: the largest key's


class FactBook:
    """The stored observations behind `facts` for some universe keys, read in one query and resolved per date."""

    def __init__(self, session: Session, keys: Iterable[str], facts: Iterable[str] = tuple(_READERS)) -> None:
        self._facts = tuple(facts)
        self._history = observation_history(session, keys, (f for fact in self._facts for f in _READERS[fact][1]))
        self._resolved: dict[tuple[str, str | None], dict[str, Fact]] = {}

    def of(self, key: str | None, as_of: str | None) -> dict[str, Fact]:
        """The facts of `key` known on `as_of`; a missing fact is absent."""
        if key is None or key not in self._history:
            return {}
        if (key, as_of) not in self._resolved:
            self._resolved[key, as_of] = self._resolve(self._history[key], as_of)
        return self._resolved[key, as_of]

    def _resolve(self, history: dict[str, list[Observed]], as_of: str | None) -> dict[str, Fact]:
        resolved = {field_id: resolve_observations(observations, as_of) for field_id, observations in history.items()}
        facts = {}
        for fact in self._facts:
            read, fields = _READERS[fact]
            observed = [resolved.get(f) for f in fields]
            if (value := read(*observed)) is not None:
                facts[fact] = Fact(value, any(o is not None and o.source == "simulated" for o in observed))
        return facts


# --- holdings ---


class Snapshot(NamedTuple):
    portfolio_id: str
    as_of: str


class HeldLine(NamedTuple):
    """What one snapshot holds of one (company, universe key), or of one security without a registry company."""

    company_id: str | None
    universe_key: str | None
    security_id: str
    isin: str | None
    asset_class: str
    name: str
    sector: str | None
    country: str | None
    market_value_eur: float


# Company, sector and country as the monitor reads them (stewardiq/portfolio_monitor/monitor.py::_ROLLUP_SQL). The
# security columns matter only for a line without a registry company, which is grouped by its security.
_HELD_SQL = text("""
WITH held AS (
    SELECT h.portfolio_id, h.as_of_date, s.security_id, s.isin, s.asset_class, s.name,
           COALESCE(h.company_id, s.company_uuid) AS company_id, COALESCE(s.company_id, rs.company_id) AS universe_key,
           COALESCE(h.market_value_eur, 0) AS market_value_eur
    FROM unnest(CAST(:portfolio_ids AS text[]), CAST(:dates AS text[])) AS snap(portfolio_id, as_of_date)
    JOIN holdings h ON h.portfolio_id = snap.portfolio_id AND h.as_of_date = snap.as_of_date AND h.kind = 'portfolio'
    JOIN securities s ON s.security_id = h.security_id
    LEFT JOIN security_resolutions rs ON rs.security_id = s.security_id AND NOT rs.needs_review
), lines AS (
    SELECT portfolio_id, as_of_date, company_id, universe_key, MIN(security_id) AS security_id, MIN(isin) AS isin,
           MIN(asset_class) AS asset_class, MIN(name) AS name, SUM(market_value_eur) AS market_value_eur
    FROM held
    GROUP BY portfolio_id, as_of_date, company_id, universe_key, CASE WHEN company_id IS NULL THEN security_id END
)
SELECT l.portfolio_id, l.as_of_date, l.company_id::text, l.universe_key, l.security_id, l.isin, l.asset_class,
       COALESCE(co.name, lc.name, l.name), COALESCE(lc.sector, co.sector), COALESCE(lc.country, co.country),
       l.market_value_eur
FROM lines l
LEFT JOIN companies co ON co.id = l.company_id
LEFT JOIN legacy_companies lc ON lc.company_id = l.universe_key
""")


def held_lines(session: Session, snapshots: list[Snapshot]) -> dict[Snapshot, list[HeldLine]]:
    held: dict[Snapshot, list[HeldLine]] = {snapshot: [] for snapshot in snapshots}
    params = {"portfolio_ids": [s.portfolio_id for s in snapshots], "dates": [s.as_of for s in snapshots]}
    for portfolio_id, as_of, *line in session.execute(_HELD_SQL, params):
        held[Snapshot(portfolio_id, as_of)].append(HeldLine(*line))
    return held


def universe_keys(held: dict[Snapshot, list[HeldLine]]) -> set[str]:
    return {line.universe_key for lines in held.values() for line in lines if line.universe_key}


def _value(lines: list[HeldLine]) -> float:
    return sum(line.market_value_eur for line in lines)


def _position_key(line: HeldLine) -> str:
    if line.company_id:
        return line.company_id
    # before the universe company: an ETF import gives "US DOLLAR" one of its own
    if line.asset_class.lower() in _CASH_LIKE or is_cash(line):  # type: ignore[arg-type]  # reads three fields both have
        return CASH_KEY
    if line.universe_key:
        return f"universe:{line.universe_key}"
    return f"security:{line.security_id}"


def _sector(line: HeldLine) -> str:
    return "Unclassified" if line.sector == "Unknown" else sector_name(line.sector)  # the older company list writes "Unknown"


def _merge(parts: list[tuple[float, dict[str, Fact]]]) -> dict[str, Fact]:
    """The facts of one company from its universe keys, `(market value, facts)`, the largest key first."""
    if len(parts) == 1:
        return parts[0][1]
    merged: dict[str, Fact] = {}
    for _, facts in parts:
        merged = {**facts, **merged}
    for fact in _WEIGHTED:
        known = [(value, facts[fact]) for value, facts in parts if fact in facts and value > 0]
        if total := sum(value for value, _ in known):
            mean = sum(value * f.value for value, f in known) / total  # type: ignore[operator]
            merged[fact] = Fact(mean, any(f.simulated for _, f in known))
    return merged


def _company_position(key: str, lines: list[HeldLine], book: FactBook, as_of: str | None) -> tuple[PortfolioPosition, bool]:
    by_universe_key: dict[str | None, list[HeldLine]] = defaultdict(list)
    for line in lines:
        by_universe_key[line.universe_key].append(line)
    parts = [(_value(same), same[0]) for same in by_universe_key.values()]
    parts.sort(key=lambda part: (-part[0], part[1].universe_key or ""))
    facts = _merge([(value, book.of(line.universe_key, as_of)) for value, line in parts])
    largest = parts[0][1]
    position = PortfolioPosition(
        key=key, company_id=largest.company_id, universe_keys=[line.universe_key for _, line in parts if line.universe_key],
        name=largest.name, sector=_sector(largest),
        country=country_name(largest.country), region=region_of(largest.country), market_value_eur=_value(lines),
        **{name: fact.value for name, fact in facts.items()},
    )  # fmt: skip
    return position, any(fact.simulated for fact in facts.values())


def _cash_position(lines: list[HeldLine]) -> PortfolioPosition:
    """All cash-like lines together; it has no facts, so it never counts as covered."""
    return PortfolioPosition(key=CASH_KEY, name=CASH_NAME, sector=CASH_SECTOR, country=NOT_LINKED, region=NOT_LINKED,
                             market_value_eur=_value(lines))  # fmt: skip


def positions_of(lines: list[HeldLine], book: FactBook, as_of: str | None) -> tuple[list[PortfolioPosition], bool]:
    """The positions of `lines`, largest first, with the facts known on `as_of`, and whether one of them is simulated."""
    by_key: dict[str, list[HeldLine]] = defaultdict(list)
    for line in lines:
        by_key[_position_key(line)].append(line)
    cash = by_key.pop(CASH_KEY, None)
    companies = [_company_position(key, same, book, as_of) for key, same in by_key.items()]
    positions = [position for position, _ in companies] + ([_cash_position(cash)] if cash else [])
    return sorted(positions, key=lambda p: (-p.market_value_eur, p.name, p.key)), any(simulated for _, simulated in companies)


# --- portfolios ---


class PortfolioHead(NamedTuple):
    portfolio_id: str
    name: str
    tags: list[str]
    as_of: str | None  # its latest snapshot


def portfolio_heads(session: Session, portfolio_id: str = ALL, until: str | None = None) -> list[PortfolioHead]:
    """The portfolio `portfolio_id`, or every one for `all`, with the latest snapshot (on or before `until`)."""
    rows = session.execute(text("""
        SELECT p.portfolio_id, p.name, p.tags, l.as_of FROM portfolios p
        LEFT JOIN (SELECT portfolio_id, MAX(as_of_date) AS as_of FROM holdings
                   WHERE kind = 'portfolio' AND (CAST(:until AS text) IS NULL OR as_of_date <= :until) GROUP BY portfolio_id) l
               ON l.portfolio_id = p.portfolio_id
        WHERE :id = 'all' OR p.portfolio_id = :id ORDER BY p.portfolio_id"""), {"id": portfolio_id, "until": until})
    heads = [PortfolioHead(*row) for row in rows]
    if not heads and portfolio_id != ALL:
        raise UnknownPortfolio(portfolio_id)
    return heads


def portfolio_positions(dsn: str, portfolio_id: str) -> PortfolioPositions:
    """`GET /positions`: the latest snapshot of a portfolio, or of each for `all`. The facts of `all` are those known
    on the oldest of these snapshots, so no portfolio shows a fact from after its holdings."""
    with transaction(dsn) as session:
        heads = portfolio_heads(session, portfolio_id)
        snapshots = [Snapshot(h.portfolio_id, h.as_of) for h in heads if h.as_of]
        held = held_lines(session, snapshots)
        book = FactBook(session, universe_keys(held))
    as_of = min((s.as_of for s in snapshots), default=None)
    positions, simulated = positions_of([line for lines in held.values() for line in lines], book, as_of)
    one = None if portfolio_id == ALL else heads[0]
    return PortfolioPositions(
        portfolio_id=portfolio_id, name=one.name if one else "All portfolios",
        legal_entity=legal_entity_of(one.tags) if one else None, style=style_of(one.tags) if one else None,
        as_of=as_of, simulated=simulated, positions=positions,
    )  # fmt: skip
