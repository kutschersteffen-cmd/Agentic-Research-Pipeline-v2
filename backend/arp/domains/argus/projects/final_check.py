"""The final check of a project: how right its newest run is on the checked values set aside (`held_out`).

These values are no longer an independent test once somebody tunes on them. So no other page and no comparison counts them,
the result shows only after a person opens the check, and every opening is kept with who opened it and for which setup."""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, Field

from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.runs import RunStore
from arp.db.session import require_dsn
from arp.domains.argus.projects import calibration, store
from arp.domains.argus.projects.measure import ENDED, RunRead, compared, saved_values
from arp.domains.argus.projects.store import Conflict
from arp.domains.argus.projects.yardstick import CheckedFact, Tally

NAMESPACE = "argus_final_checks"
NO_RUN = "Run the companies set aside with the present setup first."


class Opening(BaseModel):
    opened_at: str
    opened_by: str
    run_id: str
    project_rev: int
    values: int = Field(description="Set-aside values of the companies the run read.")
    companies: int
    result: Tally


class FinalCheck(BaseModel):
    """`GET /api/argus/projects/{id}/final-check`."""

    values: int = Field(description="Checked values set aside.")
    companies: int
    project_rev: int = Field(description="The present setup; an opening with another one says nothing about it.")
    openings: list[Opening] = Field(description="Newest first.")
    waits_for: str | None = Field(description="Why it cannot be opened now; null when it can.")


def _repo(settings: Settings) -> JsonDocumentRepo:
    return JsonDocumentRepo(require_dsn(settings), NAMESPACE)


def _set_aside(project_id: str, settings: Settings) -> list[CheckedFact]:
    return [f for f in saved_values(project_id, settings).values if f.held_out]


def _run(project_id: str, rev: int, facts: list[CheckedFact], settings: Settings, run_store: RunStore) -> RunRead | None:
    """The newest finished run of the present setup that read a company set aside."""
    known = {f.company_id for f in facts}
    for run_id in calibration.project_runs(project_id, run_store):
        manifest = run_store.load_manifest(run_id)
        if manifest is None or manifest.status not in ENDED or manifest.params.get("project_rev") != rev:
            continue
        read = RunRead(run_id, run_store, settings)
        if known & set(read.records):
            return read
    return None


def get(project_id: str, settings: Settings, run_store: RunStore) -> FinalCheck:
    project, facts = store.get_project(project_id), _set_aside(project_id, settings)
    openings = [Opening.model_validate(o) for o in (_repo(settings).get(project_id) or {}).get("openings", [])]
    read = _run(project_id, project.rev, facts, settings, run_store) if facts else None
    if not facts:
        waits_for: str | None = "No checked value is set aside."
    elif read is None:
        waits_for = NO_RUN
    else:
        waits_for = "The newest run was checked already." if any(o.run_id == read.run_id for o in openings) else None
    return FinalCheck(values=len(facts), companies=len({f.company_id for f in facts}), project_rev=project.rev, openings=openings[::-1], waits_for=waits_for)


def open_check(project_id: str, by: str, settings: Settings, run_store: RunStore) -> FinalCheck:
    """Measures the newest run on the values set aside and keeps the opening. A run is checked once: asking again changes
    nothing, so a double click does not count twice."""
    project, facts = store.get_project(project_id), _set_aside(project_id, settings)
    if project.schema_ref is None:
        raise Conflict("Copy a schema first.")
    if not facts:
        raise Conflict("No checked value is set aside.")
    read = _run(project_id, project.rev, facts, settings, run_store)
    if read is None:
        raise Conflict(NO_RUN)
    schema = SchemaRegistry(require_dsn(settings)).get(project.schema_ref.schema_id, project.schema_ref.version)
    read.judge(schema)
    mine = [f for f in facts if f.company_id in read.records]
    opening = Opening(opened_at=datetime.now(UTC).isoformat(), opened_by=by, run_id=read.run_id, project_rev=project.rev, values=len(mine),
                      companies=len({f.company_id for f in mine}), result=compared(read, schema, mine).total)

    def add(cur: dict | None) -> dict:
        kept = (cur or {}).get("openings", [])
        return {"openings": kept if any(o["run_id"] == read.run_id for o in kept) else [*kept, opening.model_dump(mode="json")]}

    _repo(settings).update(project_id, add)
    return get(project_id, settings, run_store)
