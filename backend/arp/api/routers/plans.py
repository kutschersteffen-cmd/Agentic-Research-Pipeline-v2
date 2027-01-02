"""Research Orchestrator API: draft, edit, approve, run and cancel plans (JSON steps, see plan_spec); save them as
templates."""
from __future__ import annotations

import asyncio
import math
from contextlib import suppress
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from arp.api.auth import Principal, current_user
from arp.job_runtime.jobs import RunBusy
from arp.orchestration import plan_spec
from arp.orchestration.plan_executor import PlanNotRunnable, cancel_plan, claim_plan
from arp.orchestration.plan_planner import PlanRejected, draft_plan, replan_plan, revise_plan, unknown_schemas
from arp.orchestration.plan_planner import check_sources as _check_sources
from arp.orchestration.plan_planner import current_planner_context as _context
from arp.orchestration.plan_store import (
    PlanNotFound,
    PlanNotReplannable,
    PlanNotRevisable,
    PlanNotTemplatable,
    PlanStore,
)
from arp.orchestration.plan_worker import enqueue_plan, plan_store
from arp.orchestration.task_plan import planner_frame, task_of_plan

router = APIRouter(prefix="/api/plans", tags=["plans"])


class DraftRequest(BaseModel):
    brief: str
    source_ask_id: str | None = None  # the ask whose `Draft a plan` sent this brief


class ScriptRequest(BaseModel):
    script: str | None = None
    budget_usd: float | None = None  # null removes the budget; leaving the key out keeps it


class ReviseRequest(BaseModel):
    instruction: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class TemplateRequest(BaseModel):
    name: str = Field(min_length=1)


class ApprovePlanRequest(BaseModel):
    preview_hash: str | None = None
    strict_inspect: bool = False


def _plan_preview_hash(plan: dict) -> str:
    import hashlib
    import json

    canonical = json.dumps(
        {"script": plan.get("script", ""), "budget_usd": plan.get("budget_usd"), "status": plan.get("status")},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]


def _get(store: PlanStore, plan_id: str) -> dict:
    try:
        return store.get(plan_id)
    except PlanNotFound as exc:
        raise HTTPException(404, f"Unknown plan: {plan_id}") from exc


def _current(store: PlanStore, plan_id: str) -> dict:
    """The plan; HTTP 409 when it is in the retired script format (checked before any status)."""
    plan = _get(store, plan_id)
    if not plan_spec.is_plan(plan["script"]):
        raise HTTPException(409, plan_spec.RETIRED)
    return plan


def _check_planned(steps: list[dict]) -> list[str]:
    """A plan the planner wrote: saved universes and runnable extraction schemas only."""
    return [*_check_sources(steps), *unknown_schemas(steps)]


@router.post("")
async def create_plan(req: DraftRequest, store: PlanStore = Depends(plan_store)) -> dict:
    from arp.api.deps import get_llm_client
    from arp.orchestration.ask_store import AskStore

    if req.source_ask_id is not None and not await asyncio.to_thread(AskStore(store.dsn).exists, req.source_ask_id):
        raise HTTPException(404, "ask not found")
    try:
        plan_id = await draft_plan(req.brief, get_llm_client(), store, await asyncio.to_thread(_context),
                                 check=_check_planned, source_ask_id=req.source_ask_id)
    except PlanRejected as exc:
        raise HTTPException(422, str(exc)) from exc
    return _get(store, plan_id)


@router.get("")
def list_plans(store: PlanStore = Depends(plan_store)) -> list[dict]:
    return store.list()


@router.get("/{plan_id}")
def get_plan(plan_id: str, store: PlanStore = Depends(plan_store)) -> dict:
    plan = _get(store, plan_id)
    return {
        **plan,
        "preview_hash": _plan_preview_hash(plan),
        "task": task_of_plan(store.dsn, plan),
        "calls": store.audited_calls(plan_id),
        "spent_usd": store.spent_usd(plan_id),
    }


@router.put("/{plan_id}")
def edit_plan(plan_id: str, req: ScriptRequest, store: PlanStore = Depends(plan_store)) -> dict:
    """New steps or a budget return the plan to draft for a new approval. A budget alone keeps every stored call."""
    if _get(store, plan_id)["status"] in {"running", "awaiting_review"}:
        raise HTTPException(409, "plan is already running")
    if req.script is None and "budget_usd" not in req.model_fields_set:
        raise HTTPException(422, "send script or budget_usd")
    if req.budget_usd is not None and not (math.isfinite(req.budget_usd) and req.budget_usd >= 0):
        raise HTTPException(422, "budget_usd must be a finite number >= 0, or null for no budget")
    if req.script is not None:
        try:
            store.update_script(plan_id, req.script, check=_check_sources)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    if "budget_usd" in req.model_fields_set:
        store.set_budget(plan_id, req.budget_usd)
    return _get(store, plan_id)


@router.post("/{plan_id}/approve")
def approve_plan(
    plan_id: str,
    req: ApprovePlanRequest | None = None,
    store: PlanStore = Depends(plan_store),
    principal: Principal = Depends(current_user),
) -> dict:
    from arp.config import get_settings
    from arp.core.auth import ROLE_RANK, needs_second_person

    plan = _current(store, plan_id)
    if plan["status"] != "draft":
        raise HTTPException(409, "only a draft plan can be approved")
    expected = _plan_preview_hash(plan)
    if req is not None and req.strict_inspect and not req.preview_hash:
        raise HTTPException(409, "preview_hash is required when strict_inspect is enabled")
    if req is not None and req.preview_hash is not None and req.preview_hash != expected:
        raise HTTPException(409, "plan changed since inspection; refresh and confirm again")
    if get_settings().plan_require_four_eyes:
        if ROLE_RANK.get(principal.role, -1) < ROLE_RANK["approver"]:
            raise HTTPException(403, "approver role is required to approve a plan")
        creator = plan.get("created_by")
        if creator and needs_second_person(principal.user_id, [creator], principal.approves_own):
            raise HTTPException(403, "plan creator cannot self-approve when four-eyes policy is enabled")
    store.approve(plan_id, principal.user_id)
    return _get(store, plan_id)


@router.post("/{plan_id}/replan")
async def replan(plan_id: str, store: PlanStore = Depends(plan_store),
                 principal: Principal = Depends(current_user)) -> dict:
    """The planner writes the steps for the failed plan's remaining work; it comes back as a draft to approve."""
    from arp.api.deps import get_llm_client

    if _current(store, plan_id)["status"] != "failed":
        raise HTTPException(409, "only a failed plan can be re-planned")
    system, context = await asyncio.to_thread(planner_frame, store.dsn, plan_id, _context)
    try:
        await replan_plan(plan_id, get_llm_client(), store, context, principal.user_id, check=_check_sources, system=system)
    except PlanNotReplannable as exc:
        raise HTTPException(409, str(exc)) from exc
    except PlanRejected as exc:
        raise HTTPException(422, str(exc).splitlines()) from exc
    return _get(store, plan_id)


@router.post("/{plan_id}/revise")
async def revise(plan_id: str, req: ReviseRequest, store: PlanStore = Depends(plan_store),
                 principal: Principal = Depends(current_user)) -> dict:
    """The planner changes the steps of a draft as the person says in words; it stays a draft to approve."""
    from arp.api.deps import get_llm_client

    _current(store, plan_id)
    system, context = await asyncio.to_thread(planner_frame, store.dsn, plan_id, _context)
    try:
        await revise_plan(plan_id, req.instruction, get_llm_client(), store, context, principal.user_id, check=_check_planned, system=system)
    except PlanNotRevisable as exc:
        raise HTTPException(409, str(exc)) from exc
    except PlanRejected as exc:
        raise HTTPException(422, str(exc)) from exc
    return _get(store, plan_id)


@router.post("/{plan_id}/run", status_code=202)
async def start_plan(plan_id: str, store: PlanStore = Depends(plan_store)) -> dict:
    """Claims the plan and queues its job; `arp worker run` runs it."""
    _current(store, plan_id)
    try:
        await asyncio.to_thread(claim_plan, store, plan_id, take_over=False)  # the worker takes over orphans
    except PlanNotRunnable as exc:
        raise HTTPException(409, str(exc)) from exc
    with suppress(RunBusy):  # the plan worker's scan queued it between the claim and here
        await asyncio.to_thread(enqueue_plan, store, plan_id)
    return {"plan_id": plan_id, "status": "running"}


@router.post("/{plan_id}/cancel")
def cancel(plan_id: str, store: PlanStore = Depends(plan_store)) -> dict:
    _get(store, plan_id)
    try:
        cancel_plan(plan_id, store)
    except PlanNotRunnable as exc:
        raise HTTPException(409, str(exc)) from exc
    return _get(store, plan_id)


@router.post("/{plan_id}/template")
def save_template(plan_id: str, req: TemplateRequest, store: PlanStore = Depends(plan_store),
                  principal: Principal = Depends(current_user)) -> dict:
    _current(store, plan_id)
    try:
        return store.save_template(plan_id, req.name, principal.user_id)
    except PlanNotTemplatable as exc:
        raise HTTPException(409, str(exc)) from exc
