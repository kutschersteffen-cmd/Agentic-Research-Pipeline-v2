"""Research folders: one question worked on in seven fixed steps (spec research-folder). The order and the checks live in
`arp.domains.rd_lab.research_folder`. Router auth is `authorize` (viewer reads, analyst writes); an approval needs an approver."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import httpx
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import get_xbrl_source, settings_dep
from arp.api.routers.sec_data import sec_failure
from arp.config import Settings
from arp.db.session import require_dsn
from arp.domains.data_hub import public as data_hub
from arp.domains.rd_lab import public as rd_lab
from arp.ingestion.xbrl import XbrlFactSource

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


class OverruleIn(VersionIn):
    problem: str = Field(min_length=1, description="The objection as the check shows it.")
    reason: str = Field(min_length=1, max_length=1000)


class LimitsIn(_Body):
    limits: rd_lab.WatchLimits = Field(description="Per assumption the lowest and the highest value it may take.")

    @model_validator(mode="after")
    def _ordered(self) -> LimitsIn:
        if any(low >= high for low, high in self.limits.values()):
            raise ValueError("the first number must be smaller than the second")
        return self


class WatchDecisionIn(_Body):
    choice: rd_lab.WatchChoice
    reason: str = Field(min_length=1, max_length=1000)
    reports: list[str] = Field(min_length=1, description="The newest report of each company as shown; 409 when a newer one was read since.")


class WatchCell(BaseModel):
    state: rd_lab.WatchState
    reading: rd_lab.WatchReading


class WatchColumn(rd_lab.WatchReport):
    """A report that was read, with a cell per assumption it says something about."""

    cells: dict[str, WatchCell]
    left_out: list[str]


class WatchView(BaseModel):
    items: list[rd_lab.WatchItem]
    reports: list[WatchColumn]
    unread: list[rd_lab.WatchReport]
    not_watched: list[str]
    decisions: list[rd_lab.WatchDecision]
    run: rd_lab.WatchRun | None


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
    question: str  # empty until somebody writes it
    companies: int
    next_step: rd_lab.ResearchStep | None
    next_state: rd_lab.ResearchStepState | None
    run: rd_lab.ResearchRun | None
    watch_phase: rd_lab.ResearchWatchPhase | None  # null while the folder is not watched


class FilingYear(BaseModel):
    """The 10-K the agent would take a company's figures from."""

    company: str
    period_end: str | None
    missing: list[str]


class FolderView(FolderLine):
    steps: list[StepView]
    watch: WatchView | None


class CheckBrief(BaseModel):
    """What the second reader gets: everything the calculation rests on, and nothing it says."""

    question: dict[str, Any]
    sources: dict[str, Any]
    findings: dict[str, Any]
    assumptions: dict[str, Any]


def store(settings: Settings = Depends(settings_dep)) -> rd_lab.ResearchFolderStore:
    return rd_lab.ResearchFolderStore(require_dsn(settings))


def _line(folder: rd_lab.ResearchFolder) -> dict[str, Any]:
    step, question = rd_lab.next_research_step(folder), folder.steps.get("question")
    asked = question.content if question else {"question": "", "companies": []}
    return {**folder.model_dump(exclude={"steps", "watch"}), "question": asked["question"], "companies": len(asked["companies"]),
            "next_step": step, "next_state": rd_lab.research_step_state(folder, step) if step else None, "watch_phase": rd_lab.research_watch_phase(folder)}


def _view(folder: rd_lab.ResearchFolder) -> FolderView:
    steps = [StepView(step=s, state=rd_lab.research_step_state(folder, s), needs_approval=s in rd_lab.APPROVED_RESEARCH_STEPS,
                      record=folder.steps.get(s)) for s in rd_lab.RESEARCH_STEPS]
    return FolderView(**_line(folder), steps=steps, watch=folder.watch and _watch(folder.watch))


def _watch(watch: rd_lab.ResearchWatch) -> WatchView:
    items = {i.id: i for i in watch.items}
    columns = [WatchColumn(**r.model_dump(exclude={"readings"}),
                           cells={key: WatchCell(state=rd_lab.watch_state(items[key], reading), reading=reading) for key, reading in r.readings.items()})
               for r in watch.reports]
    return WatchView(**watch.model_dump(include={"items", "unread", "not_watched", "decisions", "run"}), reports=columns)


@router.get("")
def list_folders(folders: rd_lab.ResearchFolderStore = Depends(store)) -> list[FolderLine]:
    return [FolderLine(**_line(f)) for f in folders.all()]


@router.post("", status_code=201)
def create_folder(body: FolderIn, folders: rd_lab.ResearchFolderStore = Depends(store), user: Principal = Depends(current_user)) -> FolderView:
    return _view(folders.create(body.title, user.user_id))


@router.get("/filing-year")
async def filing_year(company: str, facts: XbrlFactSource = Depends(get_xbrl_source), settings: Settings = Depends(settings_dep)) -> FilingYear:
    """Whether the agent will find the company's figures at the SEC; 422 says why not, so that a person can enter them first."""
    try:
        found = await data_hub.newest_filing_figures(require_dsn(settings), facts, company, date.today())
    except httpx.HTTPError as exc:
        raise sec_failure(exc) from None
    return FilingYear(company=company, period_end=found.period_end, missing=found.missing)


@router.get("/{folder_id}")
def get_folder(folder_id: str, folders: rd_lab.ResearchFolderStore = Depends(store)) -> FolderView:
    return _view(folders.get(folder_id))


@router.put("/{folder_id}/steps/{step}")
def save_step(
    folder_id: str, step: rd_lab.ResearchStep, body: StepIn, folders: rd_lab.ResearchFolderStore = Depends(store),
    user: Principal = Depends(current_user),
) -> FolderView:
    return _view(folders.save(folder_id, step, body.content, body.version, user.user_id))


@router.put("/{folder_id}/figures")
def give_figures(
    folder_id: str, body: rd_lab.GivenFigures, folders: rd_lab.ResearchFolderStore = Depends(store), user: Principal = Depends(current_user),
) -> FolderView:
    """A company's figures from a person. The sources stay approved; the assumptions are written again."""
    return _view(folders.give_figures(folder_id, body, user.user_id))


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


@router.post("/{folder_id}/check/overrule")
def overrule_objection(
    folder_id: str, body: OverruleIn, folders: rd_lab.ResearchFolderStore = Depends(store),
    user: Principal = Depends(require_role("approver")),
) -> FolderView:
    """An objection of the check that a person finds wrong. It stays in the folder with the reason, and the report names it."""
    return _view(folders.overrule(folder_id, body.version, body.problem, body.reason, user.user_id))


@router.post("/{folder_id}/run", status_code=202)
def run_agent(folder_id: str, settings: Settings = Depends(settings_dep), user: Principal = Depends(current_user)) -> FolderView:
    """The agent writes the next steps in the background until a person has to approve one."""
    return _view(rd_lab.start_research_run(require_dsn(settings), folder_id, user.user_id, settings))


@router.post("/{folder_id}/watch", status_code=202)
def read_reports(folder_id: str, settings: Settings = Depends(settings_dep), user: Principal = Depends(current_user)) -> FolderView:
    """Holds the finished folder against the reports its companies filed since, in the background. The first call starts the watch."""
    return _view(rd_lab.start_research_watch(require_dsn(settings), folder_id, user.user_id, settings))


@router.put("/{folder_id}/watch/limits")
def set_watch_limits(
    folder_id: str, body: LimitsIn, folders: rd_lab.ResearchFolderStore = Depends(store), user: Principal = Depends(require_role("approver")),
) -> FolderView:
    return _view(folders.set_limits(folder_id, body.limits))


@router.post("/{folder_id}/watch/decision")
def decide_on_thesis(
    folder_id: str, body: WatchDecisionIn, folders: rd_lab.ResearchFolderStore = Depends(store),
    user: Principal = Depends(require_role("approver")),
) -> FolderView:
    """Change the assumptions, keep the thesis or end the watch. The decision stays in the folder."""
    return _view(folders.decide(folder_id, body.choice, body.reason, body.reports, user.user_id))


@router.get("/{folder_id}/check-brief")
def check_brief(folder_id: str, folders: rd_lab.ResearchFolderStore = Depends(store)) -> CheckBrief:
    return CheckBrief(**folders.check_brief(folder_id))


@router.get("/{folder_id}/export", response_class=Response)
def export_folder(folder_id: str, folders: rd_lab.ResearchFolderStore = Depends(store)) -> Response:
    folder = folders.get(folder_id)
    return Response(rd_lab.research_folder_zip(folder), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{folder.folder_id}.zip"'})
