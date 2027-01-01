"""The run trace over HTTP (spec argus-run-backend, slice 1): a run's attempts, its progress per company and stage, its
model calls, and one call with its prompt and answer. Raw prompts and answers need the role `analyst`; a `viewer`
sees summaries, tokens and timing. Also the log of the calls outside a run (spec model-call-log), whose text only the
person who asked can read."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from arp.api.auth import Principal, current_user
from arp.api.deps import get_run_store
from arp.core.auth import ROLE_RANK
from arp.db import trace_store
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.db.trace_models import ModelCall, ModelCallChunk
from arp.extraction.pipeline import load_run_schema
from arp.job_runtime.run_progress import RunCompanyProgress, run_company_progress
from arp.schemas.common import JobStatus, RunManifest

router = APIRouter(tags=["run trace"])


class Attempt(BaseModel):
    attempt_no: int
    status: str
    started_at: datetime
    ended_at: datetime | None
    resumed_from: int | None
    principal: str | None


class RunProgress(BaseModel):
    companies: list[RunCompanyProgress]


class CallChunk(BaseModel):
    chunk_id: str
    rank: int
    sent: bool


class CallSummary(BaseModel):
    call_id: int
    attempt_no: int
    company_id: str  # the run's CompanyRef.company_id
    field_id: str | None
    field_ids: list[str]
    stage: str
    role: str
    provider: str
    model: str
    model_revision: str | None
    configured_model: str | None
    prompt_version: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_creation_tokens: int
    cost_usd: float | None
    seconds: float
    error: str | None
    fallback_from: str | None
    retry_no: int
    created_at: datetime
    chunks: list[CallChunk]


class CallDetail(CallSummary):
    attempt_no: int | None  # null, as the next three, for a call outside a run
    company_id: str | None
    stage: str | None
    role: str | None
    step: str | None
    job_id: int | None
    system: str | None
    prompt: str | None
    answer: dict | list | None
    redacted: bool


class StepTotals(BaseModel):
    step: str
    calls: int
    failed: int
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    last_at: datetime


class OwnCall(BaseModel):
    """A call outside the Argus run trace. Whoever reads the list learns only whether a call is their own, not whose it is."""

    call_id: int
    step: str
    job_id: int | None
    model: str
    provider: str
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    seconds: float
    failed: bool
    mine: bool
    created_at: datetime


def _summary(row: ModelCall, chunks: list[ModelCallChunk]) -> dict:
    columns = {name: getattr(row, name) for name in CallSummary.model_fields if hasattr(row, name)}
    return columns | {"company_id": row.company_key, "chunks": [CallChunk.model_validate(c, from_attributes=True) for c in chunks]}


def _known_run(run_store: RunStore, run_id: str) -> RunManifest:
    manifest = run_store.load_manifest(run_id)
    if manifest is None:
        raise HTTPException(404, "Run not found")
    return manifest


@router.get("/api/runs/{run_id}/attempts", response_model=list[Attempt])
def read_attempts(run_id: str, run_store: RunStore = Depends(get_run_store)) -> list[Attempt]:
    _known_run(run_store, run_id)
    with transaction() as s:
        return [Attempt.model_validate(a, from_attributes=True) for a in trace_store.attempts(s, run_id)]


@router.get("/api/runs/{run_id}/progress", response_model=RunProgress)
def read_progress(run_id: str, run_store: RunStore = Depends(get_run_store)) -> RunProgress:
    manifest = _known_run(run_store, run_id)
    schema = load_run_schema(run_store, run_id)
    total = len(schema.fields) if schema else None
    companies = run_store.load_companies(run_id) or []
    with transaction() as s:
        by_company = trace_store.newest_by_company(s, run_id)
        no_events = not by_company  # a completed run that stored none shows its companies as done (audit F4-05)
        run_completed = no_events and manifest.status == JobStatus.COMPLETED
        if manifest.status == JobStatus.CANCELLED:
            ended = run_store.done_keys(run_id, include_errors=True)  # a company the stop dropped half read shows as not read
            by_company = {key: rows for key, rows in by_company.items() if key in ended}
        return RunProgress(companies=[
            run_company_progress(c.company_id, c.name, by_company.get(c.company_id, []), total, run_completed=run_completed)
            for c in companies])


@router.get("/api/runs/{run_id}/calls", response_model=list[CallSummary])
def read_calls(
    run_id: str, company_id: str | None = None, field_id: str | None = None, stage: str | None = None,
    attempt: int | None = None, run_store: RunStore = Depends(get_run_store),
) -> list[dict]:
    _known_run(run_store, run_id)
    with transaction() as s:
        rows = trace_store.calls(s, run_id, company_key=company_id, field_id=field_id, stage=stage, attempt_no=attempt)
        return [_summary(row, chunks) for row, chunks in rows]


@router.get("/api/model-calls/steps", response_model=list[StepTotals])
def read_steps(days: int = Query(30, ge=1, le=365)) -> list[StepTotals]:
    with transaction() as s:
        return [StepTotals.model_validate(row, from_attributes=True) for row in trace_store.step_totals(s, days)]


@router.get("/api/model-calls", response_model=list[OwnCall])
def read_own_calls(limit: int = Query(100, ge=1, le=500), user: Principal = Depends(current_user)) -> list[dict]:
    with transaction() as s:
        return [{name: getattr(row, name) for name in OwnCall.model_fields if name not in ("failed", "mine")}
                | {"failed": row.error is not None, "mine": row.asked_by == user.user_id}
                for row in trace_store.own_calls(s, limit)]


def _may_read_text(row: ModelCall, user: Principal) -> bool:
    if row.run_id is None:
        return row.asked_by == user.user_id  # no role opens somebody else's question
    return ROLE_RANK[user.role] >= ROLE_RANK["analyst"]


@router.get("/api/model-calls/{call_id}", response_model=CallDetail)
def read_call(call_id: int, user: Principal = Depends(current_user)) -> dict:
    with transaction() as s:
        row = trace_store.call(s, call_id)
        if row is None:
            raise HTTPException(404, "Model call not found")
        chunks = trace_store.call_chunks(s, call_id)
        redacted = not _may_read_text(row, user)
        raw = {"system": None, "prompt": None, "answer": None} if redacted else {
            "system": row.system, "prompt": row.prompt, "answer": row.answer}
        if redacted and row.run_id is None:
            raw["error"] = None  # it can quote the question
        return {**_summary(row, chunks), "step": row.step, "job_id": row.job_id, **raw, "redacted": redacted}
