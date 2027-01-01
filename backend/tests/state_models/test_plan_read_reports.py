"""The plan step `read_reports` (spec task-files, P8): the real step, executor and project run start on Postgres. The start may crash
after it made its run (the process dies, or an error fails the step), the run may outlive a lost step, and the plan is run again.
P8: the step starts a second run only after its earlier ones failed or were cancelled, and it never fails because of its own run."""

from __future__ import annotations

from contextlib import suppress
from datetime import UTC, datetime
from unittest.mock import patch
from uuid import uuid4

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from sqlalchemy import update

from arp.config import Settings
from arp.db.companies import ensure_universe_company
from arp.db.fields import SchemaRegistry
from arp.db.models import Document, Run
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.domains.argus.projects import store as projects
from arp.domains.argus.projects.model import ProjectPatch
from arp.domains.argus.projects.runs import STILL_GOING
from arp.domains.argus.projects.schema_copy import copy_schema
from arp.job_runtime.job_manager import JobManager
from arp.orchestration import plan_steps
from arp.orchestration.plan_executor import PlanNotRunnable, run_plan
from arp.orchestration.plan_store import PlanStore
from arp.schemas.datapoints import DataPointSchema, SchemaRef
from tests.plan_fixtures import plan, step

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/orchestration/plan_steps.py", "arp/orchestration/plan_executor.py", "arp/domains/argus/projects/runs.py")
SYNC = "d342a6e8"

SOURCE = SchemaRef(schema_id="sch_state", version=1)


class Killed(BaseException):
    """The worker process dies: nothing catches it, so the step stays `starting`."""


class ReadReportsMachine(RuleBasedStateMachine):
    def __init__(self, cfg: Settings, run_store: RunStore, company: str) -> None:
        super().__init__()
        self.cfg, self.run_store, self.plans = cfg, run_store, PlanStore(cfg.postgres_dsn)
        project = projects.create_project(f"P {uuid4().hex[:8]}", "u").project_id
        copy_schema(projects.get_project(project), SOURCE, "u")
        projects.update_project(project, "u", patch=ProjectPatch(universe=[company]))
        self.plan_id = self.plans.create("b", plan(step("r", "read_reports", project_id=project, scope="all")))
        self.plans.approve(self.plan_id, "u")
        self.runs: list[str] = []
        self.crash: type[BaseException] | None = None
        self.run_ends: str | None = None
        self.twice = False

    def _create(self, req, _by, _settings, run_store) -> str:
        """Stands for the extraction start: the run exists under the step's launch key, then the start may crash."""
        before = [run_store.load_manifest(r).status.value for r in self.runs]
        self.twice = self.twice or any(status not in {"failed", "cancelled"} for status in before)
        run_id = JobManager(run_store).create_run("extraction", req.profile_params.manifest_params(), 1, companies=req.companies).run_id
        self.runs.append(run_id)
        crash, self.crash = self.crash, None
        if crash:
            raise crash("lost after the run was made")
        return run_id

    def _wait(self, _settings, _run_store, run_id: str) -> None:
        if self.run_ends is None:
            raise RuntimeError("the worker was lost while the run went on")
        self._end(run_id, self.run_ends)

    def _end(self, run_id: str, status: str) -> None:
        with transaction() as s:
            s.execute(update(Run).where(Run.run_id == run_id, Run.status.in_(["pending", "running"])).values(status=status))

    @rule(crash=st.sampled_from([None, Killed, RuntimeError]), run_ends=st.sampled_from([None, "completed", "failed", "cancelled"]))
    def run_the_plan(self, crash, run_ends):
        """A worker runs the plan, for the first time or again after a crash or a failure."""
        self.crash, self.run_ends = crash, run_ends
        with patch("arp.argus.scheduled_start.start_saved_request", self._create), patch.object(plan_steps, "_run_as_job", self._wait):
            steps = plan_steps.build_steps(self.cfg, self.run_store)
            with suppress(Killed, PlanNotRunnable):
                run_plan(self.plan_id, self.plans, steps, lambda _call: True)

    @rule(status=st.sampled_from(["completed", "failed", "cancelled"]))
    def the_run_ends_without_the_step(self, status):
        for run_id in self.runs:
            self._end(run_id, status)

    @invariant()
    def p8_one_run_and_never_in_its_own_way(self):
        assert not self.twice or "P8" in KNOWN_BROKEN, f"P8: a second run was started beside one that goes on or ended well: {self.runs}"
        error = self.plans.get(self.plan_id)["error"] or ""
        assert STILL_GOING not in error or "P8" in KNOWN_BROKEN, f"P8: the step failed because of its own run: {error}"


def test_plan_read_reports(pg, tmp_path):
    cfg = Settings(anthropic_api_key="unused", runs_dir=tmp_path / "runs", cache_dir=tmp_path / "cache", postgres_dsn=pg)
    registry = SchemaRegistry(pg)
    registry.save(DataPointSchema.model_validate({"schema_id": SOURCE.schema_id, "name": "State", "fields": [
        {"field_id": "f1", "name": "F1", "unit": "t", "description": "d", "data_type": "number", "extraction_instructions": "Look"}]}))
    registry.release(SOURCE.schema_id, 1, "u")
    now = datetime.now(UTC)
    with transaction() as s:
        company = ensure_universe_company(s, "alpha", name="Alpha")
        s.add(Document(doc_id="doc_1", company_id=company, doc_type="annual_report", title="R", content_key="k", first_seen_at=now, last_seen_at=now))
    run_store = RunStore(pg, cfg.runs_dir)
    run_state_machine_as_test(lambda: ReadReportsMachine(cfg, run_store, str(company)), settings=settings.get_profile("state-models"))
