"""API models of the stewardship priority worklist (spec `stewardship-priority-worklist`)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class Observed(BaseModel):
    value: float | str | bool
    simulated: bool


class Grade(Observed):
    label: str
    provenance: Literal["live_ratified", "observed", "simulated"]


class CommitmentFlag(BaseModel):
    kind: Literal["overdue", "broken"]
    message: str


class TriggerCounts(BaseModel):
    high: int
    medium: int
    low: int


class NextMeeting(BaseModel):
    days: int
    estimated: bool
    last_meeting: str


class ScorePart(BaseModel):
    id: str
    weight: int
    normalised: float
    points: float
    empty: bool


class Selection(BaseModel):
    status: Literal["proposed", "confirmed"]
    proposed_by: str
    proposed_at: str
    confirmed_by: str | None
    confirmed_at: str | None
    weights_version: int


class ProgrammeChip(BaseModel):
    programme_id: str
    name: str
    status: Literal["proposed", "confirmed"]


class Engaged(BaseModel):
    yes: bool
    last: str | None


class HeldIn(BaseModel):
    portfolio_id: str
    name: str
    weight_pct: float | None
    market_value_eur_m: float
    selection_status: Literal["proposed", "confirmed"] | None


class SelectedElsewhere(BaseModel):
    scope: str
    label: str
    status: Literal["proposed", "confirmed"]


class LatestNote(BaseModel):
    text: str
    by: str
    at: str


class NotesSummary(BaseModel):
    count: int
    latest: LatestNote | None


class WorklistRow(BaseModel):
    issuer_id: str
    company: str
    sector: str
    identifier: str
    engaged: Engaged
    last_topics: list[str]
    norms_violation: Observed | None
    esg_extra: dict[str, Observed]
    equity_held_eur_m: float
    ownership_pct: Observed | None
    holdings_weight_pct: float | None
    aum_held_eur_m: float | None
    coverage_tier: str
    coverage_tier_confirmed: bool
    triggers: TriggerCounts
    new_high_trigger: bool
    open_engagements: int
    escalated: int
    overdue_commitments: int
    broken_commitments: int
    commitment_flags: list[CommitmentFlag]
    next_meeting: NextMeeting | None
    transition_grade: Grade | None
    esg_score: Observed | None
    controversy: Observed | None
    carbon_intensity: Observed | None
    score: float
    parts: list[ScorePart]
    selection: Selection | None
    programmes: list[ProgrammeChip]
    held_in: list[HeldIn]
    selected_elsewhere: list[SelectedElsewhere]
    notes: NotesSummary


class WorklistScope(BaseModel):
    key: str
    label: str
    kind: str
    companies: int


class WeightsVersion(BaseModel):
    version: int
    activated_by: str | None
    activated_at: str | None


class Worklist(BaseModel):
    as_of: str
    universe_note: str | None
    scope: WorklistScope
    weights: WeightsVersion
    cycle: str
    rows: list[WorklistRow]


class Confirmed(BaseModel):
    confirmed: int


class Programme(BaseModel):
    programme_id: str
    name: str
    built_in: bool
    created_by: str | None
    created_at: str | None
    confirmed: int
    proposed: int


class ProgrammeList(BaseModel):
    programmes: list[Programme]


class ProgrammeMember(BaseModel):
    issuer_id: str
    company: str
    status: Literal["proposed", "confirmed", "ended"]
    proposed_by: str
    proposed_at: str
    confirmed_by: str | None
    confirmed_at: str | None
    ended_by: str | None
    ended_at: str | None
    end_reason: str | None


class ProgrammeDetail(Programme):
    members: list[ProgrammeMember]


class ProgrammeCreate(BaseModel):
    name: str


class ProgrammeMembersChange(BaseModel):
    add: list[str] = []
    remove: list[str] = []
    end: list[str] = []
    reason: str | None = None


class SuggestedIssue(BaseModel):
    issue_id: str
    fir_theme: str


class ProgrammeSuggestion(BaseModel):
    issuer_id: str
    company: str
    issues: list[SuggestedIssue]


class ProgrammeSuggestions(BaseModel):
    suggestions: list[ProgrammeSuggestion]
