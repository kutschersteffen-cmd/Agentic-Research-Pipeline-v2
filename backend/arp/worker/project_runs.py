"""The worker's `project_runs` job: once an hour it brings each Argus project's companies up to date and starts the
automatic runs (spec argus-project-screens, decisions 2 and 7)."""

from __future__ import annotations

import logging

from arp.argus.scheduled_start import start_saved_request
from arp.config import Settings
from arp.db.runs import RunStore
from arp.domains.argus.public import list_projects, refresh_or_run

logger = logging.getLogger(__name__)

STARTED_BY = "New report"  # what the run list shows in place of a person


def project_pass(settings: Settings, run_store: RunStore) -> list[str]:
    """One turn over every project; the ids of the runs it started. A project that fails does not stop the others."""
    started = []
    for project in list_projects():
        by = (f"project:{project.project_id}", STARTED_BY)
        try:
            run_id = refresh_or_run(project, settings, run_store, lambda req, by=by: start_saved_request(req, by, settings, run_store))
        except Exception:  # noqa: BLE001 - see above
            logger.exception("Automatic runs of project %s failed", project.project_id)
            continue
        if run_id:
            started.append(run_id)
    return started
