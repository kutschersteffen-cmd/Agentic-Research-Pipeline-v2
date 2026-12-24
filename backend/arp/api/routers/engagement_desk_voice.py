"""VOICE influence (spec `voice-influence`): which level and class each engagement goal reaches from its record. Reading needs
a viewer and changing an analyst, through the router-level `authorize`. Nobody sets a level here; people add facts."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from arp.api.routers.engagement_desk import DeskUser
from arp.db.session import transaction
from arp.domains.stewardiq.desk.engagement_actions import Text
from arp.domains.stewardiq.voice import views
from arp.domains.stewardiq.voice.editing import VoiceDesk
from arp.domains.stewardiq.voice.facts import AnyRecord, GoalLinkIn, Seen

router = APIRouter(prefix="/api/engagement/desk/voice", tags=["engagement"])
ONE = "/{objective_id}"
RECORD, LINK = f"{ONE}/records/{{record_id}}", f"{ONE}/links/{{link_id}}"
CSV = "text/csv"


class WhyExcluded(Seen):
    reason: Text


def voice_desk(user: DeskUser = Depends()) -> VoiceDesk:
    return VoiceDesk(user.dsn, user.name)


@router.get("")
def list_goals(user: DeskUser = Depends()) -> views.VoiceOut:
    return views.voice_list(user.dsn)


@router.get("/file", response_class=Response, responses={200: {"content": {CSV: {}}}})
def get_file(user: DeskUser = Depends()) -> Response:
    content = views.voice_csv(views.voice_list(user.dsn).goals)
    return Response(content, media_type=CSV, headers={"Content-Disposition": 'attachment; filename="voice-influence.csv"'})


@router.get(ONE)
def get_goal(objective_id: str, user: DeskUser = Depends()) -> views.VoiceDetail:
    with transaction(user.dsn) as session:
        return views.voice_detail(session, objective_id)


@router.post(f"{ONE}/records")
def add_record(objective_id: str, body: AnyRecord, desk: VoiceDesk = Depends(voice_desk)) -> views.VoiceDetail:
    return desk.add_record(objective_id, body)


@router.post(f"{RECORD}/exclude")
def exclude_record(objective_id: str, record_id: str, body: WhyExcluded, desk: VoiceDesk = Depends(voice_desk)) -> views.VoiceDetail:
    return desk.exclude_record(objective_id, record_id, body.version, body.reason)


@router.post(f"{RECORD}/restore")
def restore_record(objective_id: str, record_id: str, body: Seen, desk: VoiceDesk = Depends(voice_desk)) -> views.VoiceDetail:
    return desk.restore_record(objective_id, record_id, body.version)


@router.put(LINK)
def set_link(objective_id: str, link_id: str, body: GoalLinkIn, desk: VoiceDesk = Depends(voice_desk)) -> views.VoiceDetail:
    return desk.set_link(objective_id, link_id, body)


@router.post(f"{LINK}/exclude")
def exclude_link(objective_id: str, link_id: str, body: WhyExcluded, desk: VoiceDesk = Depends(voice_desk)) -> views.VoiceDetail:
    return desk.exclude_link(objective_id, link_id, body.version, body.reason)


@router.post(f"{LINK}/restore")
def restore_link(objective_id: str, link_id: str, body: Seen, desk: VoiceDesk = Depends(voice_desk)) -> views.VoiceDetail:
    return desk.restore_link(objective_id, link_id, body.version)
