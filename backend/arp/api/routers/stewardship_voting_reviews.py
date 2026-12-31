"""The proxy team's reviews (spec proxy-desk, slice 1): meetings with finished research, a rating per item, a check per
fact, the corrections with their effect, and the original filing. Nothing here casts a vote or changes a recommendation."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import settings_dep
from arp.api.inline_file import inline_headers
from arp.api.routers.stewardship_voting import POLICY, _run, start_gap_search
from arp.config import Settings
from arp.db.session import require_dsn
from arp.domains.stewardiq import vote_builder, vote_effects, vote_gaps, vote_original, vote_reviews, vote_twins
from arp.domains.stewardiq.vote_workflow import VoteRefused
from arp.platform.storage.document_blob_store import blob_store_for
from arp.platform.storage.indexing_config import IndexingConfig
from arp.retrieval.content_store_factory import content_store_for
from arp.stewardship.config_store import PolicyStore

router = APIRouter(prefix="/api/stewardship/voting", tags=["stewardship"])
Direction = Literal["for", "against", "abstain", "withhold", "refer"]
Cause = Literal["fact_wrong", "fact_missing", "rule_misfit", "rule_missing", "judgement"]


class VoteRatingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    direction: Direction
    cause: Cause | None = None
    fact_key: str | None = None
    fact_id: str | None = None
    director_name: str | None = None
    rule_id: str | None = None
    reason: str | None = Field(default=None, max_length=5000)


class PastVoteRating(VoteRatingIn):
    item_id: str
    meeting_id: str
    confirmed: bool
    status: Literal["new", "sent_to_argus", "in_draft"] | None
    policy_version: int
    policy_direction: str
    by: str
    at: datetime


class VoteRating(PastVoteRating):
    history: list[PastVoteRating]


class FactCheckIn(BaseModel):
    verdict: Literal["right", "wrong"] | None


class FactCheck(BaseModel):
    meeting_id: str
    verdict: Literal["right", "wrong"]
    by: str
    at: datetime


class OtherVotes(BaseModel):
    own: str | None
    earlier: dict[str, str]  # year -> our vote
    providers: dict[str, str]  # provider -> its recommendation


class VoteReviews(BaseModel):
    ratings: dict[str, VoteRating]
    fact_checks: dict[str, FactCheck]
    others: dict[str, OtherVotes]


class ResearchedMeeting(BaseModel):
    meeting_id: str
    company_name: str | None
    meeting_date: datetime | None
    held: bool  # the meeting's day has passed (UTC)
    items: int
    for_items: int
    against_items: int
    abstain_items: int
    refer_items: int
    rated: int
    to_confirm: int = 0  # the policy gives a direction and nobody has rated the item


class ResearchedMeetings(BaseModel):
    meetings: list[ResearchedMeeting]
    total_meetings: int


class LoadableMeeting(BaseModel):
    meeting_id: str
    company_name: str
    meeting_date: datetime | None
    items: int


class LoadableMeetings(BaseModel):
    meetings: list[LoadableMeeting]


class VoteCorrectionChange(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    item_id: str
    meeting_id: str
    description: str | None
    company_name: str | None
    from_: str = Field(alias="from")
    to: str


class VoteCorrection(PastVoteRating):
    item_number: str | None
    description: str | None
    company_name: str | None
    meeting_date: datetime | None
    now: str | None  # the item's present recommendation
    would_change: int | None  # None: not known before a person decides it
    changes: list[VoteCorrectionChange]


class VoteCorrections(BaseModel):
    corrections: list[VoteCorrection]


# --- Meetings and ratings ----------------------------------------------------------------------------------------


@router.get("/researched-meetings", response_model=ResearchedMeetings)
def get_researched_meetings(settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    return _run(settings, vote_reviews.researched_meetings)


@router.get("/loadable-meetings", response_model=LoadableMeetings)
def get_loadable_meetings(company: str = "", settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    """The newest 50 meetings `POST /meetings/{meeting_id}/lab` can load research for; `company` is a part of the name."""
    return {"meetings": _run(settings, vote_reviews.loadable_meetings, company.strip())}


@router.get("/meetings/{meeting_id}/reviews", response_model=VoteReviews)
def get_reviews(meeting_id: str, settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    reviews = _run(settings, vote_reviews.of_meeting, require_dsn(settings), meeting_id)
    return {**reviews, "others": _run(settings, vote_twins.others, meeting_id)}


@router.put("/items/{item_id}/rating", response_model=PastVoteRating)
def put_rating(item_id: str, body: VoteRatingIn, settings: Settings = Depends(settings_dep),
               principal: Principal = Depends(require_role("analyst"))) -> dict:  # fmt: skip
    return _run(settings, vote_reviews.rate, require_dsn(settings), item_id, body.model_dump(), principal.user_id)


@router.delete("/items/{item_id}/rating", status_code=204)
def delete_rating(item_id: str, settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst"))) -> None:
    _run(settings, vote_reviews.unrate, require_dsn(settings), item_id, principal.user_id)


@router.put("/facts/{fact_id}/check", status_code=204)
def put_fact_check(fact_id: str, body: FactCheckIn, settings: Settings = Depends(settings_dep),
                   principal: Principal = Depends(require_role("analyst"))) -> None:  # fmt: skip
    _run(settings, vote_reviews.check_fact, require_dsn(settings), fact_id, body.verdict, principal.user_id)


# --- Corrections -------------------------------------------------------------------------------------------------


@router.get("/corrections", response_model=VoteCorrections)
def get_corrections(settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    dsn = require_dsn(settings)
    found = vote_reviews.corrections(dsn)
    if not found:
        return {"corrections": []}
    content = PolicyStore(dsn).active(POLICY)
    lines = _run(settings, vote_reviews.item_lines, [c["item_id"] for c in found])
    effects = vote_effects.effects(found, content, _run(settings, vote_effects.researched_cases))
    return {"corrections": [{**c, **lines[c["item_id"]], **e} for c, e in zip(found, effects, strict=True) if c["item_id"] in lines]}


@router.post("/corrections/{item_id}/send", status_code=202, response_model=PastVoteRating)
def post_send(item_id: str, settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst"))) -> dict:
    """Send a wrong or missing fact back to Argus: the search for missing facts of the meeting starts."""
    dsn = require_dsn(settings)

    def send(_s) -> dict:
        correction = vote_reviews.correction(dsn, item_id)
        if correction["cause"] not in vote_reviews.FACT_CAUSES:
            raise VoteRefused(422, "Only a fact can go back to Argus")
        if not vote_gaps.can_ask(correction["fact_key"], vote_builder.filing_entries(dsn)):
            raise VoteRefused(422, "No filing states this fact")
        return vote_reviews.use(dsn, item_id, "sent_to_argus", lambda: _search_again(correction, settings, principal))

    return _run(settings, send)


def _search_again(correction: dict, settings: Settings, principal: Principal) -> None:
    """Start the search, which reads the corrected fact in any case; a fact that was wrong is not used any more."""
    wrong = correction["fact_id"] if correction["cause"] == "fact_wrong" else None
    used_before = _run(settings, vote_reviews.set_grounded, wrong, False) if wrong else None
    try:
        start_gap_search(correction["meeting_id"], settings, principal, (correction["fact_key"], correction["director_name"]))
    except Exception:
        if wrong:
            _run(settings, vote_reviews.set_grounded, wrong, used_before)
        raise


# --- The original filing -----------------------------------------------------------------------------------------


@router.get("/documents/{document_id}/original", response_class=HTMLResponse)
def get_original(document_id: str, fact_id: str | None = None, settings: Settings = Depends(settings_dep),
                 _: Principal = Depends(current_user)) -> Response:  # fmt: skip
    """The stored filing with an anchor per page (`page-<n>`) and the fact's quote marked (`quote`)."""
    blobs = blob_store_for(IndexingConfig.from_settings(settings))
    raw = _run(settings, vote_original.raw_filing, document_id, blobs, content_store_for(settings))
    quote = _run(settings, vote_original.quote_of, fact_id) if fact_id else None
    html, pages = vote_original.page_html(raw)
    return HTMLResponse(vote_original.with_quote(html, quote), headers={**inline_headers("text/html"), "X-Page-Count": str(pages)})
