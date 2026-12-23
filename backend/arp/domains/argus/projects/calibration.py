"""The calibration agent of a project: rule based, propose only (spec argus-projects-extras, slice 9).

It reads the decisions of a project's reviewed runs, groups them by field and check, and proposes rule changes with their
evidence. It uses no model call and changes nothing: a proposal is a workbench `variant`, tried in the workbench and
adopted by a person. The analysis runs as the job `project_calibration`; its result is a document in `app_documents`."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from typing import Any, Literal

from pydantic import BaseModel

from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.runs import RunStore
from arp.db.session import require_dsn
from arp.domains.argus.projects import store
from arp.domains.argus.projects.model import Project
from arp.domains.argus.projects.store import Conflict, NotFound
from arp.job_runtime.jobs import ORPHAN_AFTER_MINUTES, enqueue, has_active_job, settings_patch
from arp.job_runtime.review_queue import effective_decisions
from arp.schemas.common import new_id
from arp.schemas.datapoints import DataPointSchema
from arp.schemas.review import ReasonCode, results_field_key

NAMESPACE = "argus_calibration"
KIND = "project_calibration"
INTERRUPTED = "The analysis was interrupted."
MIN_VALUES = 5  # decided values a proposal needs
APPROVED_SHARE = 0.8  # widen_check: share of the failed values that people approved
CORRECTED_SHARE = 0.3  # always_review, verifier_disagrees
RANGE_CHECK = "plausibility.range"
BOUNDS = ("min_value", "max_value")


class Proposal(BaseModel):
    proposal_id: str
    kind: Literal["widen_check", "always_review", "verifier_disagrees"]
    field_id: str
    sentence: str
    evidence: list[str]
    change: dict


class CalibrationStarted(BaseModel):
    calibration_id: str
    status: Literal["running"] = "running"


class Calibration(BaseModel):
    calibration_id: str
    status: Literal["running", "done", "failed"]
    proposals: list[Proposal] = []
    runs_read: int = 0
    started_at: str
    finished_at: str | None = None
    error: str | None = None


@dataclass
class Value:
    """One decided value: the field, how it was decided, the range bound it failed (if any) and what it was."""

    field_id: str
    decision: str
    failed_bound: str | None
    number: float | None
    verifier_disagreed: bool
    found: bool = True  # the row holds a value (`found` or `zero`), not a miss


# --- reading the runs ------------------------------------------------------------------------------------------------


def _number(f: dict) -> float | None:
    """The number the range check saw (`arp.checks.plausibility.numeric_of`, for a stored row): keep the two in step."""
    if f.get("canonical_value") is not None:
        return float(f["canonical_value"])
    value = f.get("value")
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _failed_bound(f: dict) -> str | None:
    for c in f.get("checks") or []:
        if c.get("check_id") == RANGE_CHECK and c.get("outcome") == "fail":
            bound = (c.get("threshold_ref") or "").rsplit(".", 1)[-1]
            return bound if bound in BOUNDS else None
    return None


def project_runs(project_id: str, run_store: RunStore, addon_id: str | None = None) -> list[str]:
    """Run ids that count: not trials, not dry runs, and only those of the main schema or of add-on `addon_id`."""
    return [m.run_id for m in run_store.extraction_runs()
            if m.params.get("project_id") == project_id and not m.params.get("workbench_id") and (m.params.get("project_addon") or None) == addon_id]


def read_values(run_ids: list[str], field_ids: set[str], run_store: RunStore) -> list[Value]:
    """The values of the schema's fields whose review item is final, once per run and item key."""
    values: list[Value] = []
    for run_id in run_ids:
        decisions = effective_decisions(run_store, run_id)
        seen: set[str] = set()
        for record in run_store.read_results(run_id):
            for f in record.get("fields") or []:
                key = results_field_key(record, f)
                decision = decisions.get(key)
                if f.get("field_id") not in field_ids or decision is None or key in seen:
                    continue
                seen.add(key)
                kind = "correct" if decision.get("decision") == "edit" else str(decision.get("decision"))
                values.append(Value(f["field_id"], kind, _failed_bound(f), _number(f), ReasonCode.VERIFIER_DISAGREES in (f.get("review_reasons") or []), f.get("value") is not None))
    return values


# --- proposing -------------------------------------------------------------------------------------------------------


def _outward(x: float, *, up: bool) -> float:
    """`x` rounded to 3 significant digits towards a looser bound: up for a maximum, down for a minimum."""
    d = Decimal(str(x))
    if d == 0:
        return 0.0
    unit = Decimal(1).scaleb(d.adjusted() - 2)
    return float((d / unit).to_integral_value(ROUND_CEILING if up else ROUND_FLOOR) * unit)


def _text(x: float) -> str:
    return format(Decimal(str(x)).normalize(), "f")


def _widen(field_id: str, bound: str, failed: list[Value], current: float | None) -> dict | None:
    approved = [v for v in failed if v.decision == "approve"]
    if len(failed) < MIN_VALUES or len(approved) < APPROVED_SHARE * len(failed):
        return None
    numbers = [v.number for v in approved if v.number is not None]
    if not numbers or current is None:
        return None
    up = bound == "max_value"
    new = _outward(max(numbers) if up else min(numbers), up=up)
    if (new <= current) if up else (new >= current):
        return None
    sentence = f"Raise the maximum from {_text(current)} to {_text(new)}" if up else f"Lower the minimum from {_text(current)} to {_text(new)}"
    return {"kind": "widen_check", "sentence": sentence, "evidence": [f"{len(failed)} failed, {len(approved)} approved"],
            "change": {"rules": {"fields": {field_id: {"check_config": {bound: new}}}}}}


def _always_review(project: Project, field_id: str, values: list[Value]) -> dict | None:
    if field_id in project.review.always_review_fields:
        return None
    wrong = sum(v.decision in ("correct", "reject") for v in values)
    disagreed = [v for v in values if v.verifier_disagreed]
    disagreed_wrong = sum(v.decision == "correct" for v in disagreed)
    evidence, kind = [], None
    if len(values) >= MIN_VALUES and wrong >= CORRECTED_SHARE * len(values):
        evidence.append(f"{len(values)} decided, {wrong} corrected or rejected")
        kind = "always_review"
    if len(disagreed) >= MIN_VALUES and disagreed_wrong >= CORRECTED_SHARE * len(disagreed):
        evidence.append(f"{len(disagreed)} with the verifier disagreeing, {disagreed_wrong} corrected")
        kind = kind or "verifier_disagrees"
    if kind is None:
        return None
    review = project.review.model_copy(update={"always_review_fields": [*project.review.always_review_fields, field_id]}).model_dump()
    return {"kind": kind, "sentence": "Always send this field to review", "evidence": evidence, "change": {"review": review}}


def propose(project: Project, schema: DataPointSchema, values: list[Value], cid: str) -> list[Proposal]:
    """Proposals of analysis `cid`; their ids carry it, so an id from an older analysis is never taken for a newer one's."""
    by_field: dict[str, list[Value]] = defaultdict(list)
    for v in values:
        by_field[v.field_id].append(v)
    found: list[dict] = []
    for f in schema.fields:
        mine = by_field.get(f.field_id, [])
        for bound in BOUNDS:
            failed = [v for v in mine if v.failed_bound == bound]
            if p := _widen(f.field_id, bound, failed, getattr(f.check_config, bound)):
                found.append({**p, "field_id": f.field_id})
        if p := _always_review(project, f.field_id, mine):
            found.append({**p, "field_id": f.field_id})
    return [Proposal(proposal_id=f"{cid}.p{n}", **p) for n, p in enumerate(found, start=1)]


def analyse(project: Project, schema: DataPointSchema, run_store: RunStore, cid: str) -> tuple[list[Proposal], int]:
    """(the proposals, the number of runs read)."""
    run_ids = project_runs(project.project_id, run_store)
    values = read_values(run_ids, {f.field_id for f in schema.fields}, run_store)
    return propose(project, schema, values, cid), len(run_ids)


# --- the stored analysis and its job ---------------------------------------------------------------------------------


def _repo(dsn: str) -> JsonDocumentRepo:
    return JsonDocumentRepo(dsn, NAMESPACE)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def start(project_id: str, settings: Settings) -> CalibrationStarted:
    """Stores a running analysis and queues its job."""
    project = store.get_project(project_id)
    if project.schema_ref is None:
        raise Conflict("Copy a schema first.")
    dsn = require_dsn(settings)
    cid = new_id("cal")
    _repo(dsn).put(cid, {**Calibration(calibration_id=cid, status="running", started_at=_now()).model_dump(mode="json"), "project_id": project_id})
    try:
        enqueue(dsn, KIND, {"project_id": project_id, "calibration_id": cid, "settings": settings_patch(settings)})
    except Exception:  # no job: nothing would ever end the analysis
        finish(dsn, cid, error=INTERRUPTED)
        raise
    return CalibrationStarted(calibration_id=cid)


def finish(dsn: str, cid: str, *, proposals: list[Proposal] | None = None, runs_read: int = 0, error: str | None = None) -> bool:
    """Stores the result of a running analysis; False when it is no longer running."""
    done = False

    def change(cur: dict | None) -> dict:
        nonlocal done
        if cur is None or cur.get("status") != "running":
            return cur or {}
        done = True
        return {**cur, "status": "failed" if error else "done", "finished_at": _now(), "error": error,
                "proposals": [p.model_dump(mode="json") for p in proposals or []], "runs_read": runs_read}

    if _repo(dsn).get(cid) is None:  # `update` would create the document
        return False
    _repo(dsn).update(cid, change)
    return done


def run_job(project_id: str, cid: str, settings: Settings, run_store: RunStore) -> None:
    """The job's work. Never raises: a failure is stored on the analysis."""
    dsn = require_dsn(settings)
    try:
        project = store.get_project(project_id)
        if project.schema_ref is None:
            raise Conflict("Copy a schema first.")
        schema = SchemaRegistry(dsn).get(project.schema_ref.schema_id, project.schema_ref.version)
        proposals, runs_read = analyse(project, schema, run_store, cid)
    except Exception as exc:  # noqa: BLE001 - shown on the analysis; nobody awaits this job
        finish(dsn, cid, error=f"{type(exc).__name__}: {exc}")
        return
    finish(dsn, cid, proposals=proposals, runs_read=runs_read)


def sweep(dsn: str) -> int:
    """Analyses still `running` after `ORPHAN_AFTER_MINUTES` that no job names: failed."""
    cutoff = datetime.now(UTC) - timedelta(minutes=ORPHAN_AFTER_MINUTES)
    return sum(finish(dsn, cid, error=INTERRUPTED) for cid, doc in _repo(dsn).list_items()
               if doc.get("status") == "running" and datetime.fromisoformat(doc["started_at"]) < cutoff
               and not has_active_job(dsn, KIND, "calibration_id", cid))


def _view(doc: dict[str, Any]) -> Calibration:
    return Calibration.model_validate({k: v for k, v in doc.items() if k != "project_id"})


def get(project_id: str, cid: str, settings: Settings) -> Calibration:
    doc = _repo(require_dsn(settings)).get(cid)
    if doc is None or doc.get("project_id") != project_id:
        raise NotFound("Calibration not found.")
    return _view(doc)


def latest(project_id: str, settings: Settings) -> Calibration:
    """The newest finished analysis of the project."""
    done = [d for _, d in _repo(require_dsn(settings)).list_items() if d.get("project_id") == project_id and d.get("status") == "done"]
    if not done:
        raise NotFound("No analysis yet.")
    return _view(max(done, key=lambda d: d["finished_at"]))
