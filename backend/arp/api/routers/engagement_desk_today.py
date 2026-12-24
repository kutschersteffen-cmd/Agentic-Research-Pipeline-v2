"""The Engagement Desk (spec `engagement-desk`, slice 5): Today, the search, and what the page Log contact reads and stores.
Reading needs a viewer and everything else an analyst, through the router-level `authorize`."""

from __future__ import annotations

import asyncio
from datetime import date as Day
from functools import partial
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field, StringConstraints

from arp.api.deps import get_llm_client, read_capped, settings_dep
from arp.api.inbox.records import drafts_sent_back
from arp.api.routers.engagement_desk import DeskUser
from arp.api.routers.engagement_desk_engagements import Engagements
from arp.config import Settings
from arp.core.errors import NotConfigured
from arp.domains.stewardiq.desk import meetings, proposals
from arp.domains.stewardiq.desk.calendars import Calendars
from arp.domains.stewardiq.desk.engagement_actions import Text
from arp.domains.stewardiq.desk.engagements import today
from arp.domains.stewardiq.desk.goal_votes import votes_to_check
from arp.domains.stewardiq.desk.search import Found, search
from arp.domains.stewardiq.desk.today import LoadedCalendar, Today, Viewer, load_calendar, today_page
from arp.platform.llm.base import LLMClient

router = APIRouter(prefix="/api/engagement/desk", tags=["engagement"])
MAX_TEXT = 200_000  # characters; far more than the notes or the statement of one meeting


class ModelState(BaseModel):
    ready: bool


class VotesToCheck(BaseModel):
    engagement_ids: list[str]


class NotesIn(BaseModel):
    company_uuid: str
    notes: Annotated[Text, Field(max_length=MAX_TEXT)]
    date: Day | None = None  # of the contact, so that `next Friday` can be read


class MeetingText(BaseModel):
    text: Annotated[str, Field(max_length=MAX_TEXT)]


class MeetingQuestions(BaseModel):
    questions: list[str]


class MeetingToRead(BaseModel):
    company_uuid: str
    questions: list[Annotated[str, Field(max_length=5000)]] = []
    statement: Annotated[str, Field(max_length=MAX_TEXT)] = ""
    answers: Annotated[str | None, Field(max_length=MAX_TEXT)] = None


class SavedMeeting(BaseModel):
    contacts: list[meetings.StoredTheme]


def model() -> LLMClient:
    try:
        return get_llm_client()
    except NotConfigured:
        raise NotConfigured("No model is set up.") from None


@router.get("/votes-to-check")
def list_votes_to_check(user: DeskUser = Depends()) -> VotesToCheck:
    """The open engagements where we vote with the board while the goal is open, without a reason."""
    return VotesToCheck(engagement_ids=votes_to_check(user.dsn))


@router.get("/today")
def get_today(scope: Literal["mine", "team"] = "team", user: DeskUser = Depends()) -> Today:
    return today_page(user.dsn, Viewer(user.actor, scope == "mine", user.held, partial(drafts_sent_back, user.dsn)))


@router.post("/calendar")
async def post_calendar(file: UploadFile = File(...), settings: Settings = Depends(settings_dep), user: DeskUser = Depends()) -> LoadedCalendar:
    data = await read_capped(file, settings)
    return await asyncio.to_thread(load_calendar, user.dsn, user.name, file.filename or "calendar.ics", data)


@router.post("/calendar/events/{event_id}/dismiss", status_code=204)
def dismiss_event(event_id: str, user: DeskUser = Depends()) -> None:
    Calendars(user.dsn).dismiss(event_id)


@router.get("/search")
def search_desk(q: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200), Query()], user: DeskUser = Depends()) -> Found:
    return search(user.dsn, q)


@router.get("/model")
def get_model_state() -> ModelState:
    """Whether `Read notes` can be used."""
    try:
        model()
    except NotConfigured:
        return ModelState(ready=False)
    return ModelState(ready=True)


@router.post("/notes/read")
async def read_notes(body: NotesIn, llm: LLMClient = Depends(model)) -> proposals.NotesRead:
    return await proposals.read_notes(llm, body.notes, body.date or today())


@router.post("/meetings/text")
async def read_meeting_file(file: UploadFile = File(...), settings: Settings = Depends(settings_dep)) -> MeetingText:
    data = await file.read(meetings.MAX_FILE_BYTES + 1)
    if len(data) > meetings.MAX_FILE_BYTES:
        raise HTTPException(413, "The file is larger than 20 MB.")
    return MeetingText(text=(await asyncio.to_thread(meetings.file_text, data, file.filename or ""))[:MAX_TEXT])


@router.post("/meetings/questions")
def split_questions(body: MeetingText) -> MeetingQuestions:
    return MeetingQuestions(questions=meetings.split_questions(body.text))


@router.post("/meetings/read")
async def read_meeting(body: MeetingToRead, llm: LLMClient = Depends(model)) -> proposals.MeetingRead:
    return await proposals.read_meeting(llm, body.questions, body.statement, body.answers or "")


@router.post("/meetings", status_code=201)
def save_meeting(body: meetings.MeetingIn, desk: Engagements = Depends()) -> SavedMeeting:
    return SavedMeeting(contacts=meetings.save_meeting(desk, body))
