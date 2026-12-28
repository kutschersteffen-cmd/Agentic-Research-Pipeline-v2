"""Reads what a calculation needs from the database, and the saved calculations."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from arp.db.green_bond_models import (
    BondList,
    BondTerms,
    ImpactCalculation,
    ImpactDocument,
    ImpactFigure,
    ImpactFigureCheck,
    ImpactPool,
    ImpactPoolBond,
)
from arp.db.models import Company
from arp.db.postgres_models import HoldingModel, PortfolioModel, SecurityModel
from arp.domains.argus.green_bonds.calculation import calculate
from arp.domains.argus.green_bonds.estimate import FullResult, full_result
from arp.domains.argus.green_bonds.model import MEASURES, BondPool, CalculationInput, Figure, Pool, Position, Rules
from arp.domains.argus.green_bonds.rulebook import WRONG
from arp.domains.argus.projects.sources import bond_issuers
from arp.domains.argus.projects.store import NotFound
from arp.normalise import fx


class ListDate(BaseModel):
    as_of_date: str
    bonds: int
    volume_eur: float
    source: str | None


class FollowedPortfolio(BaseModel):
    portfolio_id: str
    name: str
    dates: list[ListDate] = Field(description="Newest first.")


class SavedCalculation(BaseModel):
    calculation_id: uuid.UUID
    as_of_date: str
    saved_by: str
    saved_at: datetime
    released_by: str | None = None
    released_at: datetime | None = None
    avoided: float
    per_million: float


class CheckedCalculation(SavedCalculation):
    result: FullResult
    same_again: bool = Field(description="Calculating again from the saved inputs gives exactly the saved result, lines beside the total and doubts aside.")


def followed_portfolios(session: Session) -> list[FollowedPortfolio]:
    """The portfolios with at least one dated list, by name."""
    counted = select(HoldingModel.portfolio_id, HoldingModel.as_of_date, func.count().label("bonds")).where(
        HoldingModel.kind == "portfolio").group_by(HoldingModel.portfolio_id, HoldingModel.as_of_date).subquery()
    rows = session.execute(
        select(BondList, PortfolioModel.name, counted.c.bonds)
        .join(PortfolioModel, PortfolioModel.portfolio_id == BondList.portfolio_id)
        .join(counted, (counted.c.portfolio_id == BondList.portfolio_id) & (counted.c.as_of_date == BondList.as_of_date))
        .order_by(PortfolioModel.name, BondList.as_of_date.desc()))
    found: dict[str, FollowedPortfolio] = {}
    for entry, name, bonds in rows:
        portfolio = found.setdefault(entry.portfolio_id, FollowedPortfolio(portfolio_id=entry.portfolio_id, name=name, dates=[]))
        portfolio.dates.append(ListDate(as_of_date=entry.as_of_date, bonds=bonds, volume_eur=entry.volume_eur, source=entry.source))
    return list(found.values())


def _newest(session: Session, pool_ids: set[str]) -> list[ImpactFigure]:
    newest = select(ImpactFigure).where(ImpactFigure.pool_id.in_(pool_ids)).distinct(ImpactFigure.ref).order_by(ImpactFigure.ref, ImpactFigure.version.desc())
    return sorted(session.scalars(newest), key=lambda f: f.figure_id)


def _rejected_parts(session: Session, pool_ids: set[str]) -> dict[str, dict[str, dict[str, float]]]:
    """Pool id -> field -> unit -> the uses and regions a person rejected. Without them the other parts would take their money."""
    found: dict[str, dict[str, dict[str, float]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
    for row in _newest(session, pool_ids):
        if row.field in ("use_of_proceeds", "project_region") and row.value and row.unit and (row.left_out or "").startswith(WRONG):
            found[row.pool_id][row.field][row.unit] += row.value
    return found


def current_figures(session: Session, pool_ids: set[str]) -> dict[str, list[Figure]]:
    """Pool id -> the newest version of each of its figures."""
    rows = _newest(session, pool_ids)
    checks = session.scalars(select(ImpactFigureCheck).where(ImpactFigureCheck.ref.in_([r.ref for r in rows])).order_by(ImpactFigureCheck.check_id))
    last = {(c.ref, c.version, c.outcome): c for c in checks}
    found: dict[str, list[Figure]] = defaultdict(list)
    for row in rows:
        if row.field not in MEASURES and (row.left_out or "").startswith(WRONG):
            continue  # a person did not find it on the page, and no reason would say so beside a split or a statement
        confirmed, looked = (last.get((row.ref, row.version, outcome)) for outcome in ("confirmed", "looked_again"))
        found[row.pool_id].append(Figure.model_validate(row, from_attributes=True).model_copy(update={
            "confirmed_by": confirmed.checked_by if confirmed else None, "second_look": looked.note if looked else None}))
    return found


def pools_of(session: Session, security_ids: list[str]) -> tuple[dict[str, list[BondPool]], dict[str, Pool]]:
    """The pools of each bond, and those pools with their current figures."""
    links: dict[str, list[BondPool]] = defaultdict(list)
    for link in session.scalars(select(ImpactPoolBond).where(ImpactPoolBond.security_id.in_(security_ids)).order_by(ImpactPoolBond.pool_id)):
        links[link.security_id].append(BondPool(pool_id=link.pool_id, relation=link.relation))
    ids = {link.pool_id for of_bond in links.values() for link in of_bond}
    figures, rejected = current_figures(session, ids), _rejected_parts(session, ids)
    rows = session.scalars(select(ImpactPool).where(ImpactPool.pool_id.in_(ids)))
    issued: dict[str, dict[str, float]] = defaultdict(dict)
    for pool_id, currency, size in session.execute(
            select(ImpactPoolBond.pool_id, SecurityModel.currency, func.sum(BondTerms.issue_size))
            .join(SecurityModel, SecurityModel.security_id == ImpactPoolBond.security_id).join(BondTerms, BondTerms.security_id == ImpactPoolBond.security_id)
            .where(ImpactPoolBond.pool_id.in_(ids), ImpactPoolBond.relation == "covers", BondTerms.issue_size.is_not(None))
            .group_by(ImpactPoolBond.pool_id, SecurityModel.currency)):
        issued[pool_id][currency] = size
    return links, {p.pool_id: Pool(
        pool_id=p.pool_id, name=p.name, level=p.level, report_state=p.report_state, allocated_share=p.allocated_share, issued=issued[p.pool_id], figures=figures.get(p.pool_id, []), rejected=rejected.get(p.pool_id, {}))
        for p in rows}


def currencies_of(pools: dict[str, Pool]) -> set[str]:
    """What the figures of the reports relate to, and what the bonds of the reports were issued in, held or not."""
    return {f.reference_currency for p in pools.values() for f in p.figures if f.reference_currency} | {c for p in pools.values() for c in p.issued}


def with_average_rates(stated: dict[str, float], needed: set[str], year: int) -> dict[str, float]:
    """The list's own rates; a currency only a report uses falls back to the ECB's average of the year, or of the year before."""
    rates = {"EUR": 1.0, **stated}
    for currency in sorted(needed - set(rates)):
        average = fx.rate(currency, "EUR", year) or fx.rate(currency, "EUR", year - 1)
        if average:
            rates[currency] = average.rate
    return rates


def calculation_input(session: Session, portfolio_id: str, as_of_date: str, rules: Rules | None = None) -> CalculationInput:
    entry = session.get(BondList, (portfolio_id, as_of_date))
    if entry is None:
        raise NotFound(f"ARP has no list of this portfolio for {as_of_date}.")
    rows = session.execute(
        select(HoldingModel, SecurityModel).join(SecurityModel, SecurityModel.security_id == HoldingModel.security_id)
        .where(HoldingModel.kind == "portfolio", HoldingModel.portfolio_id == portfolio_id, HoldingModel.as_of_date == as_of_date)
        .order_by(HoldingModel.market_value_eur.desc(), SecurityModel.name, HoldingModel.security_id)).all()
    ids = [s.security_id for _, s in rows]
    issuers = bond_issuers(session, ids)
    names = dict(session.execute(select(Company.id, Company.name).where(Company.id.in_(set(issuers.values())))).all())
    sizes = dict(session.execute(select(BondTerms.security_id, BondTerms.issue_size).where(BondTerms.security_id.in_(ids))).all())
    links, pools = pools_of(session, ids)
    needed = {s.currency for _, s in rows} | currencies_of(pools)
    return CalculationInput(
        portfolio_id=portfolio_id, portfolio=session.get_one(PortfolioModel, portfolio_id).name, as_of_date=as_of_date, volume_eur=entry.volume_eur,
        eur_per_unit=with_average_rates(entry.eur_per_unit, needed, int(as_of_date[:4])), pools=pools, rules=rules or Rules(goals=True, stages=True, at_most_all=True),
        positions=[Position(
            security_id=s.security_id, isin=s.isin, name=s.name, issuer=names.get(issuers.get(s.security_id)), currency=s.currency,
            nominal=h.quantity or 0, issue_size=sizes.get(s.security_id), market_value_eur=h.market_value_eur or 0, pools=links.get(s.security_id, [])) for h, s in rows])


def _saved(row: ImpactCalculation) -> SavedCalculation:
    total = row.result["totals"]["ghg_avoided"]
    return SavedCalculation(
        calculation_id=row.calculation_id, as_of_date=row.as_of_date, saved_by=row.saved_by, saved_at=row.saved_at,
        released_by=row.released_by, released_at=row.released_at,
        avoided=total["amount"], per_million=total["per_million"])


def save_calculation(session: Session, portfolio_id: str, as_of_date: str, by: str) -> SavedCalculation:
    data = calculation_input(session, portfolio_id, as_of_date)
    data.report_dates = dict(session.execute(select(ImpactDocument.document, ImpactDocument.dated).where(
        ImpactDocument.document.in_({f.document for p in data.pools.values() for f in p.figures}))).all())
    row = ImpactCalculation(
        portfolio_id=portfolio_id, as_of_date=as_of_date, inputs=data.model_dump(mode="json"), result=full_result(data).model_dump(mode="json"), saved_by=by)
    session.add(row)
    session.flush()
    session.refresh(row)
    return _saved(row)


def saved_calculations(session: Session, portfolio_id: str) -> list[SavedCalculation]:
    rows = session.scalars(select(ImpactCalculation).where(ImpactCalculation.portfolio_id == portfolio_id).order_by(ImpactCalculation.saved_at.desc()))
    return [_saved(r) for r in rows]


def as_saved(session: Session, calculation_id: uuid.UUID) -> CheckedCalculation:
    """A saved calculation for a file that leaves ARP: every line as it was saved, none by today's rules."""
    checked, row = checked_calculation(session, calculation_id), session.get_one(ImpactCalculation, calculation_id)
    if row.result.get("estimates"):  # an older one can hold lines of another shape, and gets no investor report
        checked.result = FullResult.model_validate(row.result)
    return checked


def checked_calculation(session: Session, calculation_id: uuid.UUID) -> CheckedCalculation:
    """A saved calculation, calculated once more from its saved inputs. The lines beside the total and the doubts are not
    part of the saved result: they always follow today's rules, so a calculation saved before a rule existed still opens."""
    row = session.get(ImpactCalculation, calculation_id)
    if row is None:
        raise NotFound("ARP has no such calculation.")
    data = CalculationInput.model_validate(row.inputs)
    again = full_result(data) if row.result.get("estimates") else FullResult(**calculate(data).model_dump())
    result = FullResult.model_validate({**row.result, "derived": again.derived})
    today = {b.security_id: b for b in again.bonds}
    for bond in (b for b in result.bonds if b.security_id in today):
        bond.doubtful, bond.share_open = today[bond.security_id].doubtful, today[bond.security_id].share_open
    return CheckedCalculation(**_saved(row).model_dump(), result=result, same_again=again == result)
