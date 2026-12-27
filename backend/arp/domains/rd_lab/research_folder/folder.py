"""The order of a research folder: which step may be written, what makes it outdated, and which steps a person approves.

A step is written on top of the versions of all steps before it. When one of those changes, the step is outdated and has to be
written again; nothing is deleted. An approval covers one version, so a change takes it away."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, get_args

from pydantic import BaseModel, Field

from arp.core.errors import ClientInputError

Step = Literal["question", "sources", "findings", "assumptions", "calculation", "check", "report"]
STEPS: tuple[Step, ...] = get_args(Step)
APPROVED_BY_A_PERSON: tuple[Step, ...] = ("sources", "assumptions", "report")
RunState = Literal["running", "stopped", "failed"]
StepState = Literal["empty", "outdated", "problem", "to_approve", "done"]


class NotNow(ClientInputError):
    """The folder is not in a state that allows this."""

    status_code = 409


class Approval(BaseModel):
    by: str
    at: datetime


class StepRecord(BaseModel):
    version: int
    content: dict[str, Any]
    saved_by: str
    saved_at: datetime
    based_on: dict[Step, int]
    problems: list[str] = Field(default_factory=list)
    approval: Approval | None = None


class Run(BaseModel):
    """The agent's last run. It stops at an approval, at a problem or at the end; `message` says why."""

    state: RunState
    started_by: str
    started_at: datetime
    step: Step | None = None
    message: str = ""


class ResearchFolder(BaseModel):
    folder_id: str
    title: str
    created_by: str
    created_at: datetime
    steps: dict[Step, StepRecord] = Field(default_factory=dict)
    run: Run | None = None


def steps_before(step: Step) -> tuple[Step, ...]:
    return STEPS[: STEPS.index(step)]


def _versions_before(folder: ResearchFolder, step: Step) -> dict[Step, int]:
    return {s: folder.steps[s].version for s in steps_before(step) if s in folder.steps}


def state_of(folder: ResearchFolder, step: Step) -> StepState:
    record = folder.steps.get(step)
    if record is None:
        return "empty"
    if record.based_on != _versions_before(folder, step):
        return "outdated"
    if record.problems:
        return "problem"
    return "to_approve" if step in APPROVED_BY_A_PERSON and record.approval is None else "done"


def next_step(folder: ResearchFolder) -> Step | None:
    return next((s for s in STEPS if state_of(folder, s) != "done"), None)


def step_to_run(folder: ResearchFolder) -> Step | None:
    """What the agent does next; None when a person has to approve or everything is done."""
    if state_of(folder, "question") == "done" and not folder.steps["question"].content.get("plan"):
        return "question"
    step = next_step(folder)
    return None if step is None or state_of(folder, step) == "to_approve" else step


def begin_run(folder: ResearchFolder, by: str, at: datetime) -> None:
    if folder.run and folder.run.state == "running":
        raise NotNow("the agent is already working on this folder")
    if "question" not in folder.steps:
        raise NotNow("write the question and the companies first")
    if (step := step_to_run(folder)) is None:
        waiting = next_step(folder)
        raise NotNow(f"{waiting} waits for a person's approval" if waiting else "the folder is complete")
    folder.run = Run(state="running", started_by=by, started_at=at, step=step)


def refuse_unless_open(folder: ResearchFolder, step: Step) -> None:
    blocking = next((s for s in steps_before(step) if state_of(folder, s) != "done"), None)
    if blocking is not None:
        raise NotNow(f"{step} cannot start: {blocking} is {state_of(folder, blocking).replace('_', ' ')}")


def refuse_unless_current(folder: ResearchFolder, step: Step, expected_version: int) -> None:
    refuse_unless_open(folder, step)
    current = folder.steps[step].version if step in folder.steps else 0
    if expected_version != current:
        raise NotNow(f"{step} is at version {current}, not {expected_version}; load it again")


def check_brief(folder: ResearchFolder) -> dict[Step, dict[str, Any]]:
    """What the check may see: the steps before the calculation."""
    refuse_unless_open(folder, "check")
    return {step: folder.steps[step].content for step in steps_before("calculation")}


def write(folder: ResearchFolder, step: Step, content: BaseModel, problems: list[str], by: str, at: datetime) -> None:
    current = folder.steps[step].version if step in folder.steps else 0
    folder.steps[step] = StepRecord(version=current + 1, content=content.model_dump(mode="json"), saved_by=by, saved_at=at,
                                    based_on=_versions_before(folder, step), problems=problems)


def give_figures(folder: ResearchFolder, question: BaseModel, by: str, at: datetime) -> None:
    """Saves a question in which only company figures changed. Sources and findings do not rest on figures, so they and their
    approval stay; the assumptions and all that follows are written again."""
    if folder.run and folder.run.state == "running":
        raise NotNow("the agent is working on this folder; wait until it stops")
    before = folder.steps["question"].version
    write(folder, "question", question, [], by, at)
    for step in ("sources", "findings"):
        record = folder.steps.get(step)
        if record and record.based_on["question"] == before:
            record.based_on["question"] = folder.steps["question"].version


def approve(folder: ResearchFolder, step: Step, version: int, by: str, at: datetime) -> None:
    if step not in APPROVED_BY_A_PERSON:
        raise NotNow(f"{step} needs no approval")
    refuse_unless_current(folder, step, version)
    if (state := state_of(folder, step)) != "to_approve":
        raise NotNow(f"{step} cannot be approved: it is {state}")
    folder.steps[step].approval = Approval(by=by, at=at)
