"""Research folders: one question worked on in seven fixed steps (spec research-folder). The order and the checks live in
`arp.domains.rd_lab.research_folder`. Router auth is `authorize` (viewer reads, analyst writes); an approval needs an approver."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import settings_dep
from arp.config import Settings
from arp.db.session import require_dsn
from arp.domains.rd_lab import public as rd_lab

router = APIRouter(prefix="/api/research-folders", tags=["research-folders"])


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class FolderIn(_Body):
    title: str = Field(min_length=1, max_length=200)


class VersionIn(_Body):
    """`version` names what the caller was shown; when the step changed since, the answer is 409."""

    version: int = Field(ge=0, description="0 for a step that is still empty.")


class StepIn(VersionIn):
    content: dict[str, Any]


class StepView(BaseModel):
    step: rd_lab.ResearchStep
    state: rd_lab.ResearchStepState
    needs_approval: bool
    record: rd_lab.ResearchStepRecord | None


class FolderLine(BaseModel):
    folder_id: str
    title: str
    created_by: str
    created_at: datetime
    next_step: rd_lab.ResearchStep | None
    run: rd_lab.ResearchRun | None


class FolderView(FolderLine):
    steps: list[StepView]


class CheckBrief(BaseModel):
    """What the second reader gets: everything the calculation rests on, and nothing it says."""

    question: dict[str, Any]
    sources: dict[str, Any]
    findings: dict[str, Any]
    assumptions: dict[str, Any]


def store(settings: Settings = Depends(settings_dep)) -> rd_lab.ResearchFolderStore:
    return rd_lab.ResearchFolderStore(require_dsn(settings))


def _line(folder: rd_lab.ResearchFolder) -> dict[str, Any]:
    return {**folder.model_dump(exclude={"steps"}), "next_step": rd_lab.next_research_step(folder)}


def _view(folder: rd_lab.ResearchFolder) -> FolderView:
    steps = [StepView(step=s, state=rd_lab.research_step_state(folder, s), needs_approval=s in rd_lab.APPROVED_RESEARCH_STEPS,
                      record=folder.steps.get(s)) for s in rd_lab.RESEARCH_STEPS]
    return FolderView(**_line(folder), steps=steps)


@router.get("")
def list_folders(folders: rd_lab.ResearchFolderStore = Depends(store)) -> list[FolderLine]:
    return [FolderLine(**_line(f)) for f in folders.all()]


@router.post("", status_code=201)
def create_folder(body: FolderIn, folders: rd_lab.ResearchFolderStore = Depends(store), user: Principal = Depends(current_user)) -> FolderView:
    return _view(folders.create(body.title, user.user_id))


@router.get("/{folder_id}")
def get_folder(folder_id: str, folders: rd_lab.ResearchFolderStore = Depends(store)) -> FolderView:
    return _view(folders.get(folder_id))


@router.put("/{folder_id}/steps/{step}")
def save_step(
    folder_id: str, step: rd_lab.ResearchStep, body: StepIn, folders: rd_lab.ResearchFolderStore = Depends(store),
    user: Principal = Depends(current_user),
) -> FolderView:
    return _view(folders.save(folder_id, step, body.content, body.version, user.user_id))


@router.post("/{folder_id}/calculate")
def calculate(
    folder_id: str, body: VersionIn, folders: rd_lab.ResearchFolderStore = Depends(store), user: Principal = Depends(current_user),
) -> FolderView:
    """Values every company of the approved assumptions with `value_company`."""
    return _view(folders.calculate(folder_id, body.version, user.user_id))


@router.post("/{folder_id}/steps/{step}/approve")
def approve_step(
    folder_id: str, step: rd_lab.ResearchStep, body: VersionIn, folders: rd_lab.ResearchFolderStore = Depends(store),
    user: Principal = Depends(require_role("approver")),
) -> FolderView:
    return _view(folders.approve(folder_id, step, body.version, user.user_id))


@router.post("/{folder_id}/run", status_code=202)
def run_agent(folder_id: str, settings: Settings = Depends(settings_dep), user: Principal = Depends(current_user)) -> FolderView:
    """The agent writes the next steps in the background until a person has to approve one."""
    return _view(rd_lab.start_research_run(require_dsn(settings), folder_id, user.user_id, settings))


@router.get("/{folder_id}/check-brief")
def check_brief(folder_id: str, folders: rd_lab.ResearchFolderStore = Depends(store)) -> CheckBrief:
    return CheckBrief(**folders.check_brief(folder_id))


@router.get("/{folder_id}/export", response_class=Response)
def export_folder(folder_id: str, folders: rd_lab.ResearchFolderStore = Depends(store)) -> Response:
    folder = folders.get(folder_id)
    return Response(rd_lab.research_folder_zip(folder), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{folder.folder_id}.zip"'})
