"""From a task file to a plan (spec task-files, decisions 4 to 8): one model call drafts the steps and says for each step of the file
who does it; code checks that the answer is complete. Also what a stored plan knows about its file."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel

from arp.config import get_settings
from arp.db.fields import SchemaRegistry
from arp.db.json_document_repo import JsonDocumentRepo
from arp.orchestration import plan_spec
from arp.orchestration.plan_planner import (
    TASK_SYSTEM,
    PlanRejected,
    PlanStepDraft,
    _cost,
    _retry_prompt,
    check_sources,
    current_planner_context,
    step_schemas,
    unknown_schemas,
)
from arp.orchestration.plan_store import PlanStore
from arp.orchestration.task_files import TaskFile, TaskFiles
from arp.platform.llm.base import LLMClient

NAMESPACE = "task_plans"
MAX_NOTE = 200
NOTHING_POSSIBLE = "ARP cannot do any step of this task yet."
REMOVED = "Removed from the plan."


class FileStep(BaseModel):
    number: int
    who: Literal["arp", "person", "missing"]
    plan_steps: list[str]
    note: str


class TaskPlan(BaseModel):
    """The checks are in code, so that their lines reach the retry."""

    steps: list[PlanStepDraft]
    file_steps: list[FileStep]


_SYSTEM = TASK_SYSTEM.removesuffix("Return only the plan.") + f"""
The brief is a task a person wrote down for a colleague, as a file with numbered steps. Write the plan for the steps ARP can
do, as "steps", and say for every numbered step of the file who does it, as "file_steps": one entry per step with
- number: its number in the file;
- who: "arp" when steps of the plan do it, "person" when a person decides or does it (the review of values is a person's),
  "missing" when nobody in ARP can do it yet, because no step kind does it;
- plan_steps: for "arp" the ids of the plan steps that do it, else an empty list;
- note: why, in one short sentence of at most {MAX_NOTE} characters, in the language of the file.
Every plan step is named by at least one entry. Never claim a step that no step kind does: when ARP can do none, "steps" is empty."""


def _project_lines() -> str:
    from arp.domains.argus.public import list_projects

    registry = SchemaRegistry(get_settings().postgres_dsn)

    def schema_name(ref) -> str:
        schema = registry.get(ref.schema_id, ref.version) if ref else None
        return f"schema {schema.name}" if schema else "no schema"

    return "Argus projects (read_reports and list_gaps project_id):\n" + "\n".join(
        f"- {p.project_id}: {p.name}, {len(p.universe)} companies, {schema_name(p.schema_ref)}" for p in list_projects())


def _context(task: TaskFile, planner_context: str) -> str:
    return f"{planner_context}\n\n{_project_lines()}\n\nThe task file:\n{task.text}"


def _check_file_steps(answer: TaskPlan, count: int) -> list[str]:
    ids = {s.id for s in answer.steps}
    numbers = [f.number for f in answer.file_steps]
    errors = [f"file step {n} is missing" for n in range(1, count + 1) if n not in numbers]
    errors += [f"file step {n} is named {numbers.count(n)} times" for n in sorted(set(numbers)) if numbers.count(n) > 1]
    errors += [f"the file has no step {n}" for n in sorted(set(numbers)) if not 1 <= n <= count]
    for f in answer.file_steps:
        errors += [f"file step {f.number}: the plan has no step {i}" for i in f.plan_steps if i not in ids]
        if f.who == "arp" and not f.plan_steps:
            errors.append(f'file step {f.number}: "arp" names at least one step of the plan')
        if f.who != "arp" and f.plan_steps:
            errors.append(f'file step {f.number}: "{f.who}" names no step of the plan')
        if len(f.note) > MAX_NOTE:
            errors.append(f"file step {f.number}: the note is longer than {MAX_NOTE} characters")
    named = {i for f in answer.file_steps for i in f.plan_steps}
    return errors + [f"no file step names the plan step {s.id}" for s in answer.steps if s.id not in named]


def _check_plan(steps: list[dict]) -> list[str]:
    return [*check_sources(steps), *unknown_schemas(steps)]


def _errors(answer: TaskPlan, script: str, count: int) -> list[str]:
    errors = _check_file_steps(answer, count)
    try:
        plan_spec.dry_run(script, _check_plan)
    except ValueError as exc:
        errors += str(exc).splitlines()
    return errors


async def draft_from_task(task: TaskFile, llm: LLMClient, store: PlanStore) -> str:
    """Stores the plan for one version of a task as a draft and returns its id. Raises PlanRejected."""
    system = _SYSTEM.replace("{schemas}", step_schemas(for_task=True))
    numbered = "\n".join(f"{n}. {text}" for n, text in enumerate(task.steps, 1))
    context = _context(task, await asyncio.to_thread(current_planner_context))
    base = f"Research brief:\n{task.name}\n\n{context}\n\nIts numbered steps:\n{numbered}"
    prompt, cost, errors = base, 0.0, []
    for _ in range(2):
        answer, usage = await llm.complete_structured(system=system, prompt=prompt, output_model=TaskPlan)
        cost += _cost(usage)
        script = plan_spec.dump([s.model_dump() for s in answer.steps])
        if not answer.steps and not any(f.who == "arp" for f in answer.file_steps) and not _check_file_steps(answer, len(task.steps)):
            raise PlanRejected(NOTHING_POSSIBLE)
        errors = await asyncio.to_thread(_errors, answer, script, len(task.steps))
        if not errors:
            return await asyncio.to_thread(_store, task, answer, script, cost, store)
        prompt = _retry_prompt(base, answer.model_dump_json(indent=2), errors)
    raise PlanRejected("\n".join(errors))


def _plans(dsn: str) -> JsonDocumentRepo:
    return JsonDocumentRepo(dsn, NAMESPACE)


def _store(task: TaskFile, answer: TaskPlan, script: str, cost: float, store: PlanStore) -> str:
    # shortcut: two writes; a crash between them leaves a draft that does not name its file, and the person drafts again
    plan_id = store.create(task.name, script, check=_check_plan, planner_cost_usd=cost)
    file_steps = sorted((f.model_dump() for f in answer.file_steps), key=lambda f: f["number"])
    _plans(store.dsn).put(plan_id, {"task_id": task.task_id, "version": task.version, "file_steps": file_steps})
    return plan_id


def _file_step(stored: dict[str, Any], text: str, left: set[str]) -> dict[str, Any]:
    out = {**stored, "text": text, "plan_steps": [i for i in stored["plan_steps"] if i in left]}
    return out if out["plan_steps"] or stored["who"] != "arp" else {**out, "who": "missing", "note": REMOVED}


def task_of_plan(dsn: str, plan: dict[str, Any]) -> dict[str, Any] | None:
    """The task a plan was drafted from, at the version it came from, with who does each step; None for a plan from a question."""
    link = _plans(dsn).get(plan["id"])
    if link is None:
        return None
    task = TaskFiles(dsn).get(link["task_id"], link["version"])
    left = {s["id"] for s in plan["dry_run"]}
    return {"task_id": task.task_id, "name": task.name, "version": task.version,
            "file_steps": [_file_step(f, task.steps[f["number"] - 1], left) for f in link["file_steps"]]}


def newest_plans(store: PlanStore) -> dict[str, dict[str, Any]]:
    """Task id -> the newest plan drafted from any version of it."""
    task_ids = {plan_id: link["task_id"] for plan_id, link in _plans(store.dsn).list_items("file_steps")}
    newest: dict[str, dict[str, Any]] = {}
    for plan in store.list() if task_ids else []:  # newest first
        if plan["id"] in task_ids:
            newest.setdefault(task_ids[plan["id"]], plan)
    return newest


def planner_frame(dsn: str, plan_id: str, planner_context: Callable[[], str]) -> tuple[str | None, str]:
    """The planner's instructions and context to change a stored plan: for a plan from a task its step kinds, the Argus projects
    and the file, else today's (None: the planner's own instructions)."""
    link = _plans(dsn).get(plan_id)
    if link is None:
        return None, planner_context()
    task = TaskFiles(dsn).get(link["task_id"], link["version"])
    return TASK_SYSTEM.replace("{schemas}", step_schemas(for_task=True)), _context(task, planner_context())
