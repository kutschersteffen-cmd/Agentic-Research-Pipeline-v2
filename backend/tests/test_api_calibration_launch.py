"""POST /api/calibration/runs queues a `calibration_run` job for its run."""
from __future__ import annotations

from arp.api.routers import calibration as router
from arp.config import get_settings
from arp.storage.run_store import RunStore
from tests.job_helpers import jobs


async def test_calibration_run_is_queued_as_a_job(tmp_path, pg):
    run_store = RunStore(pg, tmp_path / "runs")
    out = await router.start_calibration_run(settings=get_settings(), run_store=run_store)
    (job,) = jobs(pg)
    assert (job["kind"], job["status"], job["run_id"]) == ("calibration_run", "queued", out["run_id"])
