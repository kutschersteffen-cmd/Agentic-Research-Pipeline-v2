"""showcase-argus-fixes, PR 3: a run's companies name the central id their company link opens (AC-127)."""
from __future__ import annotations

import uuid

from arp.api.routers.extraction import run_companies
from arp.db.runs import RunStore
from arp.job_runtime.job_manager import JobManager


def test_a_runs_companies_name_their_central_id(tmp_path, pg):
    store = RunStore(pg, tmp_path)
    run_id = JobManager(store).create_run("extraction", {}, 2).run_id
    central = str(uuid.uuid4())
    store.put_input(run_id, "start_request", {"profile": "custom", "companies": [
        {"company_id": "aapl", "name": "Apple", "entity_id": central}, {"company_id": "acme", "name": "Acme"}]})
    rows = run_companies(store, run_id, [], [])
    assert [(r["company_id"], r["entity_id"]) for r in rows] == [("aapl", central), ("acme", None)]  # AC-127
