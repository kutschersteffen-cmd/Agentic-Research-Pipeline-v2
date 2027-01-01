"""Task files over HTTP (spec task-files): upload a colleague's task, read it, and have a plan drafted from it."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from arp.api.auth import Principal, current_user
from arp.api.routers.plans import get_plan
from arp.orchestration.plan_planner import PlanRejected
from arp.orchestration.plan_store import PlanStore
from arp.orchestration.plan_worker import plan_store
from arp.orchestration.task_files import TaskFile, TaskFiles
from arp.orchestration.task_plan import draft_from_task, newest_plans

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


class TaskText(BaseModel):
    text: str


class TaskRow(BaseModel):
    task_id: str
    name: str
    version: int
    steps: int
    uploaded_by: str
    uploaded_at: str
    plan_id: str | None
    plan_status: str | None


def _files(store: PlanStore = Depends(plan_store)) -> TaskFiles:
    return TaskFiles(store.dsn)


@router.post("", status_code=201)
def add_task(req: TaskText, files: TaskFiles = Depends(_files), principal: Principal = Depends(current_user)) -> TaskFile:
    return files.add(req.text, principal.user_id)


@router.post("/{task_id}/versions", status_code=201)
def add_version(task_id: str, req: TaskText, files: TaskFiles = Depends(_files), principal: Principal = Depends(current_user)) -> TaskFile:
    return files.add_version(task_id, req.text, principal.user_id)


@router.get("")
def list_tasks(files: TaskFiles = Depends(_files), store: PlanStore = Depends(plan_store)) -> list[TaskRow]:
    """The newest upload first, each with the newest plan drafted from it."""
    plans = newest_plans(store)

    def row(t: TaskFile) -> TaskRow:
        plan = plans.get(t.task_id, {})
        return TaskRow(**t.model_dump(exclude={"steps", "text"}), steps=len(t.steps), plan_id=plan.get("id"), plan_status=plan.get("status"))

    return [row(t) for t in files.newest()]


@router.get("/{task_id}")
def get_task(task_id: str, version: int | None = None, files: TaskFiles = Depends(_files)) -> TaskFile:
    return files.get(task_id, version)


@router.post("/{task_id}/plan", status_code=201)
async def draft(task_id: str, files: TaskFiles = Depends(_files), store: PlanStore = Depends(plan_store)) -> dict:
    """A draft plan from the newest version; nothing runs before a person approves it."""
    from arp.api.deps import get_llm_client

    task = await asyncio.to_thread(files.get, task_id)
    try:
        plan_id = await draft_from_task(task, get_llm_client(), store)
    except PlanRejected as exc:
        raise HTTPException(422, str(exc)) from exc
    return await asyncio.to_thread(get_plan, plan_id, store)
