"""Response models of the Issuer War-Room (spec `stewardiq-issuer-war-room-design`)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from arp.schemas.engagement import Escalation, EscalationStage


class WarRoomIssuerRow(BaseModel):
    company_uuid: str
    name: str
    sector: str | None
    country: str | None
    engagement_count: int


class WarRoomIssuerList(BaseModel):
    issuers: list[WarRoomIssuerRow]


class WarRoomProgrammeChip(BaseModel):
    programme_id: str
    label: str
    status: str
    objective_count: int


class WarRoomEngagement(BaseModel):
    engagement_id: str
    theme: str | None
    status: str | None
    interaction_class: str
    voice_eligible: bool
    collaboration_mode: str
    coalition_role: str
    max_allowed_influence: int
    started_at: str | None
    reason: str | None = None
    stage: str | None = None
    priority: str | None = None


class WarRoomObjective(BaseModel):
    objective_id: str
    engagement_id: str
    description: str | None
    programme_id: str | None
    objective_status: str | None
    milestone_progress_pct: float


class WarRoomWatchdogCommitment(BaseModel):
    commitment_id: str
    engagement_id: str
    text: str
    status: str
    watchdog_verdict: str | None
    verified_doc_id: str | None
    verified_xbrl_tag: str | None
    target_date: str | None


class WarRoomWatchdogCounts(BaseModel):
    total: int
    open: int
    fulfilled: int
    broken: int


class WarRoomWatchdog(BaseModel):
    commitments: list[WarRoomWatchdogCommitment]
    counts: WarRoomWatchdogCounts


class WarRoomProgrammeAssessment(BaseModel):
    assessment_id: str
    expectation_id: str
    programme_id: str
    status: str
    source_kind: str
    observed_value: str | None
    assessed_at: str


class WarRoomVoiceAssessment(BaseModel):
    assessment_id: str
    objective_id: str
    engagement_id: str
    assessment_date: str
    influence_level: int
    validation_required: bool
    validation_status: str
    assessed_by: str
    validator_name: str | None


class WarRoomBarrierCell(BaseModel):
    code: str
    sector: str
    region: str
    category: str
    criterion: str
    rating: str
    confidence: str
    last_verified: str | None


class WarRoomSectorBarriers(BaseModel):
    sector: str | None
    barriers: list[WarRoomBarrierCell]


class WarRoomVote(BaseModel):
    decision_id: str
    meeting_date: str | None
    item_number: str | None
    description: str | None
    vote: str
    against_management: bool | None
    linked_objective_ids: list[str]


class WarRoom(BaseModel):
    company_uuid: str
    issuer_name: str
    sector: str | None
    country: str | None
    identifiers: dict[str, str]
    programmes: list[WarRoomProgrammeChip]
    engagements: list[WarRoomEngagement]
    objectives: list[WarRoomObjective]
    watchdog: WarRoomWatchdog
    programme_assessments: list[WarRoomProgrammeAssessment]
    voice_assessments: list[WarRoomVoiceAssessment]
    sector_barriers: WarRoomSectorBarriers
    votes: list[WarRoomVote]


class WarRoomHistoryItem(BaseModel):
    id: str
    kind: str
    occurred_at: str | None
    summary: str | None
    actor: str | None
    engagement_id: str | None = None  # only on kind `dialogue`


class WarRoomIssuerHistory(BaseModel):
    items: list[WarRoomHistoryItem]


class IssuerMeetingItem(BaseModel):
    item_number: str | None
    description: str | None
    proponent: str | None
    management_recommendation: str | None
    vote: str | None  # `split` when funds voted differently
    against_management: bool
    rationale: str | None


class IssuerMeeting(BaseModel):
    meeting_id: str
    meeting_date: str | None
    meeting_type: str | None
    source: str
    items: list[IssuerMeetingItem]


class IssuerMeetings(BaseModel):
    meetings: list[IssuerMeeting]


class SelectedProgramme(BaseModel):
    programme_id: str
    label: str
    covered: bool  # an open engagement works on it


class EngagementStep(BaseModel):
    name: str
    date: str | None


class NextStep(BaseModel):
    text: str
    due: str | None


class ActiveObjective(BaseModel):
    objective_id: str
    description: str | None
    target_date: str | None
    measured_by: str | None


class OpenPromise(BaseModel):
    commitment_id: str
    text: str
    made_at: str | None
    due: str | None
    contact_id: str | None


class StewardshipCommitment(BaseModel):
    commitment_id: str
    text: str
    made_at: str | None
    due: str | None
    status: Literal["open", "verified", "missed"]
    contact_id: str | None


class StewardshipEngagement(BaseModel):
    engagement_id: str
    company_id: str
    theme: str
    desk_theme: str  # one of the eight engagement themes, else as `theme`
    open: bool
    simulated: bool
    lead: str | None
    reason: str | None
    started_at: str | None
    step: str
    steps: list[EngagementStep]
    next_step: NextStep | None
    objectives: list[ActiveObjective]
    promises: list[OpenPromise]
    purpose: Literal["change", "information"]
    escalation_stage: EscalationStage
    escalation: list[Escalation]
    commitments: list[StewardshipCommitment]


class DiscussedPoint(BaseModel):
    question: str
    answer: str | None = None


ContactKind = Literal["call", "meeting", "letter", "email", "shareholder_meeting", "other"]


class StewardshipContact(BaseModel):
    contact_id: str
    engagement_id: str
    objective_id: str | None
    theme: str
    simulated: bool
    date: str | None
    kind: ContactKind
    title: str | None
    summary: str | None
    with_whom: str | None
    our_side: str | None
    place: str | None
    minutes: int | None
    answered: bool
    notes: str | None
    points: list[DiscussedPoint]
    sent_text: str | None
    step_before: str | None
    step_after: str | None
    logged_by: str | None
    file: str | None


class CompanyStewardship(BaseModel):
    programmes: list[SelectedProgramme]
    engagements: list[StewardshipEngagement]
    contacts: list[StewardshipContact]
