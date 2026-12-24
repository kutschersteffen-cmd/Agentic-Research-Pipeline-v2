"""The Engagement Desk (spec `engagement-desk`, slice 6): letters to many companies. Reading needs a viewer and changing an
analyst, through the router-level `authorize`; reading for release and approving need an approver who wrote nothing. ARP sends
no letter: they are downloaded, and a person marks them as sent."""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel

from arp.api.deps import get_engagement_store
from arp.api.routers.engagement_desk import DeskUser
from arp.api.routers.standard_reports import MEDIA, ZIP, download
from arp.domains.stewardiq.desk import campaign_actions as act
from arp.domains.stewardiq.desk.campaign_sending import mark_sent, set_reply
from arp.domains.stewardiq.desk.campaign_view import (
    CampaignOut,
    CampaignsOut,
    FileFormat,
    LetterText,
    campaign_file,
    campaign_list,
    campaign_page,
    one_text,
    replies_of,
)
from arp.domains.stewardiq.desk.engagement_actions import Desk
from arp.storage.postgres_engagement_store import PostgresEngagementStore

router = APIRouter(prefix="/api/engagement/desk/campaigns", tags=["engagement"])
ONE = "/{campaign_id}"
_FILES = {200: {"content": {**{MEDIA[f]: {} for f in ("docx", "pdf", "xlsx")}, ZIP: {}}}}


class CampaignStarted(BaseModel):
    id: str


class SentOn(BaseModel):
    sent_on: date


class ReplyIn(BaseModel):
    company_uuid: str
    reply: Literal["address_not_valid", "waiting"]


class LetterDesk(act.CampaignDesk):
    """The campaigns of the signed-in user."""

    def __init__(self, user: DeskUser = Depends()) -> None:
        super().__init__(user.dsn, user.actor)
        self.user = user


class ChangeDesk(LetterDesk):
    """Every change answers with the campaign as `GET` gives it. With `changed_only` its `letters` are only those the change can
    have touched, because there can be thousands."""

    def __init__(self, user: DeskUser = Depends(), changed_only: bool = False) -> None:
        super().__init__(user)
        self.changed_only = changed_only

    def page(self, campaign_id: str, touched: set[str] | None = None) -> CampaignOut:
        """`touched`: the companies of those letters; None: all."""
        return campaign_page(self.campaigns, campaign_id, self.actor, touched if self.changed_only else None)


@router.get("")
def list_campaigns(desk: LetterDesk = Depends()) -> CampaignsOut:
    return campaign_list(desk.campaigns)


@router.post("", status_code=201)
def start_campaign(body: act.NewCampaign, desk: LetterDesk = Depends()) -> CampaignStarted:
    return CampaignStarted(id=desk.start(body))


@router.get(ONE)
def get_campaign(campaign_id: str, desk: LetterDesk = Depends()) -> CampaignOut:
    return campaign_page(desk.campaigns, campaign_id, desk.actor)


@router.get(f"{ONE}/letters/{{company_uuid}}")
def get_letter_text(campaign_id: str, company_uuid: str, desk: LetterDesk = Depends()) -> LetterText:
    """The words of one letter; the campaign leaves them out, because there can be thousands."""
    return one_text(desk.campaigns, campaign_id, company_uuid, desk.actor.sees_holdings)


@router.put(ONE)
def edit_campaign(campaign_id: str, body: act.EditCampaign, desk: ChangeDesk = Depends()) -> CampaignOut:
    return desk.page(campaign_id, desk.edit(campaign_id, body))


@router.post(f"{ONE}/legal-check")
def record_campaign_check(campaign_id: str, body: act.CompanyLegalCheck, desk: ChangeDesk = Depends()) -> CampaignOut:
    return desk.page(campaign_id, desk.record_check(campaign_id, body))


@router.post(f"{ONE}/review")
def send_for_reading(campaign_id: str, body: act.VersionIn, desk: ChangeDesk = Depends()) -> CampaignOut:
    desk.send_for_reading(campaign_id, body.version, desk.user.held())
    return desk.page(campaign_id)


@router.post(f"{ONE}/read")
def tick_texts(campaign_id: str, body: act.ReadIn, desk: ChangeDesk = Depends()) -> CampaignOut:
    return desk.page(campaign_id, desk.read(campaign_id, body))


@router.post(f"{ONE}/approve")
def approve_campaign(campaign_id: str, body: act.VersionIn, desk: ChangeDesk = Depends()) -> CampaignOut:
    desk.approve(campaign_id, body.version)
    return desk.page(campaign_id, set())


@router.post(f"{ONE}/send-back")
def send_campaign_back(campaign_id: str, body: act.CampaignSendBack, desk: ChangeDesk = Depends()) -> CampaignOut:
    desk.send_back(campaign_id, body)
    return desk.page(campaign_id)


@router.post(f"{ONE}/sent")
def mark_campaign_sent(
    campaign_id: str, body: SentOn, desk: ChangeDesk = Depends(), store: PostgresEngagementStore = Depends(get_engagement_store),
) -> CampaignOut:
    mark_sent(desk.campaigns, Desk(store, desk.actor.name), campaign_id, body.sent_on)
    return desk.page(campaign_id)


@router.post(f"{ONE}/reply")
def set_campaign_reply(campaign_id: str, body: ReplyIn, desk: ChangeDesk = Depends()) -> CampaignOut:
    set_reply(desk.campaigns, campaign_id, body.company_uuid, body.reply)
    return desk.page(campaign_id, {body.company_uuid})


@router.post(f"{ONE}/remind", status_code=201)
def remind(campaign_id: str, desk: LetterDesk = Depends()) -> CampaignStarted:
    replied = replies_of(desk.campaigns, desk.campaigns.get(campaign_id))
    return CampaignStarted(id=desk.remind(campaign_id, [c for c, reply in replied.items() if reply.state == "waiting"]))


@router.get(f"{ONE}/file", response_class=Response, responses=_FILES)
def get_campaign_file(campaign_id: str, format: FileFormat = "docx", each: bool = True, desk: LetterDesk = Depends()) -> Response:
    content, file_type, name = campaign_file(desk.campaigns, campaign_id, format, each=each, with_held=desk.actor.sees_holdings)
    return download(content, file_type, name)
