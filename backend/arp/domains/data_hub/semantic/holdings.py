"""`HoldingsSource`: portfolio snapshots joined to registry companies, and the portfolio maths of `arp.portfolio`
(weighted average, PCAF) applied to them, never re-implemented (spec agent-semantic-layer-ontology, Phase 2.2)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from uuid import UUID

from sqlalchemy import select

from arp.core.gics import sector_name
from arp.core.regions import country_name
from arp.db import models as m
from arp.db.postgres_models import SecurityModel
from arp.db.session import transaction
from arp.db.table_versions import kept
from arp.domains.data_hub.semantic.facts import DATAPOINT_TIER
from arp.platform.semantic import working
from arp.platform.semantic.ports import HoldingRow
from arp.portfolio import aggregation
from arp.portfolio.climate.metrics import compute_financed_emissions, load_issuer_values
from arp.schemas.portfolio import NOT_A_COMPANY, Holding, SecurityRef
from arp.storage.issuer_sectors import IssuerSectorStore
from arp.storage.postgres_portfolio_store import PostgresPortfolioStore, portfolio_directories


class _TierFilteredStore:
    """A PostgresPortfolioStore view whose data points keep only sources of the allowed trust tiers, so the PCAF maths runs
    unchanged on exactly the values the caller's trust floor admits."""

    def __init__(self, store, allowed_tiers: frozenset[str]) -> None:
        self._store = store
        self._sources = {src for src, tier in DATAPOINT_TIER.items() if tier in allowed_tiers}

    def load_field_observations(self, company_ids, field_id: str):
        history = self._store.load_field_observations(company_ids, field_id)
        return {cid: [o for o in observations if o.source in self._sources] for cid, observations in history.items()}

    def __getattr__(self, name):
        return getattr(self._store, name)


@kept
def _latest_rows(dsn: str) -> dict[str, list[HoldingRow]]:
    """The latest snapshot of every portfolio. All at once, so that one kept value answers for any choice of portfolios."""
    source = PortfolioHoldingsSource(dsn, PostgresPortfolioStore(dsn, IssuerSectorStore(dsn)))
    ids = source.portfolio_ids()
    rows: dict[str, list[HoldingRow]] = {pid: [] for pid in ids}
    for row in source.read_holdings(ids, None):
        rows[row.portfolio_id].append(row)
    return rows


class PortfolioHoldingsSource:
    """Reads the PostgresPortfolioStore the climate analytics read (default: the app's)."""

    def __init__(self, dsn: str | None = None, store=None) -> None:
        self.dsn = dsn
        self._store = store

    @property
    def store(self):
        if self._store is None:
            from arp.storage.factories import get_portfolio_store

            return get_portfolio_store()
        return self._store

    def portfolio_ids(self) -> list[str]:
        return sorted(p.portfolio_id for p in self.store.list_portfolios())

    def _snapshots(self, portfolio_ids: list[str], as_of: str | None) -> list[Holding]:
        store, out = self.store, []
        for pid in portfolio_ids:
            dates = [d for d in store.list_snapshot_dates(pid) if as_of is None or d <= as_of]
            if dates:
                out += store.load_snapshot(pid, dates[-1])
        return out

    def _company_uuids(self, universe_ids: set[str]) -> dict[str, str]:
        """universe (legacy) company id -> registry UUID, through the active `UNIVERSE` alias or the id itself."""
        out: dict[str, str] = {}
        spellings: dict[str, list[str]] = defaultdict(list)
        for u in universe_ids:
            spellings[u.upper()].append(u)
        with transaction(self.dsn) as s:
            for cid, value in s.execute(select(m.CompanyIdentifier.company_id, m.CompanyIdentifier.value).where(
                    m.CompanyIdentifier.scheme == m.IdScheme.UNIVERSE, m.CompanyIdentifier.valid_to.is_(None),
                    m.CompanyIdentifier.value.in_(spellings))):
                out.update(dict.fromkeys(spellings[value], str(cid)))
            for u in universe_ids - set(out):
                try:
                    uid = UUID(u)
                except ValueError:
                    continue
                if s.get(m.Company, uid) is not None:
                    out[u] = str(uid)
        return out

    def holdings(self, portfolio_ids: list[str], as_of: str | None) -> list[HoldingRow]:
        """Each portfolio's latest snapshot on or before `as_of` (latest overall when None)."""
        if as_of is not None:
            return self.read_holdings(portfolio_ids, as_of)
        latest = _latest_rows(self.store.dsn)
        return [row for pid in portfolio_ids for row in (latest[pid] if pid in latest else self.read_holdings([pid], None))]

    def read_holdings(self, portfolio_ids: list[str], as_of: str | None) -> list[HoldingRow]:
        holdings = self._snapshots(portfolio_ids, as_of)
        securities, companies = portfolio_directories(self.store, {h.security_id for h in holdings})
        universe = {s.company_id for s in securities.values() if s.company_id}
        uuids = self._company_uuids(universe)
        with transaction(self.dsn) as s:
            # a security linked to a registry company (company_uuid) is that company, whether or not a UNIVERSE alias exists
            linked = {sid: str(cid) for sid, cid in s.execute(
                select(SecurityModel.security_id, SecurityModel.company_uuid).where(
                    SecurityModel.security_id.in_({h.security_id for h in holdings}), SecurityModel.company_uuid.is_not(None)))}
            wanted = [UUID(u) for u in set(uuids.values()) | set(linked.values())]
            info = {str(c.id): c for c in s.execute(select(m.Company.id, m.Company.sector, m.Company.country).where(m.Company.id.in_(wanted)))}
        rows = []
        for h in holdings:
            sec = securities.get(h.security_id)
            cid = linked.get(h.security_id) or (uuids.get(sec.company_id) if sec and sec.company_id else None)
            company = info.get(cid) if cid else None
            # the older company list first, as the portfolio pages and the monitor read them: the registry calls Alphabet "Tech"
            listed = companies.get(sec.company_id) if sec and sec.company_id and sec.asset_class not in NOT_A_COMPANY else None
            sector = (listed and listed.sector) or (company and company.sector)
            country = (listed and listed.country) or (company and company.country)
            rows.append(HoldingRow(
                portfolio_id=h.portfolio_id, security_id=h.security_id, as_of_date=h.as_of_date,
                market_value_eur=h.market_value_eur or 0.0, company_uuid=cid,
                dimensions={
                    "portfolio_id": h.portfolio_id, "company_id": cid,
                    "sector": sector_name(sector) if sector else None,
                    "country": country_name(country) if country else None,
                    "currency": sec.currency if sec else h.currency, "asset_class": sec.asset_class if sec else None,
                },
            ))
        return rows

    def weighted_average(self, holdings: list[HoldingRow], values: list[float | None]) -> float | None:
        """`aggregation.aggregate`'s market-value weighted average over the given holdings, as one group;
        `values[i]` is holding i's value, already resolved as of that holding's own snapshot date."""
        if not holdings:
            return None
        hs = [Holding.model_construct(holder_id="*", kind="portfolio", security_id=str(i),
                                      as_of_date=h.as_of_date, market_value_eur=h.market_value_eur)
              for i, h in enumerate(holdings)]
        secs = {x.security_id: SecurityRef.model_construct(security_id=x.security_id, name=x.security_id,
                                                           asset_class="other", currency="EUR", company_id=x.security_id)
                for x in hs}
        per_holding = {str(i): v for i, v in enumerate(values) if v is not None}
        result = aggregation.aggregate(hs, secs, {}, group_by="portfolio_id", metric="weighted_avg_datapoint",
                                       as_of=max(h.as_of_date for h in holdings), data_point_values=per_holding)
        return result.rows[0].weighted_avg_value if result.rows else None

    def financed_emissions(
        self, holdings: list[HoldingRow], allowed_tiers: frozenset[str],
    ) -> Callable[[list[HoldingRow]], dict]:
        """`compute_financed_emissions` (PCAF) on the data points the floor admits, once per snapshot date so each
        holding's issuer data resolves as of its own snapshot; the parts are summed. Snapshots and issuer data are read
        here, once; the returned function computes the figures of any part of `holdings`."""
        store = self.store
        securities, _companies = portfolio_directories(store)
        filtered = _TierFilteredStore(store, allowed_tiers)
        issuers = {snap: load_issuer_values(filtered, securities, snap) for snap in sorted({h.as_of_date for h in holdings})}
        stored: dict[tuple[str, str, str], list[Holding]] = defaultdict(list)
        for pid, snap in sorted({(h.portfolio_id, h.as_of_date) for h in holdings}):
            for h in store.load_snapshot(pid, snap):
                stored[(h.portfolio_id, h.security_id, h.as_of_date)].append(h)

        def of(part: list[HoldingRow]) -> dict:
            keys = dict.fromkeys((h.portfolio_id, h.security_id, h.as_of_date) for h in part)
            total = {"financed_emissions_tco2e": 0.0, "covered_market_value_eur": 0.0, "uncovered_holding_count": 0}
            covered = simulated = 0
            inputs: dict[tuple[str, str], tuple] = {}  # per security and date, for the audit trail
            for snap in sorted({k[2] for k in keys}):
                real = [h for k in keys if k[2] == snap for h in stored[k]]
                figures = compute_financed_emissions(filtered, real, securities, as_of=snap, issuers=issuers[snap])
                for k in total:
                    total[k] += figures[k]
                evic, scope1, scope2, invented = issuers[snap]
                if working.recording():
                    ids = {h.security_id: securities[h.security_id].company_id for h in real if h.security_id in securities}
                    inputs |= {(sec, snap): (evic.get(cid), scope1.get(cid), scope2.get(cid)) for sec, cid in ids.items()}
                companies = {securities[h.security_id].company_id for h in real} & evic.keys() & scope1.keys() & scope2.keys()
                covered, simulated = covered + len(companies), simulated + len(companies & invented)
            return {**total, "covered_company_count": covered, "simulated_company_count": simulated, "inputs": inputs}

        return of
