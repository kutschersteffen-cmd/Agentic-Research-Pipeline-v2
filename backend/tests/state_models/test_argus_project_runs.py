"""Argus projects (spec argus-project-screens): the real run start and dataset hand-over on Postgres. Runs start by hand or by
the worker's turn and end, values are read, decided and corrected, the setup changes, and datasets are written in between.
D1: a dataset version never changes and the numbers have no gap. R1: never two active runs of one project and schema."""

from __future__ import annotations

from datetime import UTC, datetime
from itertools import count
from uuid import uuid4

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test
from sqlalchemy import update

from arp.argus.flows import FlowStore
from arp.config import Settings
from arp.db.companies import ensure_universe_company
from arp.db.fields import SchemaRegistry
from arp.db.models import Document, Run
from arp.db.postgres_models import Job
from arp.db.runs import RunStore
from arp.db.session import transaction
from arp.domains.argus.projects import datasets, runs, store
from arp.domains.argus.projects.datasets import DatasetRequest
from arp.domains.argus.projects.model import ProjectPatch, ReviewRules
from arp.domains.argus.projects.runs import RunStart
from arp.domains.argus.projects.schema_copy import copy_schema
from arp.domains.argus.projects.store import Conflict
from arp.schemas.common import RunManifest
from arp.schemas.datapoints import DataPointSchema, SchemaRef

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/domains/argus/projects/runs.py", "arp/domains/argus/projects/datasets.py")
SYNC = "81faef45"

SOURCE = SchemaRef(schema_id="sch_state", version=1)


class RunsMachine(RuleBasedStateMachine):
    def __init__(self, cfg: Settings, run_store: RunStore, company: str) -> None:
        super().__init__()
        self.cfg, self.run_store, self.company = cfg, run_store, company
        self.flows = FlowStore(cfg.postgres_dsn, cfg.runs_dir / "argus_flows")
        self.project = store.create_project(f"P {uuid4().hex[:8]}", "u").project_id
        copy_schema(store.get_project(self.project), SOURCE, "u")
        store.update_project(self.project, "u", patch=ProjectPatch(universe=[company]))
        self.values = count(1)
        self.active: list[str] = []
        self.ended: list[str] = []
        self.versions: dict[int, dict] = {}

    def _create(self, req) -> str:
        """Stands for the extraction start: the run exists with its companies and one value to decide."""
        run_id, field = f"extraction_{uuid4().hex[:12]}", f"{self.project.replace('-', '_')}__f1"
        self.run_store.save_manifest(RunManifest(
            run_id=run_id, run_type="extraction", status="running", company_count=1, completed_count=1, params=req.profile_params.manifest_params()))
        self.run_store.save_companies(run_id, req.companies)
        self.run_store.append_result(run_id, {"company_id": req.companies[0].company_id, "name": "A", "issuer_key": self.company, "fields": [
            {"field_id": field, "field_name": "F1", "value": next(self.values), "value_state": "found", "unit": "t", "period_end": "2025-12-31",
             "route": "review"}]})
        self.active.append(run_id)
        return run_id

    @rule(scope=st.sampled_from(["all", "new", "failed"]))
    def start(self, scope):
        going = bool(self.active)
        try:
            runs.start_run(self.project, RunStart(scope=scope), self.cfg, self.run_store, self._create)
        except Conflict:
            return
        assert not going, "R1: a run started while another was going"

    @rule(auto=st.booleans())
    def worker_turn(self, auto):
        going = bool(self.active)
        project = store.update_project(self.project, "u", setup=lambda s: s.model_copy(update={"auto_run": auto}))
        started = runs.refresh_or_run(project, self.cfg, self.run_store, self._create)
        assert not (started and going), "R1: the worker started a run while another was going"
        assert auto or started is None, "R1: the worker started a run nobody asked for"

    @rule()
    def resume(self):
        """As the resume route does: its job is queued, and the run reads as it ended until a worker takes it."""
        if not self.ended:
            return
        run_id, going = self.ended[-1], bool(self.active)
        try:
            with runs.only_run(self.project, None, self.run_store, resumed=run_id), transaction() as s:
                s.add(Job(kind="run", status="queued", run_id=run_id, params={}))
        except Conflict:
            assert going, "a run could not resume though none was going"
            return
        assert not going, "R1: a run resumed while another was going"
        self.active.append(self.ended.pop())

    @rule(status=st.sampled_from(["completed", "failed", "cancelled"]))
    def end_run(self, status):
        for run_id in self.active:
            with transaction() as s:
                s.execute(update(Run).where(Run.run_id == run_id).values(status=status))
                s.execute(update(Job).where(Job.run_id == run_id).values(status="done"))
        self.ended += self.active
        self.active = []

    @rule(decision=st.sampled_from(["approve", "correct", "reject"]))
    def decide(self, decision):
        if not self.ended:
            return
        self.run_store.append_decision_row(self.ended[-1], {
            "item_key": f"{self.company}:{self.project.replace('-', '_')}__f1:2025-12-31", "decision": decision, "reason_code": "other", "reviewer": "R",
            "user_id": "r", "role": "approver", "step": "resolution", "snapshot_id": "s", "decided_at": datetime.now(UTC).isoformat(),
            **({"corrected_value": {"value": next(self.values)}} if decision == "correct" else {})})

    @rule(share=st.sampled_from([0, 10]), years=st.sampled_from([1, 3]))
    def change_project(self, share, years):
        store.update_project(self.project, "u", review=ReviewRules(sample_pct=share), setup=lambda s: s.model_copy(update={"prior_years": years}))

    @rule()
    def hand_over(self):
        try:
            made = datasets.create_dataset(store.get_project(self.project), DatasetRequest(), "u", self.cfg, self.run_store, self.flows)
        except Conflict:
            return
        assert made.version == len(self.versions) + 1, "D1: the version numbers have a gap"
        self.versions[made.version] = made.model_dump()

    @invariant()
    def rules_hold(self):
        assert len(self.active) <= 1, "R1: two runs of the project are active"
        assert [d.version for d in datasets.list_datasets(self.project, self.cfg).datasets] == sorted(self.versions, reverse=True), "D1: a version is missing"
        for version, body in self.versions.items():
            assert datasets.get_dataset(self.project, version, self.cfg).model_dump() == body, f"D1: version {version} changed"


def test_argus_project_runs(pg, tmp_path):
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
    run_state_machine_as_test(lambda: RunsMachine(cfg, run_store, str(company)), settings=settings.get_profile("state-models"))
