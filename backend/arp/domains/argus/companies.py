"""Companies of the central register as an Argus flow holds them, and the ones held in a portfolio (step 1's list)."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from arp.argus.flows import safe_key
from arp.config import get_settings
from arp.db.companies import universe_keys
from arp.db.company_merge import not_merged_away
from arp.db.models import Company, CompanyIdentifier, IdScheme
from arp.db.origin_facts import activity_codes
from arp.db.postgres_models import HoldingModel, SecurityModel
from arp.schemas.common import CompanyRef


class HeldCompany(BaseModel):
    id: UUID
    name: str
    sector: str | None
    country: str | None


def held_companies(session: Session) -> list[HeldCompany]:
    """The companies at least one portfolio holds in its newest snapshot, by name. A holding names its company itself,
    else its security does, by central id or by universe id."""
    h, s = HoldingModel, SecurityModel
    newest = select(h.portfolio_id, func.max(h.as_of_date).label("day")).where(h.kind == "portfolio").group_by(h.portfolio_id).subquery()
    held = (
        select(func.coalesce(h.company_id, s.company_uuid, CompanyIdentifier.company_id))
        .join(newest, and_(h.kind == "portfolio", h.portfolio_id == newest.c.portfolio_id, h.as_of_date == newest.c.day))
        .outerjoin(s, s.security_id == h.security_id)
        .outerjoin(CompanyIdentifier, and_(
            CompanyIdentifier.scheme == str(IdScheme.UNIVERSE), CompanyIdentifier.valid_to.is_(None),
            CompanyIdentifier.value == func.upper(s.company_id)))
    )
    rows = session.scalars(select(Company).where(Company.id.in_(held), not_merged_away()).order_by(func.lower(Company.name)))
    return [HeldCompany(id=c.id, name=c.name, sector=c.sector, country=c.country) for c in rows]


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
