from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from arp.api.auth import Principal, current_user
from arp.api.deps import get_engagement_store, get_stream_store
from arp.api.inbox.records import drafts_sent_back
from arp.api.routers.standard_reports import MEDIA, download
from arp.config import get_settings
from arp.db.session import transaction
from arp.domains.stewardiq.desk import legal_gate
from arp.domains.stewardiq.desk.desk_settings import desk_settings
from arp.domains.stewardiq.desk.engagement_actions import JointCheckIn, OptionalText, Text
from arp.domains.stewardiq.public import ApprovalRefused, CaseStudies, check_approval
from arp.reporting.letters import Letter, LetterFormat, letter_files, long_day
from arp.schemas.engagement import CorrespondenceType, InteractionType
from arp.stewardship import case_study, drafting
from arp.stewardship.config_store import PolicyStore, StreamStore
from arp.stewardship.style import check as style_check
from arp.storage.postgres_engagement_store import PostgresEngagementStore as EngagementStore

router = APIRouter(prefix="/api/stewardship", tags=["stewardship"])


# --- Outreach drafts (E6 tags, E8 style check, four-eyes approval) ---


def _drafts(streams: StreamStore) -> drafting.DraftStore:
    return drafting.DraftStore(get_settings().postgres_dsn)


def _blocklist(streams: StreamStore) -> dict:
    return PolicyStore(get_settings().postgres_dsn).active("phrase_blocklist")


class StyleCheckRequest(BaseModel):
    text: str


@router.post("/style/check")
def post_style_check(body: StyleCheckRequest, streams: StreamStore = Depends(get_stream_store)) -> dict:
    """E8: blocklisted phrases in a text, with where they are. Flags only."""
    return {"flags": style_check(body.text, _blocklist(streams))}


@router.get("/drafts")
def list_drafts(issue_id: str | None = None, streams: StreamStore = Depends(get_stream_store)) -> dict:
    """With `issue_id` only those of one engagement. `legal` and `pressure` are read from the registry and the text of today,
    and `sent_back` also says what was sent back in the Inbox."""
    drafts = [d for d in _drafts(streams).list() if issue_id in (None, d["issue_id"])]
    with transaction(get_settings().postgres_dsn) as session:
        needs = legal_gate.needs_of(session, [d["issue_id"] for d in drafts])
    returned = drafts_sent_back(get_settings().postgres_dsn, drafts)
    return {"drafts": [
        d | {"sent_back": d.get("sent_back") or returned.get(d["draft_id"]), "legal": needs.get(d["issue_id"], "not_linked"), "pressure": drafting.pressure_sentences(d["text"])} for d in drafts]}


class LetterDetails(BaseModel):
    """What a letter has beside its text (spec engagement-desk, slice 6)."""

    recipient: OptionalText = None
    subject: OptionalText = None
    kept: dict[str, Text] | None = None  # sentence with pressure wording -> why it stays


class CreateDraftRequest(LetterDetails):
    company_id: str
    issue_id: str
    type: CorrespondenceType = CorrespondenceType.LETTER
    text: str
    interaction_type: InteractionType | None = None


@contextmanager
def _refusals(missing: str = "Unknown draft") -> Iterator[None]:
    """The statuses of what a draft refuses."""
    try:
        yield
    except KeyError as exc:
        raise HTTPException(404, missing) from exc
    except ApprovalRefused as exc:
        raise HTTPException(403, str(exc)) from exc
    except drafting.DraftConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def _second_person(streams: StreamStore, draft_id: str, principal: Principal) -> dict:
    """The draft, when the user is an approver who did not write it."""
    draft = _drafts(streams).get(draft_id)
    check_approval(authors=drafting.authors_of(draft), approver_id=principal.user_id, approver_role=principal.role,
                   action="outreach approval", approves_own=principal.approves_own)
    return draft


def _needs_legal(draft: dict) -> bool:
    return legal_gate.is_needed(get_settings().postgres_dsn, draft.get("issue_id", ""))


@router.post("/drafts")
def create_draft(
    body: CreateDraftRequest,
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
    principal: Principal = Depends(current_user),
) -> dict:
    with _refusals("Unknown engagement"):
        return drafting.create(_drafts(streams), engagements, _blocklist(streams), **body.model_dump(), created_by=principal.user_id)


class UpdateDraftRequest(LetterDetails):
    text: str | None = None
    interaction_type: InteractionType | None = None
    version: int | None = None


@router.put("/drafts/{draft_id}")
def update_draft(
    draft_id: str,
    body: UpdateDraftRequest,
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
    principal: Principal = Depends(current_user),
) -> dict:
    with _refusals("Unknown draft or engagement"):
        return drafting.update(_drafts(streams), engagements, _blocklist(streams), draft_id, **body.model_dump(), updated_by=principal.user_id)


class ApproveDraftRequest(BaseModel):
    note: str = ""
    seen_text: str | None = None  # the text the approver read; 409 when the draft has another one by now
    version: int | None = None  # the same for the whole letter, with recipient and subject


@router.post("/drafts/{draft_id}/approve", responses={403: {"description": "Not allowed to approve"}})
def approve_draft(
    draft_id: str,
    body: ApproveDraftRequest,
    streams: StreamStore = Depends(get_stream_store),
    principal: Principal = Depends(current_user),
) -> dict:
    """Four-eyes checkpoint for outreach: nothing is sent before a second person approves it."""
    with _refusals():
        draft = _second_person(streams, draft_id, principal)
        return drafting.approve(
            _drafts(streams), draft_id, principal.user_id, body.note, principal.approves_own, seen_text=body.seen_text, version=body.version,
            needs_legal=_needs_legal(draft))


class SendBackRequest(BaseModel):
    reason: Text


@router.post("/drafts/{draft_id}/send-back")
def send_draft_back(
    draft_id: str, body: SendBackRequest, streams: StreamStore = Depends(get_stream_store), principal: Principal = Depends(current_user),
) -> dict:
    with _refusals():
        _second_person(streams, draft_id, principal)
        return drafting.send_back(_drafts(streams), draft_id, principal.user_id, body.reason)


class LegalCheckRequest(JointCheckIn):
    version: int | None = None


@router.post("/drafts/{draft_id}/legal-check")
def record_legal_check(
    draft_id: str, body: LegalCheckRequest, streams: StreamStore = Depends(get_stream_store), principal: Principal = Depends(current_user),
) -> dict:
    """Legal or Compliance read the letter: who, when and what they said. A later change of the text removes it."""
    with _refusals():
        return drafting.record_legal_check(
            _drafts(streams), draft_id, body.version, body.model_dump(mode="json", exclude={"version"}), principal.user_id)


class SentRequest(BaseModel):
    sent_on: date | None = None


@router.post("/drafts/{draft_id}/sent")
def mark_draft_sent(
    draft_id: str,
    body: SentRequest,
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
    principal: Principal = Depends(current_user),
) -> dict:
    """Records that a person sent an approved draft: it is logged as correspondence with its interaction type."""
    with _refusals("Unknown draft or engagement"):
        draft = _drafts(streams).get(draft_id)
        with transaction(get_settings().postgres_dsn) as session:
            days = desk_settings(session).no_reply_days
        sent = drafting.mark_sent(
            _drafts(streams), engagements, draft_id, principal.user_id, sent_on=body.sent_on, reply_after_days=days, needs_legal=_needs_legal(draft))
    CaseStudies(engagements.dsn, engagements).after_change(sent["issue_id"], sent.get("subject") or "Letter")
    return sent


@router.get("/drafts/{draft_id}/file", response_class=Response, responses={200: {"content": {MEDIA[f]: {} for f in ("docx", "pdf")}}})
def get_draft_file(draft_id: str, format: LetterFormat = "docx", streams: StreamStore = Depends(get_stream_store)) -> Response:
    """The letter to print or attach; ARP sends nothing. Before approval the file says `Draft`."""
    with _refusals():
        draft = _drafts(streams).get(draft_id)
    day = date.fromisoformat(draft["sent_on"]) if draft.get("sent_on") else datetime.now(UTC).date()
    letter = Letter(company=draft["company"], recipient=draft.get("recipient"), day=long_day(day), text=draft["text"],
                    subject=draft.get("subject") or "Letter", draft=draft["status"] == "draft")
    return download(letter_files([[letter]], format)[0], format, f"Letter to {draft['company']}")


# --- E7 case study text ---


@router.get("/case-study/{company_id}/{issue_id}")
def get_case_study(
    company_id: str,
    issue_id: str,
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> dict:
    """E7: a case study compiled from a closed engagement's records, with its E8 style flags."""
    record = engagements.get(company_id)
    if record is None:
        raise HTTPException(404, "Unknown engagement")
    try:
        return case_study.case_study(record, issue_id, _blocklist(streams))
    except KeyError as exc:
        raise HTTPException(404, "Unknown engagement") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
