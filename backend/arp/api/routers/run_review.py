"""The run review agent over HTTP (spec run-review-agent): up to five suggestions for the next run of a finished
extraction run. Nothing here applies a suggestion; PATCH records what the person did."""

from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from arp.api.auth import Principal, require_role
from arp.api.deps import get_run_store, settings_dep
from arp.config import Settings
from arp.core.safe_path import UnsafeIdentifierError
from arp.db.session import require_dsn
from arp.job_runtime.jobs import enqueue, settings_patch
from arp.run_review.facts import LOOKED_AT_LABELS, stage_costs
from arp.run_review.store import ReviewStore, StoredReview, Suggestion, SuggestionStateError
from arp.schemas.common import JobStatus, RunManifest
from arp.storage.run_store import RunStore

router = APIRouter(prefix="/api/runs", tags=["run review"])
_FINISHED = (JobStatus.COMPLETED, JobStatus.PARTIALLY_COMPLETED)


class LookedAt(BaseModel):
    label: str
    count: int


class StageCostRow(BaseModel):
    stage: str
    label: str
    cost_usd: float
    calls: int
    seconds: int


class RunReviewSuggestions(BaseModel):
    run_id: str
    status: Literal["none", "running", "done", "failed"]
    started_at: str | None
    finished_at: str | None
    error: str | None
    suggestions: list[Suggestion]
    dropped: int
    looked_at: list[LookedAt]
    cost_by_stage: list[StageCostRow]


class SuggestionStateRequest(BaseModel):
    state: Literal["applied", "dismissed"]


def _run(run_store: RunStore, run_id: str) -> RunManifest:
    try:
        manifest = run_store.load_manifest(run_id)
    except UnsafeIdentifierError:
        manifest = None
    if manifest is None:
        raise HTTPException(404, "Run not found")
    return manifest


def _view(settings: Settings, review: StoredReview) -> RunReviewSuggestions:
    stages, _, _ = stage_costs(require_dsn(settings), review.run_id)
    return RunReviewSuggestions(
        **review.model_dump(exclude={"looked_at_counts"}),
        looked_at=[LookedAt(label=label, count=n) for label, n in zip(LOOKED_AT_LABELS, review.looked_at_counts, strict=True)],
        cost_by_stage=[StageCostRow(stage=s.stage, label=s.label, cost_usd=float(round(s.cost, 4)), calls=s.calls,
                                    seconds=round(s.seconds)) for s in stages])


@router.get("/{run_id}/review-suggestions")
def get_review_suggestions(
    run_id: str, run_store: RunStore = Depends(get_run_store), settings: Settings = Depends(settings_dep),
) -> RunReviewSuggestions:
    _run(run_store, run_id)
    return _view(settings, ReviewStore(require_dsn(settings)).read(run_id))


def _enqueue(settings: Settings, run_id: str) -> None:
    """The review's job, last: the `running` review it ends is already stored. If no job can be queued the review fails."""
    try:
        enqueue(require_dsn(settings), "run_review", {"run_id": run_id, "settings": settings_patch(settings)})
    except Exception:
        ReviewStore(require_dsn(settings)).fail_running(run_id)
        raise


def _start(settings: Settings, run_store: RunStore, run_id: str) -> tuple[StoredReview, bool]:
    manifest = _run(run_store, run_id)
    if manifest.run_type != "extraction" or manifest.status not in _FINISHED:
        raise HTTPException(409, "Only a finished extraction run can be reviewed.")
    return ReviewStore(require_dsn(settings)).start(run_id)


@router.post("/{run_id}/review-suggestions", status_code=202, dependencies=[Depends(require_role("analyst"))])
async def post_review_suggestions(
    run_id: str, run_store: RunStore = Depends(get_run_store), settings: Settings = Depends(settings_dep),
) -> RunReviewSuggestions:
    """Starts the review as a task; read it with GET until `status` is `done` or `failed`. A review that is already
    running is returned unchanged."""
    review, started = await asyncio.to_thread(_start, settings, run_store, run_id)
    if started:
        await asyncio.to_thread(_enqueue, settings, run_id)
    return await asyncio.to_thread(_view, settings, review)


@router.patch("/{run_id}/review-suggestions/{suggestion_id}")
def patch_review_suggestion(
    run_id: str, suggestion_id: str, body: SuggestionStateRequest, run_store: RunStore = Depends(get_run_store),
    settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst")),
) -> Suggestion:
    """Records that the person applied or dismissed the suggestion; it applies nothing itself."""
    _run(run_store, run_id)
    try:
        return ReviewStore(require_dsn(settings)).set_state(run_id, suggestion_id, body.state, principal.name)
    except SuggestionStateError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
