"""File F and answer T of the spec task-files."""
from __future__ import annotations

from tests.plan_fixtures import step

FILE_STEPS = ["Read the new reports of the project.", "Decide the doubtful values.", "List what is missing, with the reason.",
              "Ask colleagues for what is missing."]
FILE = "# Collect climate data\n\nGoal: checked values with their source.\n\n## Steps\n\n" + "\n".join(
    f"{n}. {s}" for n, s in enumerate(FILE_STEPS, 1)) + "\n"


def file_step(number: int, who: str, *plan_steps: str, note: str = "why") -> dict:
    return {"number": number, "who": who, "plan_steps": list(plan_steps), "note": note}


STEPS = [step("r", "read_reports", project_id="esg"), step("g", "list_gaps", project_id="esg")]
WHO = [file_step(1, "arp", "r"), file_step(2, "person"), file_step(3, "arp", "g"), file_step(4, "missing")]


def task_plan(steps: list[dict] | None = None, file_steps: list[dict] | None = None):
    """What the model answers when it drafts from a task file."""
    from arp.orchestration.task_plan import TaskPlan

    return TaskPlan(steps=STEPS if steps is None else steps, file_steps=WHO if file_steps is None else file_steps)
