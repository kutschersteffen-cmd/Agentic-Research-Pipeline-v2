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


class ResearchFolder(BaseModel):
    folder_id: str
    title: str
    created_by: str
    created_at: datetime
    steps: dict[Step, StepRecord] = Field(default_factory=dict)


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


def refuse_unless_open(folder: ResearchFolder, step: Step) -> None:
    blocking = next((s for s in steps_before(step) if state_of(folder, s) != "done"), None)
    if blocking is not None:
        raise NotNow(f"{step} cannot start: {blocking} is {state_of(folder, blocking).replace('_', ' ')}")


def refuse_unless_current(folder: ResearchFolder, step: Step, expected_version: int) -> None:
    refuse_unless_open(folder, step)
    current = folder.steps[step].version if step in folder.steps else 0
    if expected_version != current:
        raise NotNow(f"{step} is at version {current}, not {expected_version}; load it again")


def write(folder: ResearchFolder, step: Step, content: BaseModel, problems: list[str], by: str, at: datetime) -> None:
    current = folder.steps[step].version if step in folder.steps else 0
    folder.steps[step] = StepRecord(version=current + 1, content=content.model_dump(mode="json"), saved_by=by, saved_at=at,
                                    based_on=_versions_before(folder, step), problems=problems)


def approve(folder: ResearchFolder, step: Step, version: int, by: str, at: datetime) -> None:
    if step not in APPROVED_BY_A_PERSON:
        raise NotNow(f"{step} needs no approval")
    refuse_unless_current(folder, step, version)
    if (state := state_of(folder, step)) != "to_approve":
        raise NotNow(f"{step} cannot be approved: it is {state}")
    folder.steps[step].approval = Approval(by=by, at=at)
