"""What the API and the command line ask of Green Bonds, each in one transaction."""

from __future__ import annotations

import uuid
from datetime import date

from pydantic import BaseModel, Field
from sqlalchemy import select

from arp.db.green_bond_models import BondList, BondTerms
from arp.db.models import Company
from arp.db.postgres_models import HoldingModel, PortfolioModel, SecurityModel
from arp.db.session import transaction
from arp.domains.argus.green_bonds import intake, reading
from arp.domains.argus.green_bonds.calculation import calculate, why_not_counted
from arp.domains.argus.green_bonds.comparison import ListComparison, compare
from arp.domains.argus.green_bonds.list_file import rates_from_prices, read_list
from arp.domains.argus.green_bonds.model import MEASURES, Figure, ImpactResult, Level, Relation, ReportState, Rules
from arp.domains.argus.green_bonds.package import ListEntry, Package
from arp.domains.argus.projects.sources import bond_issuers
from arp.domains.argus.projects.store import NotFound


class Portfolios(BaseModel):
    portfolios: list[reading.FollowedPortfolio]


class SavedCalculations(BaseModel):
    calculations: list[reading.SavedCalculation]


class ReportedFigure(Figure):
    not_counted: str | None = Field(description="Why the figure stays out of the calculation; null when it counts or is no measure of impact.")


class PoolOfBond(BaseModel):
    name: str
    level: Level
    report_state: ReportState
    relation: Relation
    figures: list[ReportedFigure]


class HeldOn(BaseModel):
    portfolio_id: str
    portfolio: str
    as_of_date: str
    nominal: float | None
    market_value_eur: float | None


class BondDetail(BaseModel):
    security_id: str
    isin: str | None
    name: str
    issuer: str | None
    currency: str
    coupon_pct: float | None = None
    issue_year: int | None = None
    maturity: str | None = None
    issue_size: float | None = None
    green_label: str | None = None
    source: str | None = None
    held: list[HeldOn]
    pools: list[PoolOfBond]


class NewList(BaseModel):
    """What the form asks for beside the file."""

    portfolio: str
    portfolio_id: str | None = None
    as_of_date: date
    volume_eur: float
    source: str | None = None


class AddedList(BaseModel):
    portfolio_id: str
    as_of_date: str
    already_there: bool
    new_bonds: int
    new_issuers: int


def import_package(package: Package, by: str) -> intake.Written:
    with transaction() as session:
        return intake.write_package(session, package, by)


def portfolios() -> Portfolios:
    with transaction() as session:
        return Portfolios(portfolios=reading.followed_portfolios(session))


def impact(portfolio_id: str, as_of_date: str, rules: Rules | None = None) -> ImpactResult:
    with transaction() as session:
        data = reading.calculation_input(session, portfolio_id, as_of_date, rules)
    return calculate(data)


def changes(portfolio_id: str, before: str, after: str) -> ListComparison:
    return compare(impact(portfolio_id, before), impact(portfolio_id, after))


def _reported(figure: Figure, rates: dict[str, float]) -> ReportedFigure:
    measured = figure.field in MEASURES
    return ReportedFigure(**figure.model_dump(), not_counted=why_not_counted(figure, Rules(), rates) if measured else None)


def bond(security_id: str) -> BondDetail:
    """The terms of a bond, where it is held, and every figure of the reports about it."""
    with transaction() as session:
        security = session.get(SecurityModel, security_id)
        if security is None:
            raise NotFound("ARP does not know this bond.")
        issuer = bond_issuers(session, [security_id]).get(security_id)
        terms = session.get(BondTerms, security_id)
        held = session.execute(
            select(HoldingModel, PortfolioModel.name, BondList.eur_per_unit)
            .join(BondList, (BondList.portfolio_id == HoldingModel.portfolio_id) & (BondList.as_of_date == HoldingModel.as_of_date))
            .join(PortfolioModel, PortfolioModel.portfolio_id == HoldingModel.portfolio_id)
            .where(HoldingModel.kind == "portfolio", HoldingModel.security_id == security_id)
            .order_by(HoldingModel.as_of_date.desc(), PortfolioModel.name)).all()
        links, pools = reading.pools_of(session, [security_id])
        needed = {f.reference_currency for p in pools.values() for f in p.figures if f.reference_currency}
        day, stated = (held[0][0].as_of_date, held[0][2]) if held else (date.today().isoformat(), {})
        rates = reading.with_average_rates(stated, needed, int(day[:4]))
        return BondDetail(
            security_id=security_id, isin=security.isin, name=security.name, currency=security.currency,
            issuer=session.get_one(Company, issuer).name if issuer else None,
            **({key: getattr(terms, key) for key in intake.TERMS} if terms else {}),
            held=[HeldOn(portfolio_id=h.portfolio_id, portfolio=name, as_of_date=h.as_of_date, nominal=h.quantity, market_value_eur=h.market_value_eur)
                  for h, name, _ in held],
            pools=[PoolOfBond(
                **pools[link.pool_id].model_dump(include={"name", "level", "report_state"}), relation=link.relation,
                figures=[_reported(f, rates) for f in pools[link.pool_id].figures]) for link in links.get(security_id, [])])


def add_list(new: NewList, sheet: list[tuple[int, dict]], by: str) -> AddedList:
    """Stores a dated list from a sheet. Bonds and issuers ARP does not know yet are added with it."""
    file = read_list(sheet)
    portfolio_id = new.portfolio_id or new.portfolio.strip()
    entry = ListEntry(
        portfolio_id=portfolio_id, portfolio=new.portfolio, as_of_date=new.as_of_date, volume_eur=new.volume_eur,
        eur_per_unit=rates_from_prices(file), source=new.source, positions=file.positions)
    written = import_package(Package(bonds=file.bonds, lists=[entry]), by)
    return AddedList(
        portfolio_id=portfolio_id, as_of_date=new.as_of_date.isoformat(), already_there=written.lists == 0, new_bonds=written.bonds, new_issuers=written.issuers)


def save_calculation(portfolio_id: str, as_of_date: str, by: str) -> reading.SavedCalculation:
    with transaction() as session:
        return reading.save_calculation(session, portfolio_id, as_of_date, by)


def saved_calculations(portfolio_id: str) -> SavedCalculations:
    with transaction() as session:
        return SavedCalculations(calculations=reading.saved_calculations(session, portfolio_id))


def checked_calculation(calculation_id: uuid.UUID) -> reading.CheckedCalculation:
    with transaction() as session:
        return reading.checked_calculation(session, calculation_id)
