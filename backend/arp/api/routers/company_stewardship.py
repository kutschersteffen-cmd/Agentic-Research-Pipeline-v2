"""Writing from the Stewardship page of a company (spec `company-stewardship-page`): objectives and contacts.
Analyst or higher, through the router-level `authorize`."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from arp.api.auth import Principal, current_user
from arp.api.deps import get_engagement_store, settings_dep
from arp.api.routers.engagement import StartEngagementRequest, open_engagement, registry_company
from arp.config import Settings
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq import contact_log
from arp.domains.stewardiq.company_stewardship import find_engagement, open_engagement_on
from arp.storage.postgres_engagement_store import PostgresEngagementStore

router = APIRouter(prefix="/api/engagement/companies/{ref}", tags=["engagement"])


class SetObjective(BaseModel):
    engagement_id: str
    objective_id: str


class LoggedContact(BaseModel):
    contact_id: str


def _company_of(settings: Settings, registry_id: UUID, engagement_id: str) -> str:
    with transaction(require_dsn(settings)) as session:
        company_id = find_engagement(session, registry_id, engagement_id)
    if company_id is None:
        raise HTTPException(404, "Engagement not found")
    return company_id


@router.post("/objectives", status_code=201)
def set_objective(
    ref: str, body: contact_log.ObjectiveIn, settings: Settings = Depends(settings_dep),
    store: PostgresEngagementStore = Depends(get_engagement_store),
) -> SetObjective:
    """Adds an objective to the engagement on its theme; without one it starts the engagement."""
    company = registry_company(settings, ref)
    with store.lock(company.stewardship_id):
        if body.engagement_id:
            company_id, engagement_id = _company_of(settings, company.registry_id, body.engagement_id), body.engagement_id
        else:
            with transaction(require_dsn(settings)) as session:
                found = open_engagement_on(session, company.registry_id, body.theme)
            company_id, engagement_id = found or (company.stewardship_id, open_engagement(store, company, StartEngagementRequest(theme=body.theme)))
        try:
            objective_id = contact_log.add_objective(store, company_id, engagement_id, body)
        except contact_log.EngagementClosed as e:
            raise HTTPException(409, str(e)) from None
    return SetObjective(engagement_id=engagement_id, objective_id=objective_id)


@router.post("/contacts", status_code=201)
def log_contact(
    ref: str, body: contact_log.ContactIn, settings: Settings = Depends(settings_dep),
    store: PostgresEngagementStore = Depends(get_engagement_store), principal: Principal = Depends(current_user),
) -> LoggedContact:
    company_id = _company_of(settings, registry_company(settings, ref).registry_id, body.engagement_id)
    try:
        return LoggedContact(contact_id=contact_log.log_contact(store, company_id, body, principal.name))
    except contact_log.EngagementClosed as e:
        raise HTTPException(409, str(e)) from None
