"""A plan is JSON steps (spec declarative-plans, D1, D2): this module owns parsing, checking, the dry run and ref
resolution. The store, the planner, the executor and the CLI call it and know nothing about the format.

    {"steps": [{"id": "u", "kind": "universe_build", "args": {"taxonomy_id": "t", "source": "s"}},
               {"id": "d", "kind": "document_discovery", "args": {"universe_run_id": {"ref": "u.run_id"}}}]}
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from arp.core.errors import NotConfigured
from arp.orchestration.plan_api import steps as plan_step_models

MAX_STEPS = 20
RETIRED = "plan uses the retired script format; draft it again"
_ID = re.compile(r"^[a-z][a-z0-9_]{0,19}$")
_EXPOSURE = {"pure_play", "significant", "minor", "none"}
_REF_FIELDS = {"run_id", "id"}

StepCheck = Callable[[list[dict]], list[str]]  # extra errors on a dry run, e.g. the saved-universe check


class RetiredPlanFormat(NotConfigured):
    """A stored plan or template is a Python script from before declarative plans (D8); the API answers 409."""


class PlanStep(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    kind: str
    args: dict[str, Any]


def is_plan(text: str) -> bool:
    try:
        plan = json.loads(text)
    except ValueError:
        return False
    return isinstance(plan, dict) and isinstance(plan.get("steps"), list)


def require_plan(text: str) -> None:
    """Raises RetiredPlanFormat unless `text` is a D1 plan."""
    if not is_plan(text):
        raise RetiredPlanFormat(RETIRED)


def steps_of(text: str) -> list[dict]:
    """The step objects of a stored plan, unchecked. Raises RetiredPlanFormat."""
    require_plan(text)
    return json.loads(text)["steps"]


def dump(steps: list[dict]) -> str:
    return json.dumps({"steps": steps}, indent=2)


def dry_run(text: str, check: StepCheck | None = None, kept: int = 0) -> list[dict]:
    """What the plan will do, without starting anything: one entry per step. Raises ValueError, one line per error.
    `check` sees every entry after the first `kept`, the done steps of a re-planned plan."""
    steps, errors = _parse(text)
    if not errors:
        errors = _check_steps(steps)
    seqs = {s.id: seq for seq, s in enumerate(steps, 1)}
    entries = [] if errors else [_entry(seq, s, seqs) for seq, s in enumerate(steps, 1)]
    errors = errors or (check(entries[kept:]) if check else [])
    if errors:
        raise ValueError("\n".join(errors))
    return entries


def _parse(text: str) -> tuple[list[PlanStep], list[str]]:
    try:
        plan = json.loads(text)
    except ValueError:
        return [], ["plan is not valid JSON"]
    if not isinstance(plan, dict) or not isinstance(plan.get("steps"), list):
        return [], ['plan is not {"steps": [...]}']
    if not plan["steps"]:
        return [], ["plan has no steps"]
    steps: list[PlanStep] = []
    errors: list[str] = []
    for i, item in enumerate(plan["steps"], 1):
        try:
            steps.append(PlanStep.model_validate(item))
        except ValidationError as exc:
            errors += [f"step {i}: {_where(e)}{e['msg']}" for e in exc.errors()]
    return steps, errors


def _where(error: dict) -> str:
    return ".".join(str(p) for p in error["loc"]) + ": " if error["loc"] else ""


def _check_steps(steps: list[PlanStep]) -> list[str]:
    models = plan_step_models()
    errors = [f"plan has {len(steps)} steps, max {MAX_STEPS}"] if len(steps) > MAX_STEPS else []
    seen: set[str] = set()
    for i, step in enumerate(steps, 1):
        if not _ID.match(step.id):
            errors.append(f"step {i}: bad id {step.id}")
        if step.id in seen:
            errors.append(f"duplicate step id {step.id}")
        if step.kind not in models:
            errors.append(f"step {step.id}: unknown kind {step.kind}")
        else:
            errors += _check_args(step, models[step.kind], seen)
        seen.add(step.id)
    return errors


def _check_args(step: PlanStep, model: type[BaseModel], earlier: set[str]) -> list[str]:
    errors: list[str] = []
    for field, value in step.args.items():
        found: list[tuple[str, Any]] = []
        _walk(value, True, found)
        for kind, obj in found:
            errors += _check_special(step.id, field, kind, obj, earlier)
    if errors:
        return errors
    try:
        model.model_validate({k: _stand_in(v, True) for k, v in step.args.items()})
    except ValidationError as exc:
        return [f"step {step.id}: {_where(e)}{e['msg']}" for e in exc.errors()]
    return []


def _special(value: Any) -> str | None:
    """"ref" or "companies_of" when `value` is one of the two special objects, else None."""
    if not isinstance(value, dict):
        return None
    if value.keys() == {"ref"}:
        return "ref"
    if "companies_of" in value and value.keys() <= {"companies_of", "exposure", "included"}:
        return "companies_of"
    return None


def _walk(value: Any, whole: bool, found: list[tuple[str, Any]]) -> None:
    """Collects (kind, object) for every special object in `value`, depth-first in argument order; a `companies_of`
    that is not the whole argument value is reported with kind "nested"."""
    kind = _special(value)
    if kind:
        found.append(("nested" if kind == "companies_of" and not whole else kind, value))
    elif isinstance(value, list):
        for item in value:
            _walk(item, False, found)
    elif isinstance(value, dict):
        for item in value.values():
            _walk(item, False, found)


def _stand_in(value: Any, whole: bool) -> Any:
    """`value` with each special object replaced by a value of the type it resolves to, as the dry run checks it."""
    kind = _special(value)
    if kind == "ref":
        return "x"
    if kind == "companies_of":
        return ["x"] if whole else "x"
    if isinstance(value, list):
        return [_stand_in(v, False) for v in value]
    if isinstance(value, dict):
        return {k: _stand_in(v, False) for k, v in value.items()}
    return value


def _check_special(step_id: str, field: str, kind: str, obj: dict, earlier: set[str]) -> list[str]:
    if kind == "nested":
        return [f"step {step_id}: {field}: companies_of must be the whole value"]
    if kind == "ref":
        ref = obj["ref"]
        name, _, attr = ref.partition(".") if isinstance(ref, str) else ("", "", "")
        if name not in earlier:
            return [f"step {step_id}: unknown ref {ref}"]
        return [] if attr in _REF_FIELDS else [f"step {step_id}: bad ref {ref}"]
    errors = [] if obj["companies_of"] in earlier else [f"step {step_id}: unknown ref {obj['companies_of']}"]
    exposure = obj.get("exposure", [])
    bad = [exposure] if not isinstance(exposure, list) else [e for e in exposure if e not in _EXPOSURE]
    errors += [f"step {step_id}: bad exposure {e}" for e in bad]
    if not isinstance(obj.get("included", True), bool):
        errors.append(f"step {step_id}: bad included {obj['included']}")
    return errors


def _entry(seq: int, step: PlanStep, seqs: dict[str, int]) -> dict:
    depends: list[int] = []

    def shown(value: Any, whole: bool) -> Any:
        kind = _special(value)
        if kind:
            source = seqs[value["ref"].partition(".")[0] if kind == "ref" else value["companies_of"]]
            depends.append(source)
            label = f"<from step {source}>"
            return [label] if kind == "companies_of" else label
        if isinstance(value, list):
            return [shown(v, False) for v in value]
        if isinstance(value, dict):
            return {k: shown(v, False) for k, v in value.items()}
        return value

    params = {k: shown(v, True) for k, v in step.args.items()}
    return {"seq": seq, "id": step.id, "kind": step.kind, "params": params, "depends_on": depends[0] if depends else None}


def resolve(args: dict[str, Any], results: dict[str, dict]) -> dict[str, Any]:
    """The step's real params: each ref replaced by that field of the earlier step's result, each `companies_of` by
    the matching company ids in result order."""
    def value(v: Any) -> Any:
        kind = _special(v)
        if kind == "ref":
            name, _, attr = v["ref"].partition(".")
            return results[name][attr]
        if kind == "companies_of":
            return _companies_of(v, results[v["companies_of"]])
        if isinstance(v, list):
            return [value(x) for x in v]
        if isinstance(v, dict):
            return {k: value(x) for k, x in v.items()}
        return v

    return {k: value(v) for k, v in args.items()}


def _companies_of(spec: dict, result: dict) -> list[str]:
    exposure, included = spec.get("exposure"), spec.get("included")
    return [c["id"] for c in result.get("companies") or []
            if (exposure is None or c["exposure"] in exposure) and (included is None or c["included"] == included)]


def with_source(text: str, source: str) -> str:
    """The plan with `args.source` of every `universe_build` step replaced by `source`. Raises RetiredPlanFormat, and
    ValueError when there is no such step."""
    steps = steps_of(text)
    builds = [s for s in steps if isinstance(s, dict) and s.get("kind") == "universe_build"]
    if not builds:
        raise ValueError("template has no universe_build source to replace")
    for s in builds:
        s.setdefault("args", {})["source"] = source
    return dump(steps)


def with_kept(kept: list[dict], text: str) -> str:
    """The plan `kept` (done steps of a failed plan, unchanged) followed by the steps of `text`, the new work
    (D4). Raises ValueError when `text` is not a plan with steps."""
    _, errors = _parse(text)
    if errors:
        raise ValueError("\n".join(errors))
    return dump([*kept, *json.loads(text)["steps"]])
