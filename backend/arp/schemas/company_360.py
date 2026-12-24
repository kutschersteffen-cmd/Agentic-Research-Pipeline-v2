"""The answer of `GET /api/stewardship/issuers/{company_uuid}/company-360` (spec `company-360`, slice 2)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

Direction = Literal["for", "against", "abstain", "withhold", "refer"]


class Holding360(BaseModel):
    financed_t: float | None
    financed_share_pct: float | None


class ExpectedItem(BaseModel):
    item_id: str
    item_number: str | None
    description: str | None
    proponent: str | None
    expected: Direction | None
    because: Literal["escalation", "guidelines"] | None
    reason: str | None
    rule: str | None
    recommendation: Direction | None  # what Proxy Desk shows
    engagement_ids: list[str]


class NextMeeting(BaseModel):
    meeting_id: str
    date: str
    meeting_type: str | None
    cutoff: str | None
    items: list[ExpectedItem]


class ReviewedVote(BaseModel):
    reason: str
    on: str


class OwnVote(BaseModel):
    item_id: str
    meeting_id: str
    date: str
    meeting_type: str | None
    item_number: str | None
    description: str | None
    vote: str  # for, against, abstain, withhold or split
    against_management: bool
    rationale: str | None
    link: Literal["aligned", "gap", "standalone"]
    engagement_ids: list[str]
    gap_engagement_ids: list[str]
    gap_reason: str | None
    reviewed: ReviewedVote | None


class PlannedEngagement(BaseModel):
    engagement_id: str
    date: str
    text: str
    with_whom: str | None


class TrackerMissing(BaseModel):
    date: str
    title: str


class TrackerUpcoming(BaseModel):
    date: str
    time: str  # the start of the meeting, UTC, ISO 8601
    title: str
    people: list[str]
    topics: list[str]
    web_link: str | None


class TrackerView(BaseModel):
    """What the Engagement Tracker holds of the company (spec `company-360`, slice 4); nothing without a connection."""

    missing: list[TrackerMissing]  # newest first
    upcoming: TrackerUpcoming | None  # the earliest


class Company360(BaseModel):
    isin: str | None
    holding: Holding360 | None  # null only for a user without the right to read holdings
    next_meeting: NextMeeting | None
    votes: list[OwnVote]
    planned: list[PlannedEngagement]
    tracker: TrackerView


class IssuerNeed(BaseModel):
    company_uuid: str
    name: str
    overdue: int
    gaps: int
    missing: int
    needs: int
    stage: int  # 1 to 6, the highest of its topics; 1 without a topic
    engaged: bool
    financed_t: float | None  # null without the right to read holdings


class IssuerNeeds(BaseModel):
    issuers: list[IssuerNeed]
