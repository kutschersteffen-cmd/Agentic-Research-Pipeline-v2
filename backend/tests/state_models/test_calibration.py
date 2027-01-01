"""A project's calibration (spec argus-projects-extras K1, K2): analyses started, run by a worker, lost with it and swept.
The real calibration module runs on Postgres; the analysis itself reads no runs here (the project has none), so the model is
about what surrounds it: what a calibration may touch, and how a running analysis ends."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule, run_state_machine_as_test
from sqlalchemy import create_engine, text

from arp.config import get_settings
from arp.db.fields import SchemaRegistry
from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.argus.projects import calibration, store
from arp.domains.argus.projects.model import ProjectPatch, ProjectSettings, ReviewRules
from arp.job_runtime.jobs import has_active_job
from arp.schemas.datapoints import DataPointSchema, SchemaRef
from tests.job_helpers import run_queued
from tests.test_argus_workbench import _field

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/domains/argus/projects/calibration.py",)
SYNC = "d36d77b99"

PROJECT = "themes"


class CalibrationMachine(RuleBasedStateMachine):
    def __init__(self, dsn) -> None:
        super().__init__()
        self.dsn, self.settings = dsn, get_settings()
        with create_engine(dsn).begin() as conn:  # every sequence starts from the four fresh rows and no analyses
            conn.execute(text("TRUNCATE projects"))
            conn.execute(text("DELETE FROM jobs WHERE kind = 'project_calibration'"))
            conn.execute(text("DELETE FROM app_documents WHERE namespace = :ns"), {"ns": calibration.NAMESPACE})
        schema_id = f"themes__{uuid.uuid4().hex[:8]}"
        registry = SchemaRegistry(dsn)
        saved = registry.save(DataPointSchema(schema_id=schema_id, name="s", fields=[_field("f1")]))
        registry.release(schema_id, saved.version, released_by="u")
        store.update_project(PROJECT, "u", schema_ref=SchemaRef(schema_id=schema_id, version=saved.version))
        self.repo = JsonDocumentRepo(dsn, calibration.NAMESPACE)
        self.old: set[str] = set()  # analyses that started long ago
        self.lost: set[str] = set()  # analyses whose job was lost with its worker

    def snapshot(self):
        return store.get_project(PROJECT)

    def docs(self) -> dict[str, dict]:
        return dict(self.repo.list_items())

    @rule()
    def start(self):
        before = self.snapshot()
        calibration.start(PROJECT, self.settings)
        assert self.snapshot() == before, "K1: starting an analysis changed the project"

    @rule()
    def worker_runs_the_jobs(self):
        before = self.snapshot()
        run_queued(self.dsn)
        assert self.snapshot() == before, "K1: an analysis changed the project"
        for cid, doc in self.docs().items():
            assert doc["status"] != "running" or cid in self.lost, f"K2: analysis {cid} is running and its job has ended"

    @rule()
    def time_passes(self):
        """Every analysis so far started over the orphan age ago."""
        age = (datetime.now(UTC) - timedelta(minutes=calibration.ORPHAN_AFTER_MINUTES + 1)).isoformat()
        for cid, doc in self.docs().items():
            self.repo.put(cid, {**doc, "started_at": age})
            self.old.add(cid)

    @rule()
    def worker_is_lost(self):
        """The queued jobs are never run (a worker lost with its job)."""
        self.lost |= {cid for cid, doc in self.docs().items() if doc["status"] == "running"}
        with create_engine(self.dsn).begin() as conn:
            conn.execute(text("UPDATE jobs SET status = 'failed' WHERE kind = 'project_calibration' AND status = 'queued'"))

    @rule(limit=st.sampled_from([5, 10, 15]))
    def person_changes_the_project(self, limit):
        store.update_project(PROJECT, "u2", patch=ProjectPatch(settings=ProjectSettings(cost_limit_usd=limit)),
                             review=ReviewRules(sample_pct=limit))

    @precondition(lambda self: bool(self.old))
    @rule()
    def sweep(self):
        before, with_job = self.snapshot(), {c for c in self.docs() if has_active_job(self.dsn, calibration.KIND, "calibration_id", c)}
        young = {c for c, doc in self.docs().items() if doc["status"] == "running" and c not in self.old}
        calibration.sweep(self.dsn)
        assert self.snapshot() == before, "K1: the sweep changed the project"
        for cid in young:
            assert self.docs()[cid]["status"] == "running", f"K2: the sweep ended analysis {cid}, which is younger than the orphan age"
        for cid in with_job:
            assert self.docs()[cid]["status"] == "running", f"K2: the sweep ended analysis {cid} while its job was active"
        for cid, doc in self.docs().items():
            if doc["status"] == "running" and cid in self.old:
                assert has_active_job(self.dsn, calibration.KIND, "calibration_id", cid), (
                    f"K2: old analysis {cid} is still running with no job after the sweep")
            if doc["status"] == "failed" and cid in self.old:
                assert doc["error"], f"K2: analysis {cid} failed with no error"

    @invariant()
    def finished_analyses_stay_finished(self):
        for cid, doc in self.docs().items():
            assert doc["status"] in ("running", "done", "failed"), f"K2: analysis {cid} is {doc['status']}"


def test_calibration(pg):
    run_state_machine_as_test(lambda: CalibrationMachine(pg), settings=settings.get_profile("state-models"))


def test_a_young_analysis_without_a_job_is_not_swept(pg):
    """K2: only an analysis older than the orphan age loses its job's end to the sweep. The random model reaches a young
    analysis with no job rarely (K2-2 survived 60 sequences), so it is written out."""
    machine = CalibrationMachine(pg)
    machine.start()
    machine.worker_is_lost()
    (cid,) = machine.docs()
    assert machine.docs()[cid]["status"] == "running"
    swept = calibration.sweep(pg)
    assert swept == 0, f"K2: the sweep ended {swept} analysis that is younger than the orphan age"
    assert machine.docs()[cid]["status"] == "running", f"K2: the sweep ended analysis {cid}, which is younger than the orphan age"
    machine.time_passes()
    machine.sweep()
    assert machine.docs()[cid]["status"] == "failed"


def test_an_old_analysis_with_a_waiting_job_is_not_swept(pg):
    """K2: a job that still waits keeps its analysis, however old it is. Written out for the same reason (K2-1 survived 60 sequences)."""
    machine = CalibrationMachine(pg)
    machine.start()
    machine.time_passes()
    machine.sweep()
