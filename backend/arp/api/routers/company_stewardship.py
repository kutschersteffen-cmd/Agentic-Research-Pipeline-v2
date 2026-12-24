"""Writing from the Stewardship page of a company (spec `company-stewardship-page`): objectives and contacts,
and its export as a file. Analyst or higher, through the router-level `authorize`."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, model_validator
from sqlalchemy.orm import Session

from arp.api.auth import Principal, current_user
from arp.api.deps import get_engagement_store, settings_dep
from arp.api.routers.engagement import StartEngagementRequest, open_engagement, registry_company
from arp.api.routers.standard_reports import MEDIA, Format, released_file
from arp.config import Settings
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq import contact_log, war_room
from arp.domains.stewardiq.case_studies.store import CaseStudies
from arp.domains.stewardiq.company_stewardship import company_stewardship, find_engagement, open_engagement_on
from arp.domains.stewardiq.desk import vote_gaps
from arp.domains.stewardiq.desk.engagement_actions import Desk
from arp.domains.stewardiq.desk.engagements import open_on_named_theme
from arp.reporting.standard.company_stewardship import contact_content, page_content
from arp.reporting.standard.content import prepare
from arp.schemas.war_room import CompanyStewardship, IssuerMeeting
from arp.stewardship.config_store import PolicyStore
from arp.stewardship.programmes import ProgrammeLog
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


def _open_on(session: Session, registry_id: UUID, theme: str) -> tuple[str, str] | None:
    """The company id and the open engagement on a theme: by its text, or because the desk calls the theme so."""
    if found := open_engagement_on(session, registry_id, theme):
        return found
    engagement_id = open_on_named_theme(session, str(registry_id), theme)
    return (find_engagement(session, registry_id, engagement_id), engagement_id) if engagement_id else None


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
                found = _open_on(session, company.registry_id, body.theme)
            company_id, engagement_id = found or (company.stewardship_id, open_engagement(store, company, StartEngagementRequest(theme=body.theme)))
        try:
            objective_id = contact_log.add_objective(store, company_id, engagement_id, body)
        except contact_log.EngagementClosed as e:
            raise HTTPException(409, str(e)) from None
    CaseStudies(store.dsn, store).after_change(engagement_id, "Goal set")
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


class AcknowledgedGap(BaseModel):
    item_id: str


@router.post("/vote-gaps", status_code=201)
def acknowledge_gap(
    ref: str, body: vote_gaps.GapIn, settings: Settings = Depends(settings_dep),
    store: PostgresEngagementStore = Depends(get_engagement_store), principal: Principal = Depends(current_user),
) -> AcknowledgedGap:
    """Explains a vote that went with management although a topic said otherwise (spec `company-360`, decision 10)."""
    company = registry_company(settings, ref)
    version = PolicyStore(require_dsn(settings)).active_version("voting_guidelines")
    return AcknowledgedGap(item_id=vote_gaps.acknowledge(Desk(store, principal.name), company.registry_id, body, version))


@router.post("/contacts/{contact_id}/answers")
def add_answers(
    ref: str, contact_id: str, body: contact_log.AnswersIn, settings: Settings = Depends(settings_dep),
    store: PostgresEngagementStore = Depends(get_engagement_store),
) -> LoggedContact:
    """Answers that came later, for questions of a stored contact that have none."""
    try:
        contact_log.add_answers(store, registry_company(settings, ref).registry_id, contact_id, body)
    except contact_log.NoSuchContact as e:
        raise HTTPException(404, str(e)) from None
    except (contact_log.EngagementClosed, contact_log.NoSuchQuestion) as e:
        raise HTTPException(409, str(e)) from None
    return LoggedContact(contact_id=contact_id)


PAGE_PARTS = {"objectives", "interactions", "votes"}
CONTACT_PARTS = {"points", "followed", "notes"}


class ExportRequest(BaseModel):
    """`names` adds the names of contact persons to either kind of file; without it they are left out."""

    format: Format
    parts: list[Literal["objectives", "interactions", "votes", "points", "followed", "notes", "names"]]
    contact_id: str | None = None

    @model_validator(mode="after")
    def _parts_fit(self) -> ExportRequest:
        chosen = set(self.parts) - {"names"}
        if not chosen:
            raise ValueError("Choose at least one part.")
        if not chosen <= (CONTACT_PARTS if self.contact_id else PAGE_PARTS):
            raise ValueError("These parts do not belong together.")
        if self.contact_id and self.format not in ("docx", "pdf"):
            raise ValueError("A contact is exported as Word or PDF.")
        return self


@router.post("/export", responses={200: {"content": {media: {} for media in MEDIA.values()}}}, response_class=Response)
def export(ref: str, body: ExportRequest, settings: Settings = Depends(settings_dep)) -> Response:
    """The Stewardship page, or one contact, as a file. Notes and names are in it only when they are asked for."""
    company = registry_company(settings, ref)
    memberships = ProgrammeLog(require_dsn(settings)).memberships()
    with transaction(require_dsn(settings)) as session:
        page = CompanyStewardship.model_validate(company_stewardship(session, company.registry_id, memberships))
        meetings = [IssuerMeeting.model_validate(m) for m in war_room.meetings(session, company.registry_id)]
    if body.contact_id:
        contact = next((c for c in page.contacts if c.contact_id == body.contact_id), None)
        if contact is None:
            raise HTTPException(404, "Contact not found.")
        content = contact_content(company.name, page, contact, set(body.parts))
        name = " ".join(filter(None, (company.name, "contact", contact.date)))
    else:
        content, name = page_content(company.name, page, meetings, set(body.parts)), f"{company.name} stewardship"
    return released_file(prepare(content, body.format), body.format, name)
