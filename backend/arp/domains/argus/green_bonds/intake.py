"""Writes a package into ARP: bonds and their issuers, pools, figures and dated lists. Writing the same package again changes
nothing; a changed figure becomes a new version, and a stored list is never changed."""

from __future__ import annotations

import uuid
from collections.abc import Iterable

from pydantic import BaseModel
from sqlalchemy import case, func, null, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from arp.db.company_merge import not_merged_away
from arp.db.green_bond_models import BondList, BondTerms, ImpactDocument, ImpactFigure, ImpactPool, ImpactPoolBond
from arp.db.models import Company
from arp.db.postgres_models import HoldingModel, PortfolioModel, SecurityModel
from arp.domains.argus.green_bonds.package import BondEntry, DocumentEntry, FigureEntry, ListEntry, Package, PoolEntry
from arp.domains.argus.projects.store import Conflict, Invalid

TERMS = ("coupon_pct", "issue_year", "maturity", "issue_size", "green_label", "source")


class Written(BaseModel):
    """What an import added. All zero when everything was there already."""

    issuers: int = 0
    bonds: int = 0
    pools: int = 0
    figures: int = 0
    documents: int = 0
    lists: int = 0


def _issuer_ids(session: Session, names: Iterable[str]) -> tuple[dict[str, uuid.UUID], int]:
    """Issuer name -> its company in the register, by exact name without regard to case; a missing one is added."""
    wanted = {n.lower(): n for n in names}
    rows = session.execute(select(func.lower(Company.name), Company.id).where(func.lower(Company.name).in_(wanted), not_merged_away()).order_by(Company.created_at.desc()))
    known = {name: company_id for name, company_id in rows}  # the oldest company of a name wins
    missing = {low: Company(name=name) for low, name in wanted.items() if low not in known}
    session.add_all(missing.values())
    session.flush()
    return {**known, **{low: company.id for low, company in missing.items()}}, len(missing)


def security_ids(session: Session, isins: Iterable[str]) -> dict[str, str]:
    """ISIN -> security id, for the bonds ARP knows."""
    rows = session.execute(select(SecurityModel.isin, SecurityModel.security_id).where(SecurityModel.isin.in_(set(isins))))
    return {isin: security_id for isin, security_id in rows}


def _known(ids: dict[str, str], isin: str) -> str:
    if isin not in ids:
        raise Invalid(f"ARP does not know the bond {isin}. Name it under bonds.")
    return ids[isin]


def _write_bonds(session: Session, bonds: list[BondEntry], issuers: dict[str, uuid.UUID]) -> int:
    known = security_ids(session, [b.isin for b in bonds])
    _refuse_another_currency(session, bonds)
    new = {b.isin: b for b in bonds if b.isin not in known}
    session.add_all(SecurityModel(
        security_id=b.isin, isin=b.isin, name=b.name, asset_class="corporate_bond", currency=b.currency, company_uuid=issuers[b.issuer.lower()])
        for b in new.values())
    session.flush()
    for bond in bonds:
        security_id = known.get(bond.isin, bond.isin)
        terms = session.get(BondTerms, security_id) or BondTerms(security_id=security_id)
        for key in TERMS:
            if (value := getattr(bond, key)) is not None:  # a list that leaves a term out does not delete it
                setattr(terms, key, value)
        session.add(terms)
    session.flush()
    return len(new)


def _refuse_another_currency(session: Session, bonds: list[BondEntry]) -> None:
    """A nominal in another currency than ARP holds for the bond would be converted with the wrong rate."""
    held = dict(session.execute(select(SecurityModel.isin, SecurityModel.currency).where(SecurityModel.isin.in_({b.isin for b in bonds}))).all())
    for bond in bonds:
        if held.get(bond.isin, bond.currency) != bond.currency:
            raise Invalid(f"ARP holds the bond {bond.isin} in {held[bond.isin]}, the file says {bond.currency}. Correct the file, or the bond in the security master.")


def _write_pools(session: Session, pools: list[PoolEntry], issuers: dict[str, uuid.UUID]) -> int:
    ids = security_ids(session, [b.isin for p in pools for b in p.bonds])
    added = 0
    for entry in pools:
        pool = session.get(ImpactPool, entry.pool_id)
        added += pool is None
        values = entry.model_dump(exclude={"issuer", "bonds", "pool_id"})
        pool = pool or ImpactPool(pool_id=entry.pool_id)
        for key, value in {**values, "company_id": issuers[entry.issuer.lower()]}.items():
            setattr(pool, key, value)
        session.add(pool)
        session.flush()
        for bond in entry.bonds:
            row = {"pool_id": entry.pool_id, "security_id": _known(ids, bond.isin), "relation": bond.relation, "note": bond.note}
            same = ImpactPoolBond.relation == bond.relation  # another relation than the one a person confirmed has to be confirmed again
            session.execute(insert(ImpactPoolBond).values(row).on_conflict_do_update(index_elements=["pool_id", "security_id"], set_={
                "relation": bond.relation, "note": bond.note, "confirmed_by": case((same, ImpactPoolBond.confirmed_by), else_=null()),
                "confirmed_at": case((same, ImpactPoolBond.confirmed_at), else_=null())}))
    return added


def write_figures(session: Session, figures: list[FigureEntry], by: str, in_arp: bool = False) -> int:
    """Adds what is new as the next version. A package is compared with what a package brought last: what somebody found on the page
    since then (`in_arp`) stands until the package itself says something else."""
    refs = {f.ref for f in figures}
    rows = session.scalars(select(ImpactFigure).where(ImpactFigure.ref.in_(refs)).order_by(ImpactFigure.version))
    newest: dict[str, tuple[int, FigureEntry | None]] = {}
    for row in rows:
        entry = FigureEntry.model_validate(row, from_attributes=True, extra="ignore")
        newest[row.ref] = (row.version, newest[row.ref][1] if row.changed_in_arp and not in_arp else entry)
    added = 0
    for figure in figures:
        version, stored = newest.get(figure.ref, (0, None))
        if stored == figure:
            continue
        session.add(ImpactFigure(**figure.model_dump(), version=version + 1, changed_in_arp=in_arp, added_by=by))
        newest[figure.ref] = (version + 1, figure)
        added += 1
    session.flush()
    return added


def _write_documents(session: Session, documents: list[DocumentEntry], by: str) -> int:
    added = 0
    for entry in documents:
        row = session.get(ImpactDocument, entry.document)
        added += row is None
        row = row or ImpactDocument(document=entry.document, added_by=by)
        for key, value in entry.model_dump(exclude={"document"}).items():
            setattr(row, key, value)
        session.add(row)
    session.flush()
    return added


def _refuse_a_changed_list(stored: list[HoldingModel], entry: ListEntry, ids: dict[str, str]) -> None:
    before = {h.security_id: (h.quantity, h.market_value_eur) for h in stored}
    if before != {_known(ids, p.isin): (p.nominal, p.market_value_eur) for p in entry.positions}:
        raise Conflict(f"ARP already holds another list of {entry.portfolio} for {entry.as_of_date}. A stored list is never changed.")


def write_list(session: Session, entry: ListEntry, by: str) -> bool:
    """Stores one dated list; false when it was there already."""
    isins = [p.isin for p in entry.positions]
    if len(set(isins)) != len(isins):
        raise Invalid("A bond stands in the list twice.")
    if sum(p.market_value_eur for p in entry.positions) > 1.001 * entry.volume_eur:
        raise Invalid("The bonds are worth more than the whole portfolio. Check the amount of the whole portfolio and its unit.")
    ids, day = security_ids(session, isins), entry.as_of_date.isoformat()
    stored = list(session.scalars(select(HoldingModel).where(
        HoldingModel.kind == "portfolio", HoldingModel.portfolio_id == entry.portfolio_id, HoldingModel.as_of_date == day)))
    if stored:
        _refuse_a_changed_list(stored, entry, ids)
        if session.get(BondList, (entry.portfolio_id, day)):
            return False
    if session.get(PortfolioModel, entry.portfolio_id) is None:
        session.add(PortfolioModel(portfolio_id=entry.portfolio_id, name=entry.portfolio, tags=[]))
        session.flush()
    if not stored:
        currencies = dict(session.execute(select(SecurityModel.security_id, SecurityModel.currency).where(SecurityModel.security_id.in_(ids.values()))).all())
        session.add_all(HoldingModel(
            kind="portfolio", portfolio_id=entry.portfolio_id, security_id=(security_id := _known(ids, p.isin)), as_of_date=day, isin=p.isin,
            source="green_bonds", currency=currencies[security_id], quantity=p.nominal, price=p.price, market_value_eur=p.market_value_eur,
            fx_rate_to_eur=entry.eur_per_unit.get(currencies[security_id]), weight_pct=100 * p.market_value_eur / entry.volume_eur)
            for p in entry.positions)
    session.add(BondList(
        portfolio_id=entry.portfolio_id, as_of_date=day, volume_eur=entry.volume_eur, eur_per_unit=entry.eur_per_unit, source=entry.source, added_by=by))
    session.flush()
    return True


def write_package(session: Session, package: Package, by: str) -> Written:
    issuers, new_issuers = _issuer_ids(session, [*(b.issuer for b in package.bonds), *(p.issuer for p in package.pools)])
    return Written(
        issuers=new_issuers, bonds=_write_bonds(session, package.bonds, issuers), pools=_write_pools(session, package.pools, issuers),
        figures=write_figures(session, package.figures, by), documents=_write_documents(session, package.documents, by),
        lists=sum(write_list(session, entry, by) for entry in package.lists))
