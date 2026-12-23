"""The Engagement Desk (spec `engagement-desk`, slice 2): engagements, their steps and results. Reading needs a viewer and
changing an analyst, through the router-level `authorize`."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from arp.api.deps import get_engagement_store
from arp.api.routers.engagement_desk import DeskUser
from arp.api.routers.standard_reports import MEDIA, released_file
from arp.domains.stewardiq.desk import engagement_actions as act
from arp.domains.stewardiq.desk import engagement_results as results
from arp.domains.stewardiq.desk.engagements import EngagementPage, EngagementsOut, engagement_list, engagement_page, today
from arp.reporting.standard.content import prepare
from arp.reporting.standard.engagement_brief import brief_content
from arp.storage.postgres_engagement_store import PostgresEngagementStore

router = APIRouter(prefix="/api/engagement/desk/engagements", tags=["engagement"])
ONE = "/{engagement_id}"


class Started(BaseModel):
    engagement_id: str


class AlreadyOpenOut(BaseModel):
    detail: str
    engagement_id: str


class Engagements(act.Desk):
    """The desk of the signed-in user; every change answers with the engagement as `page` gives it."""

    def __init__(self, user: DeskUser = Depends(), store: PostgresEngagementStore = Depends(get_engagement_store)) -> None:
        super().__init__(store, user.name)
        self.user = user

    def page(self, engagement_id: str) -> EngagementPage:
        return engagement_page(self.user.dsn, engagement_id, self.user.held())


@router.get("")
def list_engagements(state: Literal["open", "closed"] = "open", user: DeskUser = Depends()) -> EngagementsOut:
    return engagement_list(user.dsn, state == "open")


@router.post("", status_code=201, response_model=Started, responses={409: {"model": AlreadyOpenOut}})
def start(body: act.StartIn, desk: Engagements = Depends()) -> Started | JSONResponse:
    try:
        return Started(engagement_id=desk.start(body))
    except act.AlreadyOpen as e:
        return JSONResponse({"detail": str(e), "engagement_id": e.engagement_id}, e.status_code)


@router.get(ONE)
def get_engagement(engagement_id: str, desk: Engagements = Depends()) -> EngagementPage:
    return desk.page(engagement_id)


@router.put(f"{ONE}/goal")
def set_goal(engagement_id: str, body: act.GoalIn, desk: Engagements = Depends()) -> EngagementPage:
    desk.set_goal(engagement_id, body)
    return desk.page(engagement_id)


@router.post(f"{ONE}/wait")
def wait(engagement_id: str, body: act.WaitIn, desk: Engagements = Depends()) -> EngagementPage:
    desk.wait(engagement_id, body)
    return desk.page(engagement_id)


@router.post(f"{ONE}/escalate")
def escalate(engagement_id: str, body: act.EscalateIn, desk: Engagements = Depends()) -> EngagementPage:
    desk.escalate(engagement_id, body)
    return desk.page(engagement_id)


@router.post(f"{ONE}/joint")
def set_joint(engagement_id: str, body: act.JointIn, desk: Engagements = Depends()) -> EngagementPage:
    desk.set_joint(engagement_id, body)
    return desk.page(engagement_id)


@router.post(f"{ONE}/joint/check")
def record_joint_check(engagement_id: str, body: act.JointCheckIn, desk: Engagements = Depends()) -> EngagementPage:
    desk.record_check(engagement_id, body)
    return desk.page(engagement_id)


@router.post(f"{ONE}/investment-view")
def ask_view(engagement_id: str, body: act.AskViewIn, desk: Engagements = Depends()) -> EngagementPage:
    desk.ask_view(engagement_id, body)
    return desk.page(engagement_id)


@router.put(f"{ONE}/investment-view")
def answer_view(engagement_id: str, body: act.AnswerViewIn, desk: Engagements = Depends()) -> EngagementPage:
    desk.answer_view(engagement_id, body)
    return desk.page(engagement_id)


@router.post(f"{ONE}/hand-over")
def hand_over(engagement_id: str, body: act.HandOverIn, desk: Engagements = Depends()) -> EngagementPage:
    desk.hand_over(engagement_id, body)
    return desk.page(engagement_id)


@router.post(f"{ONE}/promises/{{commitment_id}}/check")
def check_promise(engagement_id: str, commitment_id: str, body: results.CheckIn, desk: Engagements = Depends()) -> EngagementPage:
    results.check_promise(desk, engagement_id, commitment_id, body)
    return desk.page(engagement_id)


@router.post(f"{ONE}/close")
def close(engagement_id: str, body: results.CloseIn, desk: Engagements = Depends()) -> EngagementPage:
    results.close(desk, engagement_id, body)
    return desk.page(engagement_id)


@router.post(f"{ONE}/reopen")
def reopen(engagement_id: str, body: results.OpenAgainIn, desk: Engagements = Depends()) -> EngagementPage:
    results.reopen(desk, engagement_id, body)
    return desk.page(engagement_id)


@router.get(f"{ONE}/brief", response_class=Response, responses={200: {"content": {MEDIA[f]: {} for f in ("docx", "pdf")}}})
def get_brief(engagement_id: str, format: Literal["docx", "pdf"] = "docx", desk: Engagements = Depends()) -> Response:
    """The page `Prepare` as a file, made from the record alone."""
    page = engagement_page(desk.user.dsn, engagement_id, None)  # the brief names no holdings
    return released_file(prepare(brief_content(page, today()), format), format, f"{page.company} brief")
