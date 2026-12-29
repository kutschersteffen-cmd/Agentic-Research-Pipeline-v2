"""Research Orchestrator adapters: company hand-off between steps and the review gate (plan task 7)."""
from __future__ import annotations

import pytest

from arp.config import get_settings
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.review_queue import queue_for_review, record_review_decision
from arp.orchestration.plan_steps import _companies, _result, build_reviewed, build_steps
from arp.schemas.common import CompanyRef

pytestmark = pytest.mark.usefixtures("pg")  # reports are rows in Postgres

ACME = CompanyRef(company_id="acme", name="Acme")
BETA = CompanyRef(company_id="beta", name="Beta")


@pytest.fixture(autouse=True)
def _no_llm(monkeypatch):
    """Adapters build LLM clients; the patched run types never use them, and CI has no API key."""
    import arp.llm.factory as factory

    monkeypatch.setattr(factory, "build_llm_client", lambda *a, **k: None)
    monkeypatch.setattr(factory, "build_verifier_llm_client", lambda *a, **k: None)
    monkeypatch.setattr("arp.orchestration.resume.build_llm_client", lambda *a, **k: None)  # the run's job builds its clients here
    monkeypatch.setattr("arp.orchestration.resume.build_verifier_llm_client", lambda *a, **k: None)


@pytest.fixture
def universe_run(run_store):
    return JobManager(run_store).create_run("theme", {}, 2, companies=[ACME, BETA]).run_id


def test_companies_come_from_the_universe_run(run_store, universe_run):
    assert [c.company_id for c in _companies(run_store, universe_run, None)] == ["acme", "beta"]
    assert [c.company_id for c in _companies(run_store, universe_run, ["beta"])] == ["beta"]


def test_gate_until_every_item_is_decided(run_store, universe_run):
    queue_for_review(run_store, universe_run, "k1", {"why": "low confidence"})
    assert _result(universe_run, run_store)["gate"] is True
    reviewed = build_reviewed(run_store)
    assert reviewed({"run_id": universe_run}) is False
    record_review_decision(run_store, universe_run, "k1", "approve", "alice", None)
    assert reviewed({"run_id": universe_run}) is True


def test_all_ten_kinds_present(run_store):
    assert len(build_steps(get_settings(), run_store)) == 6


def test_report_gate_until_storyline_approved(run_store, monkeypatch):
    from types import SimpleNamespace as NS

    import arp.storage.factories as factories
    from arp.schemas.reporting import ReportStatus

    status = {"s": ReportStatus.STORYLINE_READY}
    monkeypatch.setattr(factories, "get_reporting_store", lambda: NS(load_manifest=lambda _id: NS(status=status["s"])))
    reviewed = build_reviewed(run_store)
    assert reviewed({"result_ref": "report:rep_1"}) is False
    status["s"] = ReportStatus.COMPLETED
    assert reviewed({"result_ref": "report:rep_1"}) is True


def test_report_step_starts_and_finishes(monkeypatch):
    from types import SimpleNamespace as NS

    import arp.reporting.service as reporting_service
    import arp.storage.factories as factories
    from arp.schemas.reporting import ReportStatus

    rendered = []

    class FakeService:
        def __init__(self, _store):
            pass

        async def create_and_plan(self, req, _llm, **_kw):
            assert [r.ref_id for r in req.run_refs] == ["r1"]
            return NS(report_id="rep_42")

        async def render_from_plan(self, report_id):
            rendered.append(report_id)
            return NS(report_id=report_id, status=ReportStatus.COMPLETED)

    monkeypatch.setattr(reporting_service, "ReportingService", FakeService)
    monkeypatch.setattr(factories, "get_reporting_store", lambda: NS(load_manifest=lambda rid: NS(report_id=rid, status=ReportStatus.PLAN_READY)))
    step = build_steps(get_settings(), None)["report_render"]  # type: ignore[arg-type]
    rid = step.start(None, source_ids=["r1"])
    assert rid == "rep_42"
    out = step.finish(rid)
    assert rendered == ["rep_42"]
    assert out == {"id": "rep_42", "run_id": None, "result_ref": "report:rep_42", "companies": [], "gate": False}


class _Recorder:
    """Stands in for a run type's execution (the run's job calls it); finishes the run it was given."""

    def __init__(self, run_store):
        self.run_store, self.executed = run_store, []

    async def execute(self, run_id, *args, **kwargs):
        self.executed.append(run_id)
        JobManager(self.run_store).finish_run(run_id)
        return run_id


@pytest.mark.parametrize(("kind", "module", "execute"), [
    ("document_discovery", "arp.discovery.pipeline", "execute_discovery_run"),
    ("xbrl_facts", "arp.xbrl_pipeline.fetch", "execute_xbrl_run"),
    ("identity_resolution", "arp.discovery.identity_pipeline", "execute_identity_run"),
])
def test_background_adapters_pass_filtered_companies(run_store, universe_run, monkeypatch, kind, module, execute):
    import importlib

    rec = _Recorder(run_store)
    monkeypatch.setattr(importlib.import_module(module), execute, rec.execute)
    monkeypatch.setattr("arp.retrieval.registry_factory.get_registry", lambda: None)
    out = build_steps(get_settings(), run_store)[kind](universe_run_id=universe_run, companies=["beta"])
    assert [c.company_id for c in run_store.load_companies(out["run_id"])] == ["beta"]  # the job ran the stored companies
    assert rec.executed == [out["run_id"]]
    assert out["run_id"] and out["gate"] is False


def test_extraction_adapter_loads_schema(run_store, universe_run, monkeypatch):
    import arp.db.fields as fields
    import arp.extraction.pipeline as pipeline

    rec = _Recorder(run_store)

    def create(schema, refs, *a, **k):
        return JobManager(run_store).create_run("extraction", {}, len(refs), companies=refs).run_id

    monkeypatch.setattr(fields.SchemaRegistry, "get", lambda self, sid: f"schema:{sid}")
    monkeypatch.setattr(pipeline, "create_extraction_run", create)
    monkeypatch.setattr(pipeline, "load_run_schema", lambda rs, rid: "schema:s")  # what the job reads back
    monkeypatch.setattr(pipeline, "execute_extraction_run", rec.execute)
    monkeypatch.setattr("arp.retrieval.registry_factory.get_registry", lambda: None)
    out = build_steps(get_settings(), run_store)["extraction"](universe_run_id=universe_run, schema_id="s")
    assert [c.company_id for c in run_store.load_companies(out["run_id"])] == ["acme", "beta"] and out["run_id"]
    assert rec.executed == [out["run_id"]]


def test_universe_adapter_takes_best_exposure(run_store, monkeypatch, tmp_path):
    from types import SimpleNamespace as NS

    import arp.research.pipeline as research
    import arp.research.taxonomy_schema as ts
    import arp.universe as universe

    def match(cid, exposure, verdict):
        return NS(company_id=cid, name=cid, exposure_estimate=NS(value=exposure), verdict=NS(value=verdict))

    def fake_create(theme, companies, *a, **kw):
        return JobManager(run_store).create_run("theme", {}, len(companies), companies=companies).run_id

    rec = _Recorder(run_store)
    monkeypatch.setattr(ts, "released_run_schema", lambda *a: (NS(theme="t", taxonomy_id="tax", version=1), None))
    monkeypatch.setattr(universe, "load_company_universe", lambda src: [ACME, BETA])
    monkeypatch.setattr(research, "create_theme_run", fake_create)
    monkeypatch.setattr(research, "resume_theme_run", rec.execute)  # what the job runs for a theme run
    monkeypatch.setattr(research, "load_theme_run_matches", lambda rs, rid: [
        match("acme", "minor", "exclude"), match("acme", "significant", "include")])
    monkeypatch.setattr("arp.research.indirect_exposure.factory.resolve_indirect_exposure_model", lambda *a, **k: None)
    monkeypatch.setattr("arp.retrieval.registry_factory.get_registry", lambda: None)
    (tmp_path / "runs" / "_universes").mkdir(parents=True)  # a plan's source must be a saved universe
    (tmp_path / "runs" / "_universes" / "u.csv").write_text("company_id,name\n")
    monkeypatch.setenv("ARP_RUNS_DIR", str(tmp_path / "runs"))
    get_settings.cache_clear()
    out = build_steps(get_settings(), run_store)["universe_build"](taxonomy_id="tax", source="u.csv")
    by_id = {c["id"]: c for c in out["companies"]}
    assert by_id["acme"] == {"id": "acme", "name": "Acme", "exposure": "significant", "included": True}
    assert by_id["beta"]["exposure"] == "none" and by_id["beta"]["included"] is False


def test_background_adapter_start_finds_its_run_by_launch_key(run_store, universe_run, monkeypatch):  # AC-3 path
    import arp.discovery.pipeline as discovery

    rec = _Recorder(run_store)
    monkeypatch.setattr(discovery, "execute_discovery_run", rec.execute)
    step = build_steps(get_settings(), run_store)["document_discovery"]
    first = step.start("plan:p:v1:2:a1", universe_run_id=universe_run)
    assert run_store.load_manifest(first).params["launch_key"] == "plan:p:v1:2:a1"
    assert step.start("plan:p:v1:2:a1", universe_run_id=universe_run) == first
    assert step.start("plan:p:v1:2:a2", universe_run_id=universe_run) != first
    step.finish(first, universe_run_id=universe_run)
    step.finish(first, universe_run_id=universe_run)  # ended: attaching reads it, never runs it again
    assert rec.executed == [first]


def test_universe_source_stays_inside_the_universes_folder(tmp_path, monkeypatch):  # server-paths-upload-limits D1
    from arp.universe import universe_source_path

    saved = tmp_path / "runs" / "_universes" / "u.csv"
    saved.parent.mkdir(parents=True)
    saved.write_text("company_id,name\n")
    (tmp_path / "outside.csv").write_text("company_id,name\n")
    monkeypatch.chdir(tmp_path)  # a relative path is resolved against the working directory
    runs = tmp_path / "runs"
    assert universe_source_path(runs, "u.csv") == saved
    assert universe_source_path(runs, str(saved)) == saved
    assert universe_source_path(runs, "runs/_universes/u.csv") == saved
    for source in ("outside.csv", str(tmp_path / "outside.csv"), "../../outside.csv", "", "a\x00b"):
        assert universe_source_path(runs, source) is None, source


def test_report_gate_fails_the_plan_for_a_failed_or_deleted_report(run_store, monkeypatch):  # B2-C08
    from types import SimpleNamespace as NS

    import arp.storage.factories as factories
    from arp.schemas.reporting import ReportStatus

    manifest = {"m": NS(status=ReportStatus.RENDERING, error=None)}
    monkeypatch.setattr(factories, "get_reporting_store", lambda: NS(load_manifest=lambda _id: manifest["m"]))
    reviewed = build_reviewed(run_store)
    assert reviewed({"result_ref": "report:rep_1"}) is False  # still rendering: not done yet
    manifest["m"] = NS(status=ReportStatus.FAILED, error="no slides")
    with pytest.raises(RuntimeError, match="failed: no slides"):
        reviewed({"result_ref": "report:rep_1"})
    manifest["m"] = None
    with pytest.raises(RuntimeError, match="deleted"):
        reviewed({"result_ref": "report:rep_1"})
