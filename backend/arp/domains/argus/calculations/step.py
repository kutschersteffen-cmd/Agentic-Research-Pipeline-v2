"""The step after the extraction (spec calculation-workbench, "The step"): writes the results of all released calculations of one
project, without a model. It runs as the job `project_calculations`, one writer per project."""

from __future__ import annotations

import json
import logging

from arp.argus.flows import FlowStore
from arp.config import Settings
from arp.db.runs import RunStore
from arp.db.session import require_dsn, transaction
from arp.domains.argus.calculations import cases as case_bodies
from arp.domains.argus.calculations import compute, store
from arp.domains.argus.calculations.fields import project_schemas
from arp.domains.argus.projects import results
from arp.domains.argus.projects import store as projects
from arp.job_runtime.jobs import RunBusy, enqueue, settings_patch

logger = logging.getLogger(__name__)


def queue(project_id: str, settings: Settings) -> bool:
    """Queues the step; false when one of the project already waits (it will see everything that happened before it starts)."""
    try:
        enqueue(require_dsn(settings), store.KIND, {"project_id": project_id, "settings": settings_patch(settings)})
    except RunBusy:
        return False
    return True


def after_run_or_decision(run_store: RunStore, run_id: str, settings: Settings | None) -> None:
    """The hook of `arp.platform.hooks`: an extraction run of a project ended, or one of its values was decided."""
    from arp.config import get_settings

    manifest = run_store.load_manifest(run_id)
    project_id = manifest.params.get("project_id") if manifest else None
    if project_id and not manifest.params.get("workbench_id") and store.has_released(project_id):  # no job for a project that calculates nothing
        queue(project_id, settings or get_settings())


def calculations_with_table(table_id: str) -> list[str]:
    """`Project: Calculation` for each released calculation that reads the reference table."""
    return [f"{projects.get_project(project_id).name}: {name}" for project_id, name in store.reading(table_id)]


def recalculate_table(table_id: str) -> None:
    """The table has a new version: the step of every project that reads it."""
    from arp.config import get_settings

    for project_id in dict.fromkeys(project_id for project_id, _ in store.reading(table_id)):
        queue(project_id, get_settings())


def _json(value):
    return json.loads(json.dumps(value))


def run(project_id: str, settings: Settings) -> int:
    """Calculates and stores; returns how many rows it wrote."""
    run_store, flows = RunStore(require_dsn(settings), settings.runs_dir), FlowStore(require_dsn(settings), settings.runs_dir / "_flows")
    written = 0
    with transaction() as session:
        store.lock_project(session, project_id)
        calculations = [r for r in store.list_rows(project_id) if r.released_version]
        if not calculations:
            return 0
        project = projects.get_project(project_id)
        schemas, cells, companies = project_schemas(project), results.calculation_cells(project, run_store, flows), results.companies_of(project)
        fields = schemas.all_fields()
        for row in calculations:
            result_field = compute.result_field(schemas, row.field_id)
            fresh = {}
            if result_field is not None:
                stored = store.version_body(row.calculation_id, row.released_version)
                calculation = compute.calculation_of(stored, result_field[0], fields, schemas.object_fields())
                approved = case_bodies.approved(row.calculation_id)
                picking = case_bodies.companies_that_pick(approved)
                picked = results.stored_values(project, run_store, flows, picking) if picking else {}
                for (company, year), made in compute.results_of(calculation, stored, cells, companies, None, approved, picked).items():
                    fresh[company, year] = (row.released_version, made.case_id, made.result.state, _json(compute.result_json(made.result)), _json(made.watched))
            written += store.write_results(session, row.calculation_id, fresh)
    return written
