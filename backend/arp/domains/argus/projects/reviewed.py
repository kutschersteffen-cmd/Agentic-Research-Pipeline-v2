"""How much of a project people have reviewed: the counts of its Review and Calibration pages (spec argus-project-screens,
decisions 17 and 19). Only reads."""

from __future__ import annotations

from collections import Counter

from pydantic import BaseModel, Field

from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.db.runs import RunStore
from arp.domains.argus.projects.calibration import project_runs, read_values
from arp.domains.argus.projects.measure import saved_values
from arp.domains.argus.projects.model import Project
from arp.schemas.common import JobStatus

NEEDED = 20  # reviewed values before an analysis says more than chance would
_ENDED = (JobStatus.COMPLETED, JobStatus.PARTIALLY_COMPLETED)


class RunReviewShare(BaseModel):
    run_id: str
    created_at: str
    values: int
    review: int = Field(description="Values the run sent to a person.")
    share_pct: float


class CalibrationStatus(BaseModel):
    reviewed: int
    needed: int = NEEDED
    checked: int = Field(default=0, description="Values saved for the project to measure its runs against; one is enough for an analysis.")
    runs: list[RunReviewShare] = Field(description="Finished runs with values, oldest first.")


class DecisionCounts(BaseModel):
    approved: int
    overridden: int
    rejected: int


def _field_ids(project: Project) -> set[str]:
    ref = project.schema_ref
    return {f.field_id for f in SchemaRegistry().get(ref.schema_id, ref.version).fields} if ref else set()


def _share(run_id: str, field_ids: set[str], run_store: RunStore) -> RunReviewShare | None:
    manifest = run_store.load_manifest(run_id)
    if manifest is None or manifest.status not in _ENDED:
        return None
    routes = [f.get("route") for record in run_store.read_results(run_id) for f in record.get("fields") or [] if f.get("field_id") in field_ids]
    if not routes:
        return None
    review = sum(r in ("review", "hold") for r in routes)
    return RunReviewShare(run_id=run_id, created_at=manifest.created_at, values=len(routes), review=review, share_pct=round(100 * review / len(routes), 1))


def calibration_status(project: Project, run_store: RunStore, settings: Settings) -> CalibrationStatus:
    run_ids, field_ids = project_runs(project.project_id, run_store), _field_ids(project)
    shares = [s for run_id in run_ids if (s := _share(run_id, field_ids, run_store))]
    return CalibrationStatus(reviewed=len(read_values(run_ids, field_ids, run_store)),
                             checked=len(saved_values(project.project_id, settings).values), runs=sorted(shares, key=lambda s: s.created_at))


def decision_counts(project: Project, run_store: RunStore) -> DecisionCounts:
    """The final decisions on the main schema's values, by what the person did."""
    kinds = Counter(v.decision for v in read_values(project_runs(project.project_id, run_store), _field_ids(project), run_store))
    return DecisionCounts(approved=kinds["approve"], overridden=kinds["correct"], rejected=kinds["reject"])
