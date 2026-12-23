"""The control of the engagement tracker (spec `outlook-tracker-control`): the meetings of the watched Outlook calendar against
the entries in Aladdin. Reading needs a viewer and everything else an analyst, through the router-level `authorize`; the
settings, which decide who gets mail, need an approver."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from arp.api.deps import settings_dep
from arp.api.routers.engagement_desk import DeskUser
from arp.config import Settings
from arp.domains.stewardiq.desk.engagement_actions import OptionalText, Text
from arp.domains.stewardiq.tracker import control, page
from arp.domains.stewardiq.tracker.meetings import TeamMember
from arp.domains.stewardiq.tracker.page import Actor, EntryDraft, TrackerPage
from arp.domains.stewardiq.tracker.store import ControlSettings, TrackerStore
from arp.job_runtime.jobs import enqueue

router = APIRouter(prefix="/api/engagement/tracker", tags=["engagement"])
Email = Annotated[str, Field(pattern=r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$", max_length=254)]
EmailOrNone = Annotated[str, Field(pattern=r"^$|^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$", max_length=254)]


class MemberIn(TeamMember):
    name: Text
    email: Email
    manager_email: EmailOrNone = ""


class SettingsIn(ControlSettings):
    team: list[MemberIn] = []


class TrackerEntryIn(BaseModel):
    subject: Annotated[Text, Field(max_length=500)]
    text: Annotated[Text, Field(max_length=100_000)]
    looked: bool = False  # after a try that may have worked: the person looked in Aladdin and the entry is not there


class LinkIn(BaseModel):
    entry_id: Annotated[Text, Field(max_length=200)]


class ReasonIn(BaseModel):
    reason: Annotated[Text, Field(max_length=500)]


class AssignIn(BaseModel):
    company_uuid: OptionalText = None
    lead: OptionalText = None


def actor(user: DeskUser = Depends(), settings: Settings = Depends(settings_dep)) -> Actor:
    return Actor(settings, TrackerStore(user.dsn), user.name)


@router.get("")
def get_tracker(who: Actor = Depends(actor)) -> TrackerPage:
    return page.tracker_page(who.settings, who.store)


@router.post("/check", status_code=202)
def check_now(who: Actor = Depends(actor)) -> TrackerPage:
    """The worker does it; the page shows `checking` until it is done."""
    if not control.set_up(who.settings):
        raise HTTPException(503, "Outlook and Aladdin are not set up yet.")
    if not page.tracker_page(who.settings, who.store).checking:
        who.store.note_check(started_at=page.now_iso())
        enqueue(who.store.dsn, "tracker_check", {})
    return page.tracker_page(who.settings, who.store)


@router.post("/meetings/{meeting_id}/assign")
def assign_meeting(meeting_id: str, body: AssignIn, who: Actor = Depends(actor)) -> TrackerPage:
    page.assign(who, meeting_id, body.company_uuid, body.lead)
    return page.tracker_page(who.settings, who.store)


@router.get("/meetings/{meeting_id}/draft")
def get_draft(meeting_id: str, who: Actor = Depends(actor)) -> EntryDraft:
    return page.draft(who, meeting_id)


@router.post("/meetings/{meeting_id}/entry", status_code=201)
def create_entry(meeting_id: str, body: TrackerEntryIn, who: Actor = Depends(actor)) -> TrackerPage:
    page.create_entry(who, meeting_id, body.subject, body.text, body.looked)
    return page.tracker_page(who.settings, who.store)


@router.post("/meetings/{meeting_id}/link")
def link_entry(meeting_id: str, body: LinkIn, who: Actor = Depends(actor)) -> TrackerPage:
    page.link(who, meeting_id, body.entry_id)
    return page.tracker_page(who.settings, who.store)


@router.post("/meetings/{meeting_id}/dismiss")
def dismiss_meeting(meeting_id: str, body: ReasonIn, who: Actor = Depends(actor)) -> TrackerPage:
    page.dismiss(who, meeting_id, body.reason)
    return page.tracker_page(who.settings, who.store)


@router.post("/meetings/{meeting_id}/reopen")
def reopen_meeting(meeting_id: str, who: Actor = Depends(actor)) -> TrackerPage:
    page.reopen(who, meeting_id)
    return page.tracker_page(who.settings, who.store)


@router.get("/settings")
def get_settings(who: Actor = Depends(actor)) -> ControlSettings:
    return who.store.settings()


@router.put("/settings")
def put_settings(body: SettingsIn, user: DeskUser = Depends(), who: Actor = Depends(actor)) -> ControlSettings:
    if not user.may_approve:
        raise HTTPException(403, "Only an approver changes who gets reminders.")
    names = [m.name.lower() for m in body.team]
    if len(set(names)) != len(names):
        raise HTTPException(422, "A person is named twice.")
    return who.store.put_settings(ControlSettings(**body.model_dump()))
