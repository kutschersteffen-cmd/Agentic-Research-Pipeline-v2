"""Companies of the central register as an Argus flow holds them, and the ones held in a portfolio (step 1's list)."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import Subquery, and_, func, select
from sqlalchemy.orm import Session

from arp.argus.flows import safe_key
from arp.config import get_settings
from arp.db.companies import universe_keys
from arp.db.company_merge import not_merged_away
from arp.db.models import Company, CompanyIdentifier, IdScheme
from arp.db.origin_facts import activity_codes
from arp.db.postgres_models import HoldingModel, PortfolioModel, SecurityModel
from arp.schemas.common import CompanyRef


class HeldCompany(BaseModel):
    id: UUID
    name: str
    sector: str | None
    country: str | None


class CompanyList(BaseModel):
    """An index or a portfolio whose companies step 1 can add together."""

    kind: Literal["portfolio", "index"]
    id: str
    name: str
    companies: int


def _held() -> Subquery:
    """Every (kind, holder, company) of each holder's newest snapshot. A holding names its company itself, else its
    security does, by central id or by universe id."""
    h, s = HoldingModel, SecurityModel
    newest = select(h.kind, h.portfolio_id, func.max(h.as_of_date).label("day")).group_by(h.kind, h.portfolio_id).subquery()
    return (
        select(h.kind, h.portfolio_id.label("holder"), func.coalesce(h.company_id, s.company_uuid, CompanyIdentifier.company_id).label("company"))
        .join(newest, and_(h.kind == newest.c.kind, h.portfolio_id == newest.c.portfolio_id, h.as_of_date == newest.c.day))
        .outerjoin(s, s.security_id == h.security_id)
        .outerjoin(CompanyIdentifier, and_(
            CompanyIdentifier.scheme == str(IdScheme.UNIVERSE), CompanyIdentifier.valid_to.is_(None),
            CompanyIdentifier.value == func.upper(s.company_id)))
        .distinct().subquery()
    )


def held_companies(session: Session) -> list[HeldCompany]:
    """The companies at least one portfolio holds in its newest snapshot, by name."""
    held = _held()
    ids = select(held.c.company).where(held.c.kind == "portfolio")
    rows = session.scalars(select(Company).where(Company.id.in_(ids), not_merged_away()).order_by(func.lower(Company.name)))
    return [HeldCompany(id=c.id, name=c.name, sector=c.sector, country=c.country) for c in rows]


def company_lists(session: Session) -> list[CompanyList]:
    """The indices and portfolios that hold at least one registered company, by name. A portfolio loaded from the public
    holdings of an index fund stands for that index."""
    held = _held()
    rows = session.execute(
        select(held.c.kind, held.c.holder, PortfolioModel.name, PortfolioModel.tags, func.count())
        .select_from(held).join(Company, and_(Company.id == held.c.company, not_merged_away()))
        .outerjoin(PortfolioModel, PortfolioModel.portfolio_id == held.c.holder)
        .group_by(held.c.kind, held.c.holder, PortfolioModel.name, PortfolioModel.tags))
    lists = [CompanyList(kind="index" if kind == "index" or any(t.startswith("source:") for t in tags or []) else "portfolio",
                         id=f"{kind}:{holder}", name=name or holder, companies=n) for kind, holder, name, tags, n in rows]
    return sorted(lists, key=lambda x: x.name.lower())


def list_members(session: Session, list_id: str) -> list[UUID]:
    """The registered companies of one of `company_lists`, by name; none for an unknown id."""
    kind, _, holder = list_id.partition(":")
    held = _held()
    ids = select(held.c.company).where(held.c.kind == kind, held.c.holder == holder)
    return list(session.scalars(select(Company.id).where(Company.id.in_(ids), not_merged_away()).order_by(func.lower(Company.name))))


def register_refs(session: Session, ids: list[UUID]) -> list[CompanyRef]:
    """The register's companies `ids` as flow companies, in that order; an unknown id is left out."""
    by_id = {c.id: c for c in session.scalars(select(Company).where(Company.id.in_(ids)))}
    known = [k for k in ids if k in by_id]
    filed = universe_keys(session, known)
    activities = activity_codes(known, min_pct=get_settings().sector_activity_min_pct, session=session)
    return [
        CompanyRef(
            company_id=safe_key(filed[k]), entity_id=k, name=by_id[k].name, country=by_id[k].country,
            sector=by_id[k].sector, isic_code=by_id[k].isic_code, activity_codes=activities.get(k, []),
            fiscal_year_end=by_id[k].fiscal_year_end, regimes=list(by_id[k].regimes or []))
        for k in known]
