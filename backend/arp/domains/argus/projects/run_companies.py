"""What one run of a project did per company, for its Runs page (spec argus-project-screens, decision 16). Only reads."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select

from arp.argus.flows import safe_key
from arp.db.models import RunCompany
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.domains.argus.projects.store import NotFound
from arp.job_runtime.review_queue import effective_decisions
from arp.schemas.common import JobStatus
from arp.schemas.review import results_field_key

CompanyStatus = Literal["waiting", "running", "completed", "failed", "not_read"]


# What a company without a result and without an error is, by the run's status.
_UNFINISHED: dict[JobStatus, CompanyStatus] = {JobStatus.PENDING: "waiting", JobStatus.RUNNING: "running", JobStatus.CANCELLED: "not_read"}


class RunCompanyResult(BaseModel):
    company_id: str = Field(description="The registry id: what `POST .../runs` takes as `company_ids`.")
    ref_id: str = Field(description="The id the run's progress and calls name the company by.")
    name: str
    status: CompanyStatus
    fields: int
    open: int = Field(description="Values that wait for a person.")


class RunCompanies(BaseModel):
    companies: list[RunCompanyResult]


def _counts(run_store: RunStore, run_id: str) -> dict[str, tuple[int, int]]:
    """Per company the run finished, by the key it is filed under: the values read and those still open."""
    decided = effective_decisions(run_store, run_id)
    counts = {}
    for record in run_store.read_results(run_id):
        rows = record.get("fields") or []
        waiting = [f for f in rows if f.get("route") in ("review", "hold") and results_field_key(record, f) not in decided]
        counts[str(record.get("company_id")).lower()] = (len(rows), len(waiting))
    return counts


def run_companies(project_id: str, run_id: str, run_store: RunStore) -> RunCompanies:
    manifest = run_store.load_manifest(run_id)
    if manifest is None or manifest.params.get("project_id") != project_id:
        raise NotFound("This project has no such run.")
    unfinished = _UNFINISHED.get(manifest.status, "failed")
    with transaction() as session:
        asked = session.execute(select(RunCompany.ref, RunCompany.company_id).where(RunCompany.run_id == run_id)).all()
    counts = _counts(run_store, run_id)
    failed = {str(row["key"]).lower() for row in run_store.read_errors(run_id) if "key" in row and not row.get("review")}

    def result(ref: dict, company_id: object) -> RunCompanyResult:
        keys = (ref["company_id"].lower(), safe_key(ref["company_id"]).lower())
        found = counts.get(keys[0]) or counts.get(keys[1])
        missing: CompanyStatus = "failed" if failed.intersection(keys) else unfinished
        fields, waiting = found or (0, 0)
        return RunCompanyResult(company_id=str(company_id), ref_id=ref["company_id"], name=ref["name"],
                                status="completed" if found else missing, fields=fields, open=waiting)

    return RunCompanies(companies=sorted((result(ref, i) for ref, i in asked), key=lambda c: c.name.lower()))
