"""Voting recommendation routes (spec stewardiq-stewardos, slice 1): meetings with their items, governance facts and
recommendations, evaluation against the active `voting_guidelines`, sign-off and the audit check. Recommendation
only: nothing here sends a vote anywhere. Reads need a signed-in user, writes `analyst`; approving and rejecting an
override need `approver` and a second person (`check_approval`)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import get_stream_store, settings_dep
from arp.config import Settings
from arp.db.session import require_dsn, transaction
from arp.domains.stewardiq import vote_store, vote_workflow
from arp.domains.stewardiq.public import ApprovalRefused
from arp.stewardship.config_store import PolicyStore, StreamStore

router = APIRouter(prefix="/api/stewardship/voting", tags=["stewardship"])
POLICY = "voting_guidelines"


class MeetingRow(BaseModel):
    meeting_id: str
    company_name: str | None
    meeting_date: datetime | None
    items: int
    open_items: int
    against_items: int


class Benchmark(BaseModel):
    value: float
    median: float
    percentile: int
    peers: int


class Fact(BaseModel):
    fact_id: str
    meeting_id: str
    director_name: str | None
    fact_key: str
    value_num: float | None
    value_bool: bool | None
    value_text: str | None
    document_id: str | None
    page: int | None
    quote: str | None
    grounded: bool
    source: str
    created_by: str
    created_at: datetime


class MeetingFact(Fact):
    benchmark: Benchmark | None = None


class TraceEntry(BaseModel):
    issue_id: str
    outcome: Literal["fired", "passed", "missing", "skipped", "not_checked"]
    reason: str
    fact_ids: list[str]


class Recommendation(BaseModel):
    rec_id: str
    item_id: str
    meeting_id: str
    policy_version: int
    item_kind: str
    director_name: str | None
    policy_direction: str
    final_direction: str
    status: Literal["evaluated", "refer", "override_requested", "approved"]
    trace: list[TraceEntry]
    evaluated_by: str
    override_by: str | None
    override_reason: str | None
    approved_by: str | None
    approved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class FiledVote(BaseModel):
    vote: str
    vote_label: str | None
    source: str
    shares_voted: float | None
    against_management: bool | None
    decided_by: str | None


class MeetingItem(BaseModel):
    item_id: str
    item_number: str | None
    description: str | None
    kind: str
    director_name: str | None
    management_recommendation: str | None
    recommendation: Recommendation | None
    filed_votes: list[FiledVote]


class MeetingDetail(BaseModel):
    meeting_id: str
    company_id: str | None
    company_uuid: uuid.UUID | None
    company_name: str | None
    isin: str | None
    meeting_date: datetime | None
    meeting_type: str | None
    items: list[MeetingItem]
    facts: list[MeetingFact]


class EvaluateResult(BaseModel):
    evaluated: int
    unchanged: int
    skipped_approved: int
    skipped_override: int
    policy_version: int


class FactIn(BaseModel):
    fact_key: str
    director_name: str | None = None
    value_num: float | None = None
    value_bool: bool | None = None
    value_text: str | None = None
    document_id: str | None = None
    page: int | None = None
    quote: str | None = None


class Document(BaseModel):
    document_id: str
    title: str
    form: str | None
    filed_at: date | None
    source_url: str | None
    text: str


class OverrideIn(BaseModel):
    direction: str
    reason: str


class AuditResult(BaseModel):
    valid: bool
    events: int
    broken_event_ids: list[int]


def _run(settings: Settings, fn, *args, **kwargs):
    """One transaction of the vote store, its refusals mapped to HTTP errors."""
    try:
        with transaction(require_dsn(settings)) as session:
            return fn(session, *args, **kwargs)
    except vote_store.NotFound as e:
        raise HTTPException(404, str(e)) from None
    except vote_store.BadFact as e:
        raise HTTPException(422, str(e)) from None
    except vote_workflow.VoteRefused as e:
        raise HTTPException(e.status, e.message) from None
    except ApprovalRefused as e:
        raise HTTPException(403, str(e)) from None


@router.get("/meetings", response_model=list[MeetingRow])
def list_meetings(status: Literal["open", "all"] = "open", limit: int = 200, settings: Settings = Depends(settings_dep)) -> list[dict]:
    return _run(settings, vote_store.list_meetings, status, max(1, min(limit, 1000)))


@router.get("/meetings/{meeting_id}", response_model=MeetingDetail)
def get_meeting(meeting_id: str, settings: Settings = Depends(settings_dep)) -> dict:
    return _run(settings, vote_store.meeting_detail, meeting_id)


@router.post("/meetings/{meeting_id}/evaluate", response_model=EvaluateResult)
def evaluate_meeting(
    meeting_id: str,
    settings: Settings = Depends(settings_dep),
    streams: StreamStore = Depends(get_stream_store),
    principal: Principal = Depends(require_role("analyst")),
) -> dict:
    policies = PolicyStore(streams.root)
    version = policies.active_version(POLICY)
    positions = policies.content(POLICY, version)["positions"]
    return _run(settings, vote_store.evaluate_meeting, meeting_id, positions, version, principal.user_id, principal.role)


@router.post("/meetings/{meeting_id}/facts", response_model=Fact, status_code=201)
def post_fact(
    meeting_id: str, body: FactIn, settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_role("analyst")),
) -> dict:  # fmt: skip
    return _run(settings, vote_store.new_fact, meeting_id, body.model_dump(), "manual", principal.user_id)


@router.get("/documents/{document_id}", response_model=Document)
def get_document(document_id: str, settings: Settings = Depends(settings_dep)) -> dict:
    return _run(settings, vote_store.get_document, document_id)


def _act(settings: Settings, rec_id: str, action: str, principal: Principal, **args) -> dict:
    return _run(settings, vote_store.act, rec_id, action, principal.user_id, principal.role, **args)


@router.post("/recommendations/{rec_id}/override", response_model=Recommendation)
def post_override(rec_id: str, body: OverrideIn, settings: Settings = Depends(settings_dep),
                  principal: Principal = Depends(require_role("analyst"))) -> dict:  # fmt: skip
    return _act(settings, rec_id, "override", principal, direction=body.direction, reason=body.reason)


@router.post("/recommendations/{rec_id}/reject-override", response_model=Recommendation)
def post_reject_override(rec_id: str, settings: Settings = Depends(settings_dep),
                         principal: Principal = Depends(require_role("analyst"))) -> dict:  # fmt: skip
    return _act(settings, rec_id, "reject_override", principal)


@router.post("/recommendations/{rec_id}/approve", response_model=Recommendation)
def post_approve(rec_id: str, settings: Settings = Depends(settings_dep),
                 principal: Principal = Depends(require_role("analyst"))) -> dict:  # fmt: skip
    return _act(settings, rec_id, "approve", principal)


@router.get("/audit/verify", response_model=AuditResult)
def get_audit_verify(settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    return _run(settings, vote_store.verify_audit)
