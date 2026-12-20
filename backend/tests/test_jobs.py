import subprocess
import sys
import threading
from datetime import datetime
from unittest.mock import patch

import pytest

from arp.config import Settings
from arp.discovery.identity_pipeline import create_identity_run
from arp.discovery.pipeline import create_discovery_run
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import RunBusy, enqueue_run, job_alive, run_lease
from arp.research.pipeline import create_theme_run
from arp.runtime.job_handlers import mark_run_failed
from arp.schemas.common import CompanyRef
from arp.schemas.thematic import ThemeDefinition
from arp.storage.run_store import RunStore

COMPANIES = [CompanyRef(company_id="c1", name="One"), CompanyRef(company_id="c2", name="Two", ticker="TWO")]


def test_run_lease_refuses_second_holder(tmp_path, pg):
    store = RunStore(pg, tmp_path)
    with run_lease(store, "r1"):
        with pytest.raises(RunBusy), run_lease(RunStore(pg, tmp_path), "r1"):
            pass
        seen = []

        def other():
            try:
                with run_lease(store, "r1"):
                    pass
            except RunBusy:
                seen.append("busy")

        t = threading.Thread(target=other)
        t.start()
        t.join()
        assert seen == ["busy"]
    with run_lease(store, "r1"):
        pass


def test_run_lease_released_when_process_killed(tmp_path, pg):
    code = (
        "import sys, time; from pathlib import Path\n"
        "from arp.job_runtime.jobs import run_lease\n"
        "from arp.storage.run_store import RunStore\n"
        "with run_lease(RunStore(sys.argv[2], Path(sys.argv[1])), 'r1'):\n"
        "    print('ready', flush=True); time.sleep(60)\n"
    )
    proc = subprocess.Popen([sys.executable, "-c", code, str(tmp_path), pg], stdout=subprocess.PIPE, text=True)
    try:
        assert proc.stdout.readline().strip() == "ready"
        with pytest.raises(RunBusy), run_lease(RunStore(pg, tmp_path), "r1"):
            pass
    finally:
        proc.kill()
        proc.wait()
    with run_lease(RunStore(pg, tmp_path), "r1"):
        pass


def test_a_queued_job_holds_the_run_against_a_second_job(tmp_path, pg):
    store = RunStore(pg, tmp_path)
    run = JobManager(store).create_run("extraction", {}, 0)
    outcome = [job_alive(pg, run.run_id)]
    enqueue_run(store, run.run_id, Settings(runs_dir=tmp_path))
    outcome.append(job_alive(pg, run.run_id))
    with pytest.raises(RunBusy):
        enqueue_run(store, run.run_id, Settings(runs_dir=tmp_path))
    assert outcome == [False, True]
    assert job_alive(pg, None) is False


def _fail_run(store, message):
    run = JobManager(store).create_run("extraction", {}, 0)
    mark_run_failed(store, run.run_id, RuntimeError(message))
    return run.run_id


def test_failed_job_records_run_failed_event(tmp_path, pg):
    store = RunStore(pg, tmp_path)
    run_id = _fail_run(store, "provider down")
    manifest = store.load_manifest(run_id)
    assert manifest.status == "failed"
    assert manifest.error == "RuntimeError: provider down"
    (event,) = store.read_events(run_id)
    assert event["type"] == "run_failed"
    assert datetime.fromisoformat(event["at"]).tzinfo is not None
    assert "RuntimeError: provider down" in event["traceback"]


def test_run_failed_event_traceback_is_cut(tmp_path, pg):
    store = RunStore(pg, tmp_path)
    run_id = _fail_run(store, "x" * 20000)
    (event,) = store.read_events(run_id)
    assert len(event["traceback"]) == 8000


def test_event_write_failure_does_not_break_mark_failed(tmp_path, pg):
    store = RunStore(pg, tmp_path)
    run = JobManager(store).create_run("extraction", {}, 0)
    with patch.object(RunStore, "append_event", side_effect=OSError("disk full")) as append_event:
        mark_run_failed(store, run.run_id, RuntimeError("provider down"))
    append_event.assert_called_once()
    assert store.load_manifest(run.run_id).status == "failed"


def _plain(companies):
    """Stored refs carry the registry's entity_id; the input refs do not."""
    assert all(c.entity_id for c in companies)
    return [c.model_copy(update={"entity_id": None}) for c in companies]


def test_create_run_stores_companies(tmp_path, pg):
    store = RunStore(pg, tmp_path)
    jm = JobManager(store)
    run = jm.create_run("extraction", {}, 2, companies=COMPANIES)
    assert _plain(store.load_companies(run.run_id)) == COMPANIES
    assert store.load_companies(jm.create_run("extraction", {}, 0).run_id) is None


def test_review_stopped_key_counts_as_done(tmp_path, pg):
    store = RunStore(pg, tmp_path)
    store.append_result("r", {"_key": "c0"})
    store.append_error("r", {"key": "c1", "error": "x", "review": True, "report": {}})
    store.append_error("r", {"key": "c2", "error": "y"})
    assert store.done_keys("r", include_errors=True) == {"c0", "c1"}
    assert store.done_keys("r") == {"c0"}


def test_creators_store_companies(tmp_path, pg):
    store = RunStore(pg, tmp_path)
    settings = Settings()
    ids = [
        create_theme_run(ThemeDefinition(name="T", description=""), COMPANIES, settings, store),
        create_identity_run(COMPANIES, store),
        create_discovery_run(COMPANIES, None, "test", store),
    ]
    for run_id in ids:
        assert _plain(store.load_companies(run_id)) == COMPANIES


def test_concurrent_discovery_start_is_refused(tmp_path, pg):
    store = RunStore(pg, tmp_path)
    settings = Settings(runs_dir=tmp_path)
    run_id = create_discovery_run(COMPANIES, None, "test", store)
    enqueue_run(store, run_id, settings)
    with pytest.raises(RunBusy):
        enqueue_run(store, run_id, settings)
    assert job_alive(pg, run_id)
