"""The meetings of the Argus project Proxy USA (spec argus-project-screens, slice 4). The project says which companies, the
voting side (`arp.domains.stewardiq.public.project_meetings`) says how far their meetings are; only this router knows both.
Reads need a signed-in user, writes `analyst`. Nothing here casts a vote."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import settings_dep
from arp.api.routers.stewardship_voting import POLICY, Fact, FactIn, FreezeResult, MeetingFact, MeetingItem, _run
from arp.api.routers.stewardship_voting_reviews import VoteCorrections, get_corrections
from arp.config import Settings
from arp.db.session import require_dsn
from arp.domains.argus.projects import store
from arp.domains.stewardiq.public import project_meetings
from arp.stewardship.config_store import PolicyStore

PROJECT = "proxy-usa"
AHEAD = timedelta(days=90)
BACK = timedelta(days=365)
router = APIRouter(prefix=f"/api/argus/projects/{PROJECT}", tags=["argus"])
Step = Literal["done", "needs_you", "waiting"]


class MeetingSteps(BaseModel):
    filing: Step
    facts: Step
    recommendation: Step
    compared: Step
    released: Step


class ProjectMeeting(BaseModel):
    meeting_id: str
    company: str
    meeting_date: datetime | None
    cutoff_at: datetime | None
    items: int
    for_: int = Field(alias="for")
    against: int = Field(description="Withhold included.")
    abstain: int
    open: int = Field(description="Items without a direction.")
    facts_missing: int = Field(description="Facts the rules lack for the open items; 0 until the filing is read.")
    not_evaluated: int = Field(description="Items the active version of the guidelines was not applied to.")
    differs: int
    reasons_missing: int
    provider_received: bool
    steps: MeetingSteps
    released_at: datetime | None


class ProjectMeetings(BaseModel):
    meetings: list[ProjectMeeting]


class MeetingRelease(BaseModel):
    version: int
    released_at: datetime
    released_by: str


class MeetingFiling(BaseModel):
    document_id: str
    title: str
    form: str | None
    filed_at: date | None
    source_url: str | None


class DeviationReason(BaseModel):
    text: str
    by: str
    at: datetime


class MissingFact(BaseModel):
    fact_key: str
    director_name: str | None


class MeetingLine(BaseModel):
    item: MeetingItem
    direction: str | None
    open: bool
    providers: dict[str, str]
    differs: bool
    reason_missing: bool
    reason: DeviationReason | None
    missing: list[MissingFact]


class ProjectMeetingPage(ProjectMeeting):
    release: MeetingRelease | None
    document: MeetingFiling | None
    facts: list[MeetingFact]
    lines: list[MeetingLine]


class DeviationReasonIn(BaseModel):
    reason: str = Field(max_length=5000)


def _companies() -> list[str]:
    return store.get_project(PROJECT).universe


def _policy(settings: Settings) -> project_meetings.Policy:
    policies = PolicyStore(require_dsn(settings))
    version = policies.active_version(POLICY)
    return project_meetings.Policy(version, policies.content(POLICY, version))


@router.get("/meetings")
def list_project_meetings(
    until: date | None = None, past: bool = False, settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user),
) -> ProjectMeetings:  # fmt: skip
    """The meetings from today to `until` (default: 90 days ahead), or with `past` those of the last 365 days."""
    today = datetime.now(UTC).date()
    days = (today - BACK, today - timedelta(days=1)) if past else (today, until or today + AHEAD)
    found = _run(settings, project_meetings.list_meetings, require_dsn(settings), _companies(), days, _policy(settings).version)
    return ProjectMeetings(meetings=found)


@router.get("/meetings/{meeting_id}")
def get_project_meeting(meeting_id: str, settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> ProjectMeetingPage:
    page = _run(settings, project_meetings.meeting_page, require_dsn(settings), _companies(), meeting_id, _policy(settings).version)
    return ProjectMeetingPage(**page)


@router.post("/meetings/{meeting_id}/facts", response_model=Fact, status_code=201)
def post_meeting_fact(meeting_id: str, body: FactIn, settings: Settings = Depends(settings_dep),
                      principal: Principal = Depends(require_role("analyst"))) -> dict:  # fmt: skip
    """A missing fact with its passage in the filing; the meeting is evaluated again."""
    _run(settings, project_meetings.meeting_of, _companies(), meeting_id)
    return _run(settings, project_meetings.add_fact, meeting_id, body.model_dump(), _policy(settings), principal.user_id, principal.role)


@router.put("/meetings/{meeting_id}/reasons/{item_id}", response_model=DeviationReason)
def put_deviation_reason(meeting_id: str, item_id: str, body: DeviationReasonIn, settings: Settings = Depends(settings_dep),
                         principal: Principal = Depends(require_role("analyst"))) -> dict:  # fmt: skip
    """Why ARP differs from the voting provider on an item."""
    _run(settings, project_meetings.meeting_of, _companies(), meeting_id)
    return _run(settings, project_meetings.keep_reason, require_dsn(settings), meeting_id, item_id, body.reason, _policy(settings).version, principal.user_id)


@router.post("/meetings/{meeting_id}/release", response_model=FreezeResult)
def release_meeting(meeting_id: str, settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst"))) -> dict:
    """Freeze the meeting's recommendations for Proxy Desk."""
    _run(settings, project_meetings.meeting_of, _companies(), meeting_id)
    return _run(settings, project_meetings.release, require_dsn(settings), meeting_id, _policy(settings).version, principal.user_id)


@router.get("/corrections", response_model=VoteCorrections)
def get_project_corrections(settings: Settings = Depends(settings_dep), principal: Principal = Depends(current_user)) -> dict:
    """The proxy team's corrections at the meetings of the project's companies."""
    found = get_corrections(settings, principal)["corrections"]
    ours = _run(settings, project_meetings.meetings_of, _companies(), [c["meeting_id"] for c in found])
    return {"corrections": [c for c in found if c["meeting_id"] in ours]}
