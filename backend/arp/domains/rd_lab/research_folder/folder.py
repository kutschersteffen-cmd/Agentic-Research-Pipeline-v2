"""The order of a research folder: which step may be written, what makes it outdated, and which steps a person approves.

A step is written on top of the versions of all steps before it. When one of those changes, the step is outdated and has to be
written again; nothing is deleted. An approval covers one version, so a change takes it away."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, get_args

from pydantic import BaseModel, Field

from arp.core.errors import ClientInputError
from arp.domains.rd_lab.research_folder.watch import (
    Choice,
    Decision,
    Limits,
    ReadReport,
    Watch,
    WatchItem,
    WatchReport,
    WatchRun,
    due,
    newest_reports,
)

Step = Literal["question", "sources", "findings", "assumptions", "calculation", "check", "report"]
STEPS: tuple[Step, ...] = get_args(Step)
APPROVED_BY_A_PERSON: tuple[Step, ...] = ("sources", "assumptions", "report")
RunState = Literal["running", "stopped", "failed"]
OBJECTION = "Objection: "  # how a problem of the check starts that a person may overrule; a differing value is none
StepState = Literal["empty", "outdated", "problem", "to_approve", "done"]


class NotNow(ClientInputError):
    """The folder is not in a state that allows this."""

    status_code = 409


class Approval(BaseModel):
    by: str
    at: datetime


class Overruled(BaseModel):
    """An objection of the check that a person found wrong or unimportant."""

    objection: str
    reason: str
    by: str
    at: datetime


class StepRecord(BaseModel):
    version: int
    content: dict[str, Any]
    saved_by: str
    saved_at: datetime
    based_on: dict[Step, int]
    problems: list[str] = Field(default_factory=list)
    overruled: list[Overruled] = Field(default_factory=list, description="Only on the check; a later check keeps them.")
    approval: Approval | None = None


class Run(BaseModel):
    """The agent's last run. It stops at an approval, at a problem or at the end; `message` says why."""

    state: RunState
    started_by: str
    started_at: datetime
    step: Step | None = None
    message: str = ""


class About(BaseModel):
    """The company risk a folder was opened from."""

    risk: str = Field(description="Key of the category.")
    thesis_id: str | None = None
    company_id: str | None = None


class ResearchFolder(BaseModel):
    folder_id: str
    title: str
    created_by: str
    created_at: datetime
    steps: dict[Step, StepRecord] = Field(default_factory=dict)
    run: Run | None = None
    watch: Watch | None = None
    about: About | None = None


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
    before = folder.steps.get(step)
    folder.steps[step] = StepRecord(version=before.version + 1 if before else 1, overruled=before.overruled if before else [], content=content.model_dump(mode="json"), saved_by=by, saved_at=at,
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


def overrule(folder: ResearchFolder, version: int, problem: str, reason: str, by: str, at: datetime) -> None:
    """Takes one objection off the check. When it was the last problem, the folder goes on to the report."""
    if folder.run and folder.run.state == "running":
        raise NotNow("the agent is working on this folder; wait until it stops")
    refuse_unless_current(folder, "check", version)
    check = folder.steps.get("check")
    if check is None or problem not in check.problems:
        raise NotNow("the check does not say this any more; load it again")
    if not problem.startswith(OBJECTION):
        raise NotNow("two results that differ cannot be overruled; correct the assumptions or run the check again")
    check.problems.remove(problem)
    check.overruled.append(Overruled(objection=problem.removeprefix(OBJECTION), reason=reason, by=by, at=at))


def approve(folder: ResearchFolder, step: Step, version: int, by: str, at: datetime) -> None:
    if step not in APPROVED_BY_A_PERSON:
        raise NotNow(f"{step} needs no approval")
    refuse_unless_current(folder, step, version)
    if (state := state_of(folder, step)) != "to_approve":
        raise NotNow(f"{step} cannot be approved: it is {state}")
    folder.steps[step].approval = Approval(by=by, at=at)


WatchPhase = Literal["running", "outdated", "ended", "failed", "unread", "decide", "holds"]


def watch_phase(folder: ResearchFolder) -> WatchPhase | None:
    """Where the watch stands; None while there is none."""
    watch = folder.watch
    if watch is None:
        return None
    if watch.run and watch.run.state == "running":
        return "running"
    if _watch_is_outdated(folder, watch):
        return "outdated"
    if watch.ended:
        return "ended"
    if due(watch):
        return "decide"
    if watch.run and watch.run.state == "failed":
        return "failed"
    return "unread" if watch.unread else "holds"


def _watch_is_outdated(folder: ResearchFolder, watch: Watch) -> bool:
    return next_step(folder) is not None or folder.steps["assumptions"].version != watch.assumptions_version


def start_watch(folder: ResearchFolder, items: list[WatchItem], by: str, at: datetime) -> None:
    """Begins the watch, takes an ended one up again, or reads on. New assumptions begin a new one; earlier decisions stay."""
    if (step := next_step(folder)) is not None:
        raise NotNow(f"the watch starts when the report is approved; {step} is {state_of(folder, step).replace('_', ' ')}")
    if folder.watch and folder.watch.run and folder.watch.run.state == "running":
        raise NotNow("the reports are being read; wait until it stops")
    if folder.watch is None or _watch_is_outdated(folder, folder.watch):
        assumptions = folder.steps["assumptions"]
        folder.watch = Watch(assumptions_version=assumptions.version, since=assumptions.saved_at, items=items,
                             decisions=folder.watch.decisions if folder.watch else [])
    folder.watch.ended = False
    folder.watch.run = WatchRun(state="running", started_by=by, started_at=at)


def note_filings(watch: Watch, found: list[WatchReport], not_watched: list[str]) -> None:
    read = {r.accession for r in watch.reports}
    watch.unread = [f for f in found if f.accession not in read]
    watch.not_watched = not_watched


def add_reading(watch: Watch, report: ReadReport) -> None:
    watch.unread = [f for f in watch.unread if f.accession != report.accession]
    watch.reports = sorted([*(r for r in watch.reports if r.accession != report.accession), report], key=lambda r: (r.filed_at, r.accession))


def open_watch(folder: ResearchFolder) -> Watch:
    """The watch, when a person may act on it now."""
    if folder.watch is None:
        raise NotNow("this folder is not watched")
    if (phase := watch_phase(folder)) in ("running", "outdated", "ended"):
        raise NotNow({"running": "the reports are being read; wait until it stops", "ended": "the watch has ended",
                      "outdated": "the assumptions changed; the watch starts again when the new report is approved"}[phase])
    return folder.watch


def set_limits(folder: ResearchFolder, limits: Limits) -> None:
    watch = open_watch(folder)
    for item in watch.items:
        if item.kind != "judged" and item.id in limits:
            item.low, item.high = limits[item.id]


def decide(folder: ResearchFolder, choice: Choice, reason: str, reports: list[str], by: str, at: datetime) -> None:
    """What happens with the thesis after the newest reports. A change opens the assumptions as a new version to approve."""
    watch = open_watch(folder)
    if not reports or sorted(reports) != sorted(r.accession for r in newest_reports(watch)):
        raise NotNow("there is a newer report; load the page again")
    watch.decisions.insert(0, Decision(choice=choice, reason=reason, by=by, at=at, reports=reports))
    if choice == "end":
        watch.ended = True
    if choice == "change":
        record = folder.steps["assumptions"]
        folder.steps["assumptions"] = record.model_copy(update={"version": record.version + 1, "approval": None})
