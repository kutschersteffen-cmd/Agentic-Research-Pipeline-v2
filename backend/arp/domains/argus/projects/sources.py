"""Which companies a project's sources stand for right now (spec argus-project-screens, decision 2). Only reads."""

from __future__ import annotations

import uuid

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from arp.db.models import CompanyIdentifier, IdScheme
from arp.db.postgres_models import HoldingModel, SecurityModel
from arp.domains.argus.companies import list_members
from arp.domains.argus.projects.model import ProjectSetup, Source

THEMES = "themes"  # the project Theme Lab hands its themes to: only there a theme waits until someone takes it


def source_companies(session: Session, source: Source) -> list[str]:
    """The registry ids of one source; none for a list that no longer exists."""
    if source.kind == "list":
        return [str(i) for i in list_members(session, source.id or "")]
    return source.company_ids


def bond_issuers(session: Session, security_ids: list[str]) -> dict[str, uuid.UUID]:
    """Security id -> the company of the register that issued it, for those that have one: named by the security, by its
    universe id, or by a holding of it."""
    s, h = SecurityModel, HoldingModel
    by_holding = select(h.company_id).where(h.security_id == s.security_id, h.company_id.is_not(None)).order_by(h.as_of_date.desc()).limit(1)
    rows = session.execute(
        select(s.security_id, func.coalesce(s.company_uuid, CompanyIdentifier.company_id, by_holding.scalar_subquery()))
        .outerjoin(CompanyIdentifier, and_(
            CompanyIdentifier.scheme == str(IdScheme.UNIVERSE), CompanyIdentifier.valid_to.is_(None),
            CompanyIdentifier.value == func.upper(s.company_id)))
        .where(s.security_id.in_(security_ids)))
    return {security_id: company for security_id, company in rows if company is not None}


def counts(project_id: str, setup: ProjectSetup, source: Source) -> bool:
    """Whether the source brings its companies to the project: in the project `themes` a theme does once it is taken."""
    return source.kind != "theme" or project_id != THEMES or source.id in setup.themes_taken


def members(session: Session, project_id: str, setup: ProjectSetup) -> list[str]:
    """The project's companies: those of every source in source order, then the issuers of the picked bonds, each once."""
    ids = [i for source in setup.sources if counts(project_id, setup, source) for i in source_companies(session, source)]
    if setup.bonds:
        issuers = bond_issuers(session, setup.bonds)
        ids += [str(issuers[b]) for b in setup.bonds if b in issuers]
    return list(dict.fromkeys(ids))
