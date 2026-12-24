"""Issuer War-Room routes (spec `stewardiq-issuer-war-room-design`): read-only, `viewer` through the router-level
`authorize` of `stewardship.py`."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from arp.api.auth import Principal, current_user
from arp.api.deps import settings_dep
from arp.config import Settings
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq import company_360, company_stewardship, issuer_needs, war_room
from arp.domains.stewardiq.desk.list_view import held_today
from arp.domains.stewardiq.tracker.by_company import meetings_by_company
from arp.domains.stewardiq.tracker.store import TrackerStore
from arp.domains.transition.public import barrier_scores, barrier_sectors
from arp.schemas.company_360 import Company360, IssuerNeeds
from arp.schemas.war_room import CompanyStewardship, IssuerMeetings, WarRoom, WarRoomIssuerHistory, WarRoomIssuerList
from arp.stewardship.config_store import PolicyStore
from arp.stewardship.programmes import ProgrammeLog

router = APIRouter(prefix="/api/stewardship", tags=["stewardship"])
# The orchestration that needs both domains lives here, not in either (CLAUDE.md "Keep features decoupled").
POLICY = "voting_guidelines"
_BARRIERS = war_room.Barriers(sectors=barrier_sectors, scores=barrier_scores)


def _uuid(raw: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw)
    except ValueError:
        raise HTTPException(422, "company_uuid must be a UUID") from None


def _run(settings: Settings, fn, *args):
    try:
        with transaction(require_dsn(settings)) as session:
            return fn(session, *args)
    except war_room.UnknownCompany as e:
        raise HTTPException(404, f"Unknown company {e}") from None


@router.get("/issuers", response_model=WarRoomIssuerList)
def list_issuers(q: str | None = None, settings: Settings = Depends(settings_dep)) -> dict:
    return {"issuers": _run(settings, war_room.issuers, q)}


@router.get("/issuers/{company_uuid}/warroom", response_model=WarRoom)
def get_war_room(company_uuid: str, settings: Settings = Depends(settings_dep)) -> dict:
    return _run(settings, war_room.war_room, _uuid(company_uuid), _BARRIERS)


@router.get("/issuers/{company_uuid}/history", response_model=WarRoomIssuerHistory, response_model_exclude_unset=True)
def get_history(company_uuid: str, kind: str = "all", settings: Settings = Depends(settings_dep)) -> dict:
    cuuid = _uuid(company_uuid)
    if kind not in war_room.KINDS:
        raise HTTPException(422, "kind must be one of: " + ", ".join(war_room.KINDS))
    return {"items": _run(settings, war_room.history, cuuid, kind)}


@router.get("/issuers/{company_uuid}/meetings", response_model=IssuerMeetings)
def get_meetings(company_uuid: str, settings: Settings = Depends(settings_dep)) -> dict:
    return {"meetings": _run(settings, war_room.meetings, _uuid(company_uuid))}


@router.get("/issuers/{company_uuid}/stewardship", response_model=CompanyStewardship)
def get_company_stewardship(company_uuid: str, settings: Settings = Depends(settings_dep)) -> dict:
    cuuid = _uuid(company_uuid)
    memberships = ProgrammeLog(require_dsn(settings)).memberships()
    return _run(settings, company_stewardship.company_stewardship, cuuid, memberships)


@router.get("/issuers/{company_uuid}/company-360", response_model=Company360)
def get_company_360(company_uuid: str, settings: Settings = Depends(settings_dep), user: Principal = Depends(current_user)) -> dict:
    """The next shareholder meeting with the vote we expect, our own votes against the open topics, what is planned."""
    cuuid, dsn = _uuid(company_uuid), require_dsn(settings)
    held = held_today(dsn) if "holdings_reader" in user.roles else None
    policies = PolicyStore(dsn)
    meetings = meetings_by_company(TrackerStore(dsn)).get(str(cuuid), [])
    return _run(settings, company_360.company_360, dsn, cuuid, held, policies.active_version(POLICY), meetings)


@router.get("/issuer-needs", response_model=IssuerNeeds)
def get_issuer_needs(settings: Settings = Depends(settings_dep), user: Principal = Depends(current_user)) -> dict:
    """The issuers of the Stewardship pane with what needs a person, most needs first."""
    dsn = require_dsn(settings)
    held = held_today(dsn) if "holdings_reader" in user.roles else None
    return _run(settings, issuer_needs.issuer_needs, dsn, held, meetings_by_company(TrackerStore(dsn)))


@router.get("/issuers/{company_uuid}/brief", response_class=Response,
            responses={200: {"content": {"text/markdown": {}}}})
def get_brief(company_uuid: str, settings: Settings = Depends(settings_dep)) -> Response:
    md = _run(settings, war_room.brief, _uuid(company_uuid), _BARRIERS)
    return Response(content=md, media_type="text/markdown; charset=utf-8")
