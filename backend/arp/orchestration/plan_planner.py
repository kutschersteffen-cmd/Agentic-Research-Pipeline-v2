"""The planner: one LLM call turns a research brief into plan steps (JSON, see plan_spec); one retry with the
checker's errors."""
from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from arp.config import get_settings
from arp.core.errors import ClientInputError
from arp.db.fields import SchemaRegistry
from arp.orchestration import plan_spec
from arp.orchestration.plan_api import steps
from arp.orchestration.plan_spec import MAX_STEPS, StepCheck
from arp.orchestration.plan_store import PlanNotReplannable, PlanNotRevisable, PlanStore
from arp.platform.cost_tracker import estimate_cost_usd
from arp.platform.llm.base import LLMClient, LLMUsage


class PlanStepDraft(BaseModel):
    id: str
    kind: str
    args: dict[str, Any]


class PlanSteps(BaseModel):
    """No pattern or uniqueness rules here: plan_spec checks them, so its error lines reach the retry. Only an empty list
    is refused here: the client then asks again, and its cache does not keep the answer for the next try."""

    steps: list[PlanStepDraft] = Field(min_length=1)


class PlanRejected(ClientInputError):
    """Both attempts failed the checker; the message is the second attempt's errors."""


TASK_KINDS = ("read_reports", "list_gaps")  # offered only when the plan comes from a task file (spec task-files, decision 6)


def step_schemas(for_task: bool = False) -> str:
    """The steps and their args as JSON schemas, the way the planner sees them."""
    return "\n".join(f"- {kind}: {json.dumps(model.model_json_schema(), separators=(',', ':'))}"
                     for kind, model in steps().items() if for_task or kind not in TASK_KINDS)


_FORMAT = f"""You write plans for ARP, an investment research pipeline. A plan chains ARP's existing run types to
answer a research brief. It is JSON: {{"steps": [step, ...]}}, 1 to {MAX_STEPS} steps run in order. A step is
{{"id": "u", "kind": "universe_build", "args": {{...}}}}: id is a short name (lowercase letters, digits and
underscores, starting with a letter, unique), kind one of the step kinds below, args the kind's arguments.
An argument is a literal, or it reads an earlier step's result:
- {{"ref": "<id>.run_id"}} or {{"ref": "<id>.id"}}: that field of an earlier step's result; it may also stand as one
  element of a list argument;
- {{"companies_of": "<id>", "exposure": ["pure_play", "significant"], "included": true}}: the ids of that step's
  companies that match (exposure and included are optional); it must be the whole value of a list argument.
Never compute numbers: every number comes from a step.

Example, a universe, then discovery on it:
{{"steps": [{{"id": "u", "kind": "universe_build", "args": {{"taxonomy_id": "tax_x", "source": "eu.csv"}}}},
  {{"id": "d", "kind": "document_discovery", "args": {{"universe_run_id": {{"ref": "u.run_id"}}}}}}]}}

Step kinds, each with its args as a JSON schema:
{{schemas}}

"""
SYSTEM = _FORMAT + """Every step returns a result with: id (str), run_id (str or None), companies (a list; each company has id, name,
included (bool), exposure: one of "pure_play", "significant", "minor", "none").
universe_build starts every plan; pass its run_id on. Its source must be one of the saved universes' file names
listed below.
Return only the plan."""
TASK_SYSTEM = _FORMAT + """Every step returns a result with: id (str or None), run_id (str or None), companies (a list, empty for
read_reports and list_gaps; each company has id, name, included (bool), exposure: one of "pure_play", "significant",
"minor", "none").
read_reports reads the new reports of an Argus project and then waits until a person has decided the doubtful values.
list_gaps, after it, says for each company of the project what is missing and why. Both take a project_id listed below
and need no universe. Every other kind works on a universe: universe_build comes before it, pass its run_id on, and its
source must be one of the saved universes' file names listed below.
Return only the plan."""


def planner_context(taxonomies, universes=(), schemas=()) -> str:
    """What the planner may name: ratified taxonomies (universe_build), runnable extraction schemas
    (`runnable_schemas()` rows, extraction schema_id), saved universes (universe_build source, by file name)."""
    tax = [f"- {t.taxonomy_id}: {t.theme.name}" for t in taxonomies if t.status == "ratified"]
    sch = [f"- {s['schema_id']}: {s['name']}" for s in schemas]
    return ("Ratified taxonomies (universe_build taxonomy_id):\n" + ("\n".join(tax) or "- none") +
            "\n\nExtraction schemas (extraction schema_id):\n" + ("\n".join(sch) or "- none") +
            "\n\nSaved universes (universe_build source):\n" + ("\n".join(f"- {u}" for u in universes)
                                                              or "- none saved yet"))


def runnable_schemas() -> list[dict]:
    """Stored schemas an extraction step can run: the step takes the latest version, and a run needs it released."""
    return [row for row in SchemaRegistry(get_settings().postgres_dsn).overview()
            if row["latest_version"] == row["latest_released_version"]]


def current_planner_context() -> str:
    """The planner's context for the stored taxonomies, runnable extraction schemas and saved universes (API, CLI and the
    `agent_turn` job)."""
    from arp.storage.taxonomy_store import TaxonomyStore
    from arp.universe import saved_universes

    settings = get_settings()
    return planner_context(
        TaxonomyStore(settings.postgres_dsn).list_all(),
        saved_universes(settings.runs_dir),
        runnable_schemas(),
    )


def check_sources(steps: list[dict]) -> list[str]:
    """A plan may only name a saved universe and an Argus project that exists."""
    from arp.universe import universe_source_errors

    return [*universe_source_errors(get_settings().runs_dir, steps), *_unknown_projects(steps)]


def _unknown_projects(steps: list[dict]) -> list[str]:
    from arp.domains.argus.public import list_projects

    named = {s["params"]["project_id"] for s in steps if s["kind"] in TASK_KINDS}
    known = {p.project_id for p in list_projects()} if named else set()
    return [f'Unknown Argus project "{n}".' for n in sorted(named - known)]


def unknown_schemas(steps: list[dict]) -> list[str]:
    """One line per extraction schema_id that no runnable schema has (a planner's guess, which would fail only when the
    step runs)."""
    named = {s["params"].get("schema_id") for s in steps if s["kind"] == "extraction"}
    known = {row["schema_id"] for row in runnable_schemas()} if named else set()
    return [f'Unknown extraction schema "{n}". Use one of the listed extraction schemas.' for n in sorted(named - known)]


def _cost(usage: LLMUsage) -> float:
    return estimate_cost_usd(usage.model or get_settings().llm_model, usage)


def _text(out: PlanSteps) -> str:
    return plan_spec.dump([step.model_dump() for step in out.steps])


def _retry_prompt(base: str, previous: str, errors: list[str]) -> str:
    return f"{base}\n\nYour previous plan:\n{previous}\n\nIt was rejected:\n" + "\n".join(errors) + "\nFix every error."


async def _ask(llm: LLMClient, system: str, prompt: str) -> tuple[PlanSteps, LLMUsage]:
    """The planner's steps. Raises PlanRejected when the answer still has none after the client's own retries."""
    try:
        return await llm.complete_structured(system=system, prompt=prompt, output_model=PlanSteps)
    except ValidationError as exc:
        if any(e["type"] == "too_short" and e["loc"] == ("steps",) for e in exc.errors()):
            raise PlanRejected("plan has no steps") from exc
        raise


async def draft_plan(brief: str, llm: LLMClient, store: PlanStore, context: str = "",
                     check: StepCheck | None = None, source_ask_id: str | None = None,
                     source_exploration_id: str | None = None) -> str:
    """Store the planner's steps as a draft plan and return its id. Raises PlanRejected."""
    system = SYSTEM.replace("{schemas}", step_schemas())
    base = f"Research brief:\n{brief}" + (f"\n\n{context}" if context else "")
    prompt = base
    errors: list[str] = []
    cost = 0.0  # every attempt's model call, stored on the plan once one is accepted
    for _ in range(2):
        out, usage = await _ask(llm, system, prompt)
        cost += _cost(usage)
        try:  # checks the plan, then dry-runs it off the event loop
            return await asyncio.to_thread(store.create, brief, _text(out), check=check, planner_cost_usd=cost,
                                           source_ask_id=source_ask_id, source_exploration_id=source_exploration_id)
        except ValueError as exc:
            errors = str(exc).splitlines()
        prompt = _retry_prompt(base, _text(out), errors)
    raise PlanRejected("\n".join(errors))


def replan_prompt(plan: dict, calls: list[dict], context: str = "") -> str:
    """What the planner sees when it re-plans a failed plan: the brief, the failed plan and its error, and the
    finished steps (kept, their ids usable in refs)."""
    ids = {entry["seq"]: entry["id"] for entry in plan["dry_run"]}
    kept = "\n".join(
        f"- {ids[c['seq']]}: step {c['seq']} {c['kind']} {c['params']} run_id={c['run_id']} "
        f"companies={len((c['result'] or {}).get('companies') or [])}"
        for c in calls if c["status"] == "done") or "- none"
    return (f"Research brief:\n{plan['brief']}" + (f"\n\n{context}" if context else "") +
            f"\n\nThis plan failed:\n{plan['script']}\n\nError:\n{plan['error'] or ''}\n\n"
            "Finished steps (they are kept and never run again):\n" + kept +
            "\n\nWrite only the steps for the remaining work: do not repeat the finished steps, and do not reuse "
            "their ids. Read their results with refs to their ids (e.g. {\"ref\": \"<id>.run_id\"}).")


async def replan_plan(plan_id: str, llm: LLMClient, store: PlanStore, context: str = "",
                      user: str | None = None, check: StepCheck | None = None, system: str | None = None) -> None:
    """Have the planner write the remaining work of a failed plan; the plan becomes a draft at the next version.
    Raises RetiredPlanFormat for a plan from before declarative plans and PlanNotReplannable unless the plan is
    failed (both before any model call), PlanRejected after two rejected plans (the plan is left unchanged)."""
    plan = store.get(plan_id)
    plan_spec.require_plan(plan["script"])
    if plan["status"] != "failed":
        raise PlanNotReplannable("only a failed plan can be re-planned")
    base = replan_prompt(plan, store.calls(plan_id), context)
    await _plan_again(plan_id, llm, store, base, lambda script: store.replan(plan_id, script, user, check), system)


async def _plan_again(plan_id: str, llm: LLMClient, store: PlanStore, base: str, save: Callable[[str], None],
                      system: str | None) -> None:
    """The planner's new steps for a stored plan, saved with `save`, which raises ValueError for steps it rejects; one retry.
    `system`: the instructions for a plan from a task file; None for one from a question."""
    system = system or SYSTEM.replace("{schemas}", step_schemas())
    prompt = base
    errors: list[str] = []
    for _ in range(2):
        out, usage = await _ask(llm, system, prompt)
        await asyncio.to_thread(store.add_planner_cost, plan_id, _cost(usage))
        try:  # checks the whole plan, then dry-runs it, off the event loop
            return await asyncio.to_thread(save, _text(out))
        except ValueError as exc:
            errors = str(exc).splitlines()
        prompt = _retry_prompt(base, _text(out), errors)
    raise PlanRejected("\n".join(errors))


def revise_prompt(plan: dict, instruction: str, context: str = "") -> str:
    """What the planner sees when a person asks for a change to a draft in words."""
    return (f"Research brief:\n{plan['brief']}" + (f"\n\n{context}" if context else "") +
            f"\n\nThe current plan, not yet run:\n{plan['script']}\n\nThe person asks for this change:\n{instruction}\n\n"
            "Write the whole plan with this change. Copy every step and arg the change does not concern exactly, ids included.")


async def revise_plan(plan_id: str, instruction: str, llm: LLMClient, store: PlanStore, context: str = "",
                      user: str | None = None, check: StepCheck | None = None, system: str | None = None) -> None:
    """Have the planner change a draft as `instruction` says; the plan stays a draft, at the next version. Raises PlanNotRevisable
    unless the plan is a draft (before any model call) and PlanRejected after two rejected plans (the plan is left unchanged)."""
    plan = store.get(plan_id)
    plan_spec.require_plan(plan["script"])
    if plan["status"] != "draft":
        raise PlanNotRevisable("only a plan that waits for approval can be changed")
    before = plan_spec.steps_of(plan["script"])

    def save(script: str) -> None:
        if plan_spec.steps_of(script) == before:
            raise ValueError("The steps stayed the same. Describe the change in other words.")
        store.revise(plan_id, plan["version"], script, instruction, user, check)

    await _plan_again(plan_id, llm, store, revise_prompt(plan, instruction, context), save, system)
