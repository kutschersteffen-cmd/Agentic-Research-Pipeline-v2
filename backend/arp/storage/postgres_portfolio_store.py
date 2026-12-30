"""The portfolio store (arp/storage/portfolio_store_factory.py builds it): portfolios, securities,
holdings snapshots and security resolutions in Postgres, and the side records
(groups, alert rules, holders, event logs, holdings revisions, observations: arp/storage/postgres_portfolio_records.py).
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Collection, Iterator, Mapping
from typing import NamedTuple
from uuid import UUID

from sqlalchemy.orm import Session

from arp.db.companies import company_for, normalise_identifier, registry_ids, resolve_company, universe_keys
from arp.db.company_merge import not_merged_away
from arp.db.engine import get_engine
from arp.db.models import Company, CompanyIdentifier, IdScheme
from arp.db.table_versions import kept
from arp.schemas.common import CompanyRef
from arp.schemas.portfolio import (
    Holding,
    HoldingKind,
    Portfolio,
    SecurityRef,
    SecurityResolution,
)
from arp.schemas.value_chain import LinkRule
from arp.storage.issuer_sectors import IssuerSectorStore, apply_master_all
from arp.storage.postgres_portfolio_records import PortfolioRecords, company_keys

Identifier = tuple[str, str]  # scheme, value


class HeldPosition(NamedTuple):
    place: int  # in the order of the holders and their snapshots
    holder_id: str
    kind: HoldingKind
    as_of_date: str
    weight_pct: float | None


class PostgresPortfolioStore(PortfolioRecords):
    """Portfolios, securities, companies, holdings snapshots and resolutions are relational; the side records
    (groups, rules, holders, logs, revisions, observations) are Postgres tables too."""

    def __init__(self, dsn: str, sectors: IssuerSectorStore | None = None) -> None:
        from sqlalchemy.orm import Session

        self._dsn = dsn
        self._engine = get_engine(dsn)
        self._Session = Session
        self._sectors = sectors  # the security master's sector codes, applied when companies are read

    @property
    def dsn(self) -> str:
        return self._dsn

    def _session(self):
        return self._Session(self._engine)

    # --- portfolios -----------------------------------------------------

    def save_portfolio(self, portfolio: Portfolio) -> None:
        from arp.db.postgres_models import PortfolioModel

        with self._session() as session:
            session.merge(
                PortfolioModel(portfolio_id=portfolio.portfolio_id, name=portfolio.name, tags=list(portfolio.tags))
            )
            session.commit()

    def get_portfolio(self, portfolio_id: str) -> Portfolio | None:
        from arp.db.postgres_models import PortfolioModel

        with self._session() as session:
            row = session.get(PortfolioModel, portfolio_id)
            return None if row is None else Portfolio(portfolio_id=row.portfolio_id, name=row.name, tags=list(row.tags))

    def list_portfolios(self) -> list[Portfolio]:
        from sqlalchemy import select

        from arp.db.postgres_models import PortfolioModel

        with self._session() as session:
            rows = session.scalars(select(PortfolioModel).order_by(PortfolioModel.portfolio_id)).all()
            return [Portfolio(portfolio_id=r.portfolio_id, name=r.name, tags=list(r.tags)) for r in rows]

    # --- securities -------------------------------------------------------

    def save_security(self, security: SecurityRef) -> None:
        from arp.db.postgres_models import SecurityModel

        with self._session() as session:
            company = company_for(session, isin=security.isin, universe_id=security.company_id)
            session.merge(
                SecurityModel(
                    security_id=security.security_id, isin=security.isin, name=security.name,
                    asset_class=security.asset_class, currency=security.currency, company_id=_text(company), company_uuid=company,
                )
            )
            session.commit()

    def get_security(self, security_id: str) -> SecurityRef | None:
        from arp.db.postgres_models import SecurityModel

        with self._session() as session:
            row = session.get(SecurityModel, security_id)
            return None if row is None else _security_from_row(row)

    def list_securities(self, security_ids: Collection[str] | None = None) -> list[SecurityRef]:
        wanted = None if security_ids is None else set(security_ids)
        return [s for s in _all_securities(self._dsn) if wanted is None or s.security_id in wanted]

    # --- companies: the registry (`companies`), known by its own id or an older one ---

    def save_company(self, company: CompanyRef) -> str:
        """The company of the registry `company` names, a new one when it names none. What the registry has stays; what it
        lacks is filled in. Returns its id."""
        with self._session() as session:
            known = registry_ids(session, [company.company_id]).get(company.company_id) or resolve_company(session, company).company_id
            if known is None:
                raise ValueError(f"the identifiers of {company.name!r} belong to different companies")
            row = session.get_one(Company, known)
            row.country, row.sector, row.isic_code = row.country or company.country, row.sector or company.sector, row.isic_code or company.isic_code
            session.commit()
            return str(row.id)

    def get_company(self, company_id: str) -> CompanyRef | None:
        return next(iter(self.list_companies([company_id])), None)

    def list_companies(self, company_ids: Collection[str] | None = None) -> list[CompanyRef]:
        """Every company, or those `company_ids` name."""
        listed = _all_companies(self._dsn)
        if company_ids is not None:
            wanted = set(company_ids)
            if older := wanted - {c.company_id for c in listed}:
                with self._session() as session:
                    wanted |= set(company_keys(session, older).values())
            listed = [c for c in listed if c.company_id in wanted]
        return apply_master_all(listed, self._sectors)

    # --- value-chain link rules -------------------------------------------

    @staticmethod
    def _subject(session: Session, subject: str) -> str:
        """`company:<id>` with the registry id of the company; any other subject as it is."""
        kind, _, ref = subject.partition(":")
        return f"company:{company_keys(session, [ref])[ref]}" if kind == "company" else subject

    def save_link_rule(self, subject: str, rule: LinkRule) -> None:
        from arp.db.postgres_models import LinkRuleModel

        with self._session() as session:
            session.merge(LinkRuleModel(subject=self._subject(session, subject), **rule.model_dump()))
            session.commit()

    def get_link_rule(self, subject: str) -> LinkRule | None:
        from arp.db.postgres_models import LinkRuleModel

        with self._session() as session:
            row = session.get(LinkRuleModel, self._subject(session, subject))
            return None if row is None else LinkRule(kind=row.kind, parts=row.parts, set_by=row.set_by, set_at=row.set_at)

    # --- security resolutions ----------------------------------------------

    def save_resolution(self, resolution: SecurityResolution) -> None:
        from arp.db.postgres_models import SecurityResolutionModel

        with self._session() as session:
            company = company_for(session, universe_id=resolution.company_id)
            session.merge(
                SecurityResolutionModel(
                    security_id=resolution.security_id, company_id=_text(company) or resolution.company_id, company_uuid=company,
                    confidence=resolution.confidence, method=resolution.method,
                    needs_review=resolution.needs_review, resolved_at=resolution.resolved_at,
                )
            )
            session.commit()

    def get_resolution(self, security_id: str) -> SecurityResolution | None:
        from arp.db.postgres_models import SecurityResolutionModel

        with self._session() as session:
            row = session.get(SecurityResolutionModel, security_id)
            return None if row is None else _resolution_from_row(row)

    def list_resolutions(self) -> dict[str, SecurityResolution]:
        """security_id -> its resolution, in one query."""
        from sqlalchemy import select

        from arp.db.postgres_models import SecurityResolutionModel

        with self._session() as session:
            return {r.security_id: _resolution_from_row(r) for r in session.scalars(select(SecurityResolutionModel))}

    def list_resolutions_needing_review(self) -> list[SecurityResolution]:
        from sqlalchemy import select

        from arp.db.postgres_models import SecurityResolutionModel

        with self._session() as session:
            rows = session.scalars(
                select(SecurityResolutionModel).where(SecurityResolutionModel.needs_review.is_(True))
            ).all()
            return [_resolution_from_row(r) for r in rows]

    # --- holdings snapshots -------------------------------------------------

    def save_snapshot(self, holder_id: str, as_of_date: str, holdings: list[Holding], *, kind: HoldingKind = "portfolio",
                      companies: Mapping[str, UUID] | None = None) -> None:
        """Replaces any existing rows for this exact (kind, holder_id,
        as_of_date) before inserting -- makes re-running an ingestion for
        the same date idempotent (matches PostgresPortfolioStore.save_snapshot's
        file-overwrite semantics) rather than accumulating duplicate rows.
        `companies`: the registry company by security id where it is known; the others are looked up.
        """
        from functools import cache

        from sqlalchemy import delete

        from arp.db.postgres_models import HoldingModel

        with self._session() as session:
            known = companies or {}
            company = cache(lambda key, scheme, isin: company_for(session, issuer_key=key, issuer_scheme=scheme, isin=isin))
            session.execute(
                delete(HoldingModel).where(
                    HoldingModel.kind == kind, HoldingModel.portfolio_id == holder_id, HoldingModel.as_of_date == as_of_date
                )
            )
            session.add_all(
                [
                    HoldingModel(
                        kind=h.kind, portfolio_id=h.holder_id, security_id=h.security_id, as_of_date=h.as_of_date,
                        isin=h.isin, issuer_key=h.issuer_key, issuer_scheme=h.issuer_scheme, source=h.source,
                        source_ref=h.source_ref, currency=h.currency, quantity=h.quantity, price=h.price,
                        market_value=h.market_value, fx_rate_to_eur=h.fx_rate_to_eur,
                        market_value_eur=h.market_value_eur, shares=h.shares, free_float=h.free_float,
                        weight_pct=h.weight_pct, company_id=known.get(h.security_id) or company(h.issuer_key, h.issuer_scheme, h.isin),
                    )
                    for h in holdings
                ]
            )
            session.commit()

    def load_snapshot(self, holder_id: str, as_of_date: str, *, kind: HoldingKind = "portfolio") -> list[Holding]:
        """One holder's holdings for *exactly* this date -- the
        relational equivalent of reading that one snapshot file, so it
        returns nothing for a date never pulled. Deliberately not routed
        through load_holdings_as_of, whose contract is the different
        "latest on or before" question."""
        from sqlalchemy import select

        from arp.db.postgres_models import HoldingModel

        with self._session() as session:
            rows = session.scalars(
                select(HoldingModel).where(
                    HoldingModel.kind == kind, HoldingModel.portfolio_id == holder_id, HoldingModel.as_of_date == as_of_date
                ).order_by(HoldingModel.id)  # the order the holdings were saved in
            ).all()
            return [_holding_from_row(r) for r in rows]

    def list_snapshot_dates(self, holder_id: str, *, kind: HoldingKind = "portfolio") -> list[str]:
        from sqlalchemy import select

        from arp.db.postgres_models import HoldingModel

        with self._session() as session:
            rows = session.scalars(
                select(HoldingModel.as_of_date)
                .where(HoldingModel.kind == kind, HoldingModel.portfolio_id == holder_id)
                .distinct()
                .order_by(HoldingModel.as_of_date)
            ).all()
            return list(rows)

    def held_by_identifier(self, day: str) -> Mapping[Identifier, list[HeldPosition]]:
        """The positions of every holder's latest snapshot on or before `day`, by each identifier of their issuer."""
        return _held_by_identifier(self._dsn, day)

    def latest_snapshot_date(self, holder_id: str, *, kind: HoldingKind = "portfolio") -> str | None:
        dates = self.list_snapshot_dates(holder_id, kind=kind)
        return dates[-1] if dates else None

    def all_snapshot_dates(self) -> list[str]:
        from sqlalchemy import select

        from arp.db.postgres_models import HoldingModel

        with self._session() as session:
            rows = session.scalars(
                select(HoldingModel.as_of_date)
                .where(HoldingModel.kind == "portfolio")
                .distinct()
                .order_by(HoldingModel.as_of_date)
            ).all()
            return list(rows)

    def _latest_snapshot_per_portfolio(self, as_of_date: str, portfolio_ids: list[str] | None):
        """Subquery of (portfolio_id, as_of_date) giving each portfolio's
        most recent snapshot date on or before `as_of_date` -- the SQL
        form of PostgresPortfolioStore.load_holdings_as_of's per-portfolio
        `max(d for d in dates if d <= as_of)`.

        This exists because portfolios are pulled on independent
        schedules, so the requested date is usually *not* a date every
        portfolio has. Matching `as_of_date` exactly (what this store did
        before) silently dropped every portfolio not pulled on that exact
        day and returned nothing at all for a date between snapshots --
        producing a smaller number, not an error, for the same holdings.

        `as_of_date` is an ISO-8601 string column, so `<=` compares
        lexicographically, which for that format is chronological order.
        """
        from sqlalchemy import func, select

        from arp.db.postgres_models import HoldingModel

        stmt = (
            select(
                HoldingModel.portfolio_id.label("portfolio_id"),
                func.max(HoldingModel.as_of_date).label("as_of_date"),
            )
            .where(HoldingModel.kind == "portfolio", HoldingModel.as_of_date <= as_of_date)
            .group_by(HoldingModel.portfolio_id)
        )
        if portfolio_ids:
            stmt = stmt.where(HoldingModel.portfolio_id.in_(portfolio_ids))
        return stmt.subquery()

    def _holdings_as_of_join(self, as_of_date: str, portfolio_ids: list[str] | None):
        """The join condition every as-of query shares: a holding row is
        in scope when its (portfolio_id, as_of_date) is that portfolio's
        latest snapshot on or before the requested date."""
        from arp.db.postgres_models import HoldingModel

        latest = self._latest_snapshot_per_portfolio(as_of_date, portfolio_ids)
        return latest, (HoldingModel.kind == "portfolio") & (HoldingModel.portfolio_id == latest.c.portfolio_id) & (
            HoldingModel.as_of_date == latest.c.as_of_date
        )

    def load_holdings_as_of(self, as_of_date: str, portfolio_ids: list[str] | None = None) -> list[Holding]:
        """Holdings across (optionally filtered) portfolios, using each
        portfolio's most recent snapshot on or before `as_of_date`
        (tests/test_portfolio_store_contract.py)."""
        from sqlalchemy import select

        from arp.db.postgres_models import HoldingModel

        latest, on_clause = self._holdings_as_of_join(as_of_date, portfolio_ids)
        with self._session() as session:
            rows = session.scalars(select(HoldingModel).join(latest, on_clause).order_by(HoldingModel.id)).all()
            return [_holding_from_row(r) for r in rows]

    def market_value_by_security(self, as_of_date: str) -> dict[str, float]:
        """Market value in EUR per security over `load_holdings_as_of`'s picks, summed in SQL (no Holding object per row)."""
        from sqlalchemy import func, select

        from arp.db.postgres_models import HoldingModel

        latest, on_clause = self._holdings_as_of_join(as_of_date, None)
        stmt = select(HoldingModel.security_id, func.sum(HoldingModel.market_value_eur)).join(latest, on_clause).group_by(HoldingModel.security_id)
        with self._session() as session:
            return {sid: float(total or 0.0) for sid, total in session.execute(stmt).all()}

    # --- the payoff: a real relational join ---

    def _dimension_column(self, dimension: str):
        """SQL expression for one of aggregation.DIMENSIONS, matching
        aggregation._dimension_value exactly -- including `company_name`'s
        fall back to the security's own name when the issuer hasn't been
        resolved yet, which is what keeps an unresolved security visible in
        a result instead of silently dropping out of it.
        """
        from sqlalchemy import func

        from arp.db.postgres_models import HoldingModel, SecurityModel

        columns = {
            "portfolio_id": HoldingModel.portfolio_id,
            "asset_class": SecurityModel.asset_class,
            "currency": SecurityModel.currency,
            "company_id": SecurityModel.company_id,
            "company_name": func.coalesce(Company.name, SecurityModel.name),
            "sector": Company.sector,
            "country": Company.country,
        }
        if dimension not in columns:
            raise ValueError(f"Unknown aggregation dimension: {dimension!r}. Valid: {tuple(columns)}")
        return columns[dimension]

    def aggregate_holdings_by(
        self,
        as_of_date: str,
        group_by: str,
        *,
        portfolio_ids: list[str] | None = None,
        security_filter: dict[str, str] | None = None,
    ) -> tuple[list[tuple[str | None, float, int]], float]:
        """Grouped market-value sums plus holding counts, and the grand
        total -- everything `aggregation.aggregate` needs for the
        `market_value_sum` metric, computed in one SQL statement over the
        holdings x securities x companies join instead of loading every
        JSONL snapshot into Python.

        This is what makes the relational backend worth configuring:
        `arp/portfolio/analytics.py::execute` routes through here when the
        configured store offers it.

        Returns rows ordered by group value, with NULL group values left as
        None for the caller to label -- `aggregation.aggregate` renders
        those as "(unresolved)" and this store does not duplicate that
        decision. The date is resolved per portfolio exactly as
        load_holdings_as_of resolves it.
        """
        from sqlalchemy import func, select

        from arp.db.postgres_models import HoldingModel, SecurityModel

        group_col = self._dimension_column(group_by)
        latest, on_clause = self._holdings_as_of_join(as_of_date, portfolio_ids)
        market_value = func.sum(HoldingModel.market_value_eur)
        stmt = (
            select(group_col, market_value, func.count())
            .join(latest, on_clause)
            # Outer joins, so a holding whose security or issuer is missing
            # still contributes to the total, grouped under "(unresolved)" rather than dropped.
            .outerjoin(SecurityModel, SecurityModel.security_id == HoldingModel.security_id)
            .outerjoin(Company, Company.id == SecurityModel.company_uuid)
        )
        for key, value in (security_filter or {}).items():
            stmt = stmt.where(self._dimension_column(key) == value)
        stmt = stmt.group_by(group_col).order_by(group_col)

        with self._session() as session:
            rows = [
                (key, round(float(total), 2), int(count)) for key, total, count in session.execute(stmt).all()
            ]
        return rows, round(sum(total for _key, total, _count in rows), 2)


@kept
def _all_securities(dsn: str) -> list[SecurityRef]:
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from arp.db.postgres_models import SecurityModel

    with Session(get_engine(dsn)) as session:
        return [_security_from_row(r) for r in session.scalars(select(SecurityModel).order_by(SecurityModel.security_id))]


@kept
def _all_companies(dsn: str) -> list[CompanyRef]:
    from sqlalchemy import cast, select
    from sqlalchemy.orm import Session
    from sqlalchemy.types import String

    of = CompanyIdentifier
    with Session(get_engine(dsn)) as session:
        ids: dict[tuple[UUID, str], str] = {}
        for company_id, scheme, value in session.execute(select(of.company_id, of.scheme, of.value).where(
                of.scheme.in_([IdScheme.TICKER, IdScheme.CIK]), of.valid_to.is_(None)).order_by(of.id)):
            ids.setdefault((company_id, scheme), value)
        rows = session.execute(select(Company.id, Company.name, Company.country, Company.sector, Company.isic_code)
                               .where(not_merged_away()).order_by(cast(Company.id, String)))
        return [CompanyRef(company_id=str(i), entity_id=i, name=name, country=country, sector=sector, isic_code=isic,
                           ticker=ids.get((i, IdScheme.TICKER)), cik=ids.get((i, IdScheme.CIK)))
                for i, name, country, sector, isic in rows]


@kept
def _held_by_identifier(dsn: str, day: str) -> dict[Identifier, list[HeldPosition]]:
    return positions_by_identifier(PostgresPortfolioStore(dsn), day)


def positions_by_identifier(store: PostgresPortfolioStore, day: str) -> dict[Identifier, list[HeldPosition]]:
    company_of = {s.security_id: s.company_id for s in store.list_securities()}
    holders = [(h.holder_id, h.kind) for h in store.list_holders()]  # plus portfolios without a holder record (ETF imports)
    holders += [(p.portfolio_id, "portfolio") for p in store.list_portfolios() if (p.portfolio_id, "portfolio") not in holders]
    out: dict[Identifier, list[HeldPosition]] = defaultdict(list)
    place = 0
    for holder_id, kind in holders:
        dates = [d for d in store.list_snapshot_dates(holder_id, kind=kind) if d <= day]
        for holding in store.load_snapshot(holder_id, dates[-1], kind=kind) if dates else []:
            place += 1
            for identifier in set(_issuer_identifiers(holding, company_of.get(holding.security_id))):
                out[identifier].append(HeldPosition(place, holder_id, kind, dates[-1], holding.weight_pct))
    return dict(out)


def _issuer_identifiers(holding: Holding, company_id: str | None) -> Iterator[Identifier]:
    if holding.isin:
        yield "ISIN", normalise_identifier("ISIN", holding.isin)
    if holding.issuer_key:
        scheme = holding.issuer_scheme or "LEI"  # INTERNAL: the id of our company record, as written
        yield scheme, holding.issuer_key if scheme == "INTERNAL" else normalise_identifier(scheme, holding.issuer_key)
    if company_id:
        yield "INTERNAL", company_id


def _holding_from_row(row) -> Holding:
    return Holding(
        holder_id=row.portfolio_id, kind=row.kind, security_id=row.security_id, as_of_date=row.as_of_date,
        isin=row.isin, issuer_key=row.issuer_key, issuer_scheme=row.issuer_scheme, source=row.source,
        source_ref=row.source_ref, currency=row.currency, quantity=row.quantity, price=row.price,
        market_value=row.market_value, fx_rate_to_eur=row.fx_rate_to_eur, market_value_eur=row.market_value_eur,
        shares=row.shares, free_float=row.free_float, weight_pct=row.weight_pct,
    )


def _security_from_row(row) -> SecurityRef:
    return SecurityRef(
        security_id=row.security_id, isin=row.isin, name=row.name, asset_class=row.asset_class,
        currency=row.currency, company_id=row.company_id,
    )


def _text(company_id: UUID | None) -> str | None:
    return None if company_id is None else str(company_id)


def _resolution_from_row(row) -> SecurityResolution:
    return SecurityResolution(
        security_id=row.security_id, company_id=row.company_id, confidence=row.confidence, method=row.method,
        needs_review=row.needs_review, resolved_at=row.resolved_at,
    )


def holdings_date_label(holdings: list[Holding], between: str = " to ") -> tuple[str, str]:
    """(label, newest date) of the snapshot dates the holdings really carry: "2026-10-31", or "2026-10-30 to
    2026-10-31" when portfolios were last loaded on different days. `load_holdings_as_of` takes each portfolio's
    own latest snapshot, so the date asked for is not the date of every row."""
    dates = sorted({h.as_of_date for h in holdings})
    return (dates[0] if len(dates) == 1 else f"{dates[0]}{between}{dates[-1]}"), dates[-1]


def portfolio_directories(
    store: PostgresPortfolioStore, security_ids: Collection[str] | None = None,
) -> tuple[dict[str, SecurityRef], dict[str, CompanyRef]]:
    """The (securities, companies) id -> reference lookups every caller
    that resolves holdings needs. One definition so a future filter,
    cache, or unresolved-company_id fallback lands everywhere at once
    rather than in whichever call site the author happened to open.
    `security_ids` reads only these securities and their companies.
    """
    securities = {s.security_id: s for s in (store.list_securities() if security_ids is None else store.list_securities(security_ids))}
    # A security loaded through holdings intake has no company of its own: its issuer, as the security master
    # resolved it, is its resolution. Without this an uploaded portfolio is one "(unresolved)" row everywhere.
    # shortcut: one lookup per security that has no company; a bulk read if uploaded securities reach the thousands.
    for sid, sec in securities.items():
        if sec.company_id is None:
            res = store.get_resolution(sid)
            if res is not None and res.company_id and not res.needs_review:
                securities[sid] = sec.model_copy(update={"company_id": res.company_id})
    listed = store.list_companies() if security_ids is None else store.list_companies({s.company_id for s in securities.values() if s.company_id})
    return securities, {c.company_id: c for c in listed}


def as_run_companies(store: PostgresPortfolioStore, companies: list[CompanyRef], securities: Collection[SecurityRef] | None = None) -> list[CompanyRef]:
    """The companies under the ids their runs and documents are filed under, which stay as they were: `isin_<ISIN>` of a
    security where that is an older id of the company, else its universe key. `securities`: when already read."""
    wanted = {c.company_id: c.entity_id for c in companies if c.entity_id}
    isins = {f"isin_{s.isin}": s.company_id for s in (store.list_securities() if securities is None else securities)
             if s.isin and s.company_id in wanted}
    with store._session() as session:
        by_isin = {str(company): key for key, company in sorted(registry_ids(session, isins).items(), reverse=True) if str(company) == isins[key]}
        keys = universe_keys(session, [i for key, i in wanted.items() if key not in by_isin])
    keys = {i: re.sub("^isin_(.*)", lambda isin: f"isin_{isin[1].upper()}", key.lower()) for i, key in keys.items()}  # an alias is stored in upper case
    return [c.model_copy(update={"company_id": by_isin.get(c.company_id) or keys[wanted[c.company_id]]})
            if c.company_id in wanted else c for c in companies]
