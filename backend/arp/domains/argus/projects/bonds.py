"""The bonds a project follows (spec argus-project-screens, decisions 25 and 27). ARP holds no green label for a bond, so a
person picks them among the bonds held; their figures come from the issuer's reports."""

from __future__ import annotations

import uuid
from calendar import monthrange
from collections import defaultdict
from datetime import UTC, date, datetime

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from arp.db.models import Company, Document
from arp.db.postgres_models import HoldingModel, PortfolioModel, SecurityModel
from arp.db.session import transaction
from arp.domains.argus.projects import store
from arp.domains.argus.projects.model import Project, ProjectSetup
from arp.domains.argus.projects.sources import bond_issuers
from arp.planning.doc_routing import with_same_kinds

BOND_CLASSES = ("corporate_bond", "government_bond")


class BondPortfolio(BaseModel):
    id: str
    name: str
    held_eur: float | None


class HeldBond(BaseModel):
    security_id: str
    name: str
    isin: str | None
    currency: str
    company_id: str | None = Field(description="Registry id of the issuer; null when the register does not know it.")
    issuer: str | None
    held_eur: float | None = Field(description="Market value in the newest holdings; null when a portfolio states none.")
    portfolios: list[BondPortfolio]


class LastReport(BaseModel):
    title: str
    published_at: date | None


class Bond(HeldBond):
    last_report: LastReport | None
    fiscal_year: int | None = Field(description="Calendar year of the issuer's latest fiscal year end; null without a known one.")
    report_due: date | None
    report_in: bool = Field(description="A report published after the latest fiscal year end is in ARP.")
    report_overdue: bool


class BondsOnOffer(BaseModel):
    bonds: list[HeldBond]


class Bonds(BaseModel):
    bonds: list[Bond]


class AcceptedYear(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fiscal_year: int = Field(ge=1990, le=2100)


# --- what is held ----------------------------------------------------------------------------------------------------


def _positions(session: Session) -> dict[str, list[BondPortfolio]]:
    """Security id -> the portfolios that hold the bond in their newest snapshot, by name."""
    h, s, p = HoldingModel, SecurityModel, PortfolioModel
    newest = select(h.portfolio_id, func.max(h.as_of_date).label("day")).where(h.kind == "portfolio").group_by(h.portfolio_id).subquery()
    rows = session.execute(
        select(h.security_id, h.portfolio_id, func.coalesce(p.name, h.portfolio_id).label("name"), h.market_value_eur)
        .join(newest, and_(h.portfolio_id == newest.c.portfolio_id, h.as_of_date == newest.c.day))
        .join(s, s.security_id == h.security_id).outerjoin(p, p.portfolio_id == h.portfolio_id)
        .where(h.kind == "portfolio", s.asset_class.in_(BOND_CLASSES)).order_by("name"))
    held: dict[str, list[BondPortfolio]] = defaultdict(list)
    for security_id, portfolio_id, name, value in rows:
        held[security_id].append(BondPortfolio(id=portfolio_id, name=name, held_eur=value))
    return held


def _total(portfolios: list[BondPortfolio]) -> float | None:
    values = [p.held_eur for p in portfolios]
    return None if not values or None in values else sum(values)  # a part of the sum would read as the whole


def _held_bonds(session: Session, positions: dict[str, list[BondPortfolio]], security_ids: list[str]) -> list[HeldBond]:
    securities = {s.security_id: s for s in session.scalars(select(SecurityModel).where(SecurityModel.security_id.in_(security_ids)))}
    issuers = bond_issuers(session, security_ids)
    names = dict(session.execute(select(Company.id, Company.name).where(Company.id.in_(set(issuers.values())))).all())
    return [HeldBond(
        security_id=i, name=s.name, isin=s.isin, currency=s.currency, company_id=str(issuers[i]) if i in issuers else None,
        issuer=names.get(issuers.get(i)), held_eur=_total(positions.get(i, [])), portfolios=positions.get(i, []))
        for i in security_ids if (s := securities.get(i))]


def bonds_on_offer() -> BondsOnOffer:
    """Every bond a portfolio holds now, by name."""
    with transaction() as session:
        positions = _positions(session)
        return BondsOnOffer(bonds=sorted(_held_bonds(session, positions, list(positions)), key=lambda b: b.name.lower()))


# --- the reports of the issuers --------------------------------------------------------------------------------------


def _on(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, monthrange(year, month)[1]))


def last_year_end(fiscal_year_end: str, today: date) -> date:
    """The latest fiscal year end (`MM-DD`) before today."""
    month, day = map(int, fiscal_year_end.split("-"))
    this_year = _on(today.year, month, day)
    return this_year if this_year < today else _on(today.year - 1, month, day)


def _months_after(day: date, months: int) -> date:
    years, month = divmod(day.month - 1 + months, 12)
    return _on(day.year + years, month + 1, day.day)


def _last_reports(session: Session, project: Project, company_ids: list[str]) -> dict[str, tuple[Document, date]]:
    """Company id -> its newest document of the project's kinds and that document's day: when it was published, else when
    ARP first saw it."""
    query = select(Document).where(Document.company_id.in_([uuid.UUID(i) for i in company_ids]))
    if project.document_kinds:
        query = query.where(Document.doc_type.in_([str(k) for k in with_same_kinds(project.document_kinds)]))
    newest: dict[str, tuple[Document, date]] = {}
    for doc in session.scalars(query.order_by(Document.first_seen_at)):
        day, key = doc.published_at or doc.first_seen_at.date(), str(doc.company_id)
        if key not in newest or day >= newest[key][1]:
            newest[key] = (doc, day)
    return newest


def _followed(bond: HeldBond, project: Project, year_end: str | None, report: tuple[Document, date] | None, today: date) -> Bond:
    ended = last_year_end(year_end, today) if year_end else None
    due = _months_after(ended, project.setup.report_due_months) if ended else None
    accepted = ended is not None and project.setup.reports_accepted.get(bond.security_id) == ended.year
    came = ended is not None and report is not None and report[1] > ended
    return Bond(
        **bond.model_dump(), last_report=LastReport(title=report[0].title, published_at=report[0].published_at) if report else None,
        fiscal_year=ended.year if ended else None, report_due=due, report_in=came,
        report_overdue=due is not None and due < today and not came and not accepted)


def project_bonds(project: Project, today: date | None = None) -> Bonds:
    """The picked bonds in the order they were picked, each with its holdings and the state of its issuer's report."""
    today = today or datetime.now(UTC).date()
    with transaction() as session:
        held = _held_bonds(session, _positions(session), project.setup.bonds)
        companies = [b.company_id for b in held if b.company_id]
        year_ends = {str(i): end for i, end in session.execute(
            select(Company.id, Company.fiscal_year_end).where(Company.id.in_([uuid.UUID(c) for c in companies])))}
        reports = _last_reports(session, project, companies)
        return Bonds(bonds=[_followed(b, project, year_ends.get(b.company_id), reports.get(b.company_id), today) for b in held])


def accept_without_report(project_id: str, security_id: str, fiscal_year: int, by: str) -> Project:
    """The bond is not overdue for this fiscal year, although no report came."""
    def picked(project: Project) -> None:
        if security_id not in project.setup.bonds:
            raise store.NotFound("The project does not follow this bond.")

    def change(stored: ProjectSetup) -> ProjectSetup:
        return stored.model_copy(update={"reports_accepted": {**stored.reports_accepted, security_id: fiscal_year}})

    return store.update_project(project_id, by, setup=change, require=picked)
