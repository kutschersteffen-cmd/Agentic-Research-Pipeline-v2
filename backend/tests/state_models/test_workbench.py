"""A project's workbench (spec argus-projects W1): a dry run of two trial runs, the project changing under it, and adopt. The
real store and workbench run on Postgres; the two runs are queued rows that the steps finish, fail or cancel. The rule says
when adopting B may change the project and by how much."""

from __future__ import annotations

import asyncio
import uuid

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from arp.argus.profiles import ProfileOverrides
from arp.argus.start_request import StartRequest
from arp.config import get_settings
from arp.db.fields import SchemaRegistry
from arp.db.runs import RunStore
from arp.domains.argus.projects import store, workbench
from arp.domains.argus.projects.model import ProjectPatch, ReviewRules
from arp.domains.argus.projects.store import ProjectError
from arp.job_runtime.job_manager import JobManager
from arp.schemas.datapoints import DataPointSchema, SchemaRef
from tests.test_argus_workbench import _field, _seed

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/domains/argus/projects/workbench.py",)
SYNC = "d664e0546"

PROJECT = "themes"


class WorkbenchMachine(RuleBasedStateMachine):
    def __init__(self, dsn, runs_dir) -> None:
        super().__init__()
        self.settings = get_settings()
        self.runs = RunStore(dsn, runs_dir)
        self.jobs = JobManager(self.runs)
        self.ids = [_seed(dsn, f"c{n}") for n in range(3)]
        schema_id = f"themes__{uuid.uuid4().hex[:8]}"
        registry = SchemaRegistry(dsn)
        saved = registry.save(DataPointSchema(schema_id=schema_id, name="s", fields=[_field("f1")]))
        registry.release(schema_id, saved.version, released_by="u")
        store.update_project(PROJECT, "u", patch=ProjectPatch(universe=self.ids, settings=ProfileOverrides().model_dump()), review=ReviewRules(),
                             schema_ref=SchemaRef(schema_id=schema_id, version=saved.version))
        self.wid: str | None = None
        self.run_ids: dict[str, str] = {}
        self.candidate_settings = ProfileOverrides()
        self.start_rev = 0
        self.start_dry_run()

    def start_dry_run(self) -> None:
        async def start(req: StartRequest) -> str:
            return self.jobs.create_run("extraction", {}, len(req.companies or []), companies=req.companies).run_id

        project = store.get_project(PROJECT)
        body = workbench.DryRunRequest(companies=self.ids, variant=workbench.Variant(settings=ProfileOverrides(mode="max")))
        self.wid = asyncio.run(workbench.start_dry_run(PROJECT, body, "u", self.settings, self.runs, start))["workbench_id"]
        doc = workbench._record(self.settings, PROJECT, self.wid)
        self.run_ids = {v: doc["variants"][v]["run_id"] for v in "AB"}
        self.candidate_settings = workbench.merged_settings(project.settings, ProfileOverrides(mode="max"))
        self.start_rev = project.rev

    def status(self) -> str:
        return workbench.get_dry_run(PROJECT, self.wid, self.settings, self.runs)["status"]

    @rule()
    def new_dry_run(self):
        self.start_dry_run()

    @rule(which=st.sampled_from("AB"))
    def finish_run(self, which):
        if self.runs.load_manifest(self.run_ids[which]).status.value in ("pending", "running"):
            self.jobs.finish_run(self.run_ids[which])

    @rule(which=st.sampled_from("AB"))
    def fail_run(self, which):
        if self.runs.load_manifest(self.run_ids[which]).status.value in ("pending", "running"):
            self.jobs.finish_run(self.run_ids[which], error="boom")

    @rule(which=st.sampled_from("AB"))
    def cancel_run(self, which):
        if self.runs.load_manifest(self.run_ids[which]).status.value in ("pending", "running"):
            self.jobs.request_cancel(self.run_ids[which])
            self.jobs.finish_run(self.run_ids[which], error="cancelled")

    @rule(limit=st.sampled_from([5, 10, 15]))
    def change_project(self, limit):
        store.update_project(PROJECT, "u2", patch=ProjectPatch(settings=ProfileOverrides(cost_limit_usd=limit).model_dump()))

    @rule()
    def adopt(self):
        before, status = store.get_project(PROJECT), self.status()
        equals_b = before.settings == self.candidate_settings
        try:
            after = workbench.adopt(PROJECT, self.wid, "u", self.settings, self.runs)
        except ProjectError:
            after = None
        now = store.get_project(PROJECT)
        if after is None:  # a refusal changes nothing, and only a stale or unfinished dry run is refused
            allowed = status == "done" and (equals_b or before.rev == self.start_rev)
            assert not allowed or "W1" in KNOWN_BROKEN, "W1: a finished dry run of an unchanged project was refused"
            assert now == before or "W1" in KNOWN_BROKEN, f"W1: a refused adopt changed the project (rev {before.rev} -> {now.rev})"
            return
        assert status == "done" or "W1" in KNOWN_BROKEN, f"W1: a dry run that is {status} was adopted"
        assert equals_b or before.rev == self.start_rev or "W1" in KNOWN_BROKEN, "W1: B was adopted over a project changed since the dry run"
        assert now.settings == self.candidate_settings or "W1" in KNOWN_BROKEN, "W1: adopting B did not make its settings the project's"
        assert now.rev == before.rev + (0 if equals_b else 1) or "W1" in KNOWN_BROKEN, (
            f"W1: adopting raised rev from {before.rev} to {now.rev} (project already equal to B: {equals_b})")

    @invariant()
    def rev_never_falls(self):
        assert store.get_project(PROJECT).rev >= self.start_rev or "W1" in KNOWN_BROKEN, "W1: rev fell"


def test_workbench(pg, tmp_path):
    run_state_machine_as_test(lambda: WorkbenchMachine(pg, tmp_path / "runs"), settings=settings.get_profile("state-models"))
