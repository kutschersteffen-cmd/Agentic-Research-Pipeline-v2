"""/api/extraction/start hands each profile to that pipeline's own start endpoint."""

import asyncio
import json

import pytest
from fastapi import HTTPException

from arp.api.routers import extraction
from arp.config import Settings
from arp.db.runs import RunStore
from arp.extraction.steps import StepSettings
from arp.schemas.common import CompanyRef
from arp.schemas.datapoints import DataPointSchema
from tests.postgres_helpers import replace_results

SCHEMA = DataPointSchema.model_validate({"schema_id": "s", "name": "s", "fields": []})


def _fake(name, calls):
    def create(req, settings, run_store, principal):
        calls.append((name, req, {"settings": settings, "run_store": run_store, "principal": principal}))
        return f"{name}-{len(calls)}", req.companies

    return create


@pytest.fixture
def calls(monkeypatch):
    """The run is made by `_create_run` and queued by `_enqueue_run`: both are faked, and `calls` records the first."""
    calls: list = []
    monkeypatch.setattr(extraction, "_create_run", _fake("custom", calls))
    monkeypatch.setattr(extraction, "_enqueue_run", lambda *_a: None)
    return calls


def _start(run_store=None, settings=None, **body):
    req = extraction.StartRequest(companies=[CompanyRef(company_id="c1", name="Acme")], **body)
    return asyncio.run(
        extraction.start_extraction(
            req, settings=settings or Settings(), run_store=run_store or _Store()
        )
    )


class _Store:
    """Just enough RunStore for /start: somewhere to write the run's inputs and files."""

    def put_input(self, run_id, name, body):
        pass

    def run_dir(self, run_id):
        import tempfile
        from pathlib import Path

        return Path(tempfile.mkdtemp())


def test_each_profile_reaches_its_pipeline(calls, pg):
    assert _start(profile="custom", datapoint_schema=SCHEMA)["run_type"] == "extraction"
    started = _start(profile="transition_plan")
    assert started == {"run_id": "custom-2", "company_count": 1, "run_type": "extraction"}

    assert [c[0] for c in calls] == ["custom", "custom"]
    assert calls[0][1].datapoint_schema == SCHEMA
    assert calls[1][1].datapoint_schema.schema_id == "transition_plan_indicators" and calls[1][1].trial is False
    assert all([x.company_id for x in c[1].companies] == ["c1"] for c in calls)


def test_missing_profile_input_is_a_400(calls):
    with pytest.raises(HTTPException) as err:
        _start(profile="custom")
    assert err.value.status_code == 400
    assert calls == []


def test_step_settings_reach_the_pipeline_and_are_recorded(calls, tmp_path, pg):
    store = RunStore(pg, tmp_path)
    base = Settings(llm_model="model-a", hybrid_retrieval_enabled=True)
    started = _start(
        run_store=store,
        settings=base,
        profile="custom",
        datapoint_schema=SCHEMA,
        step_settings=StepSettings(llm_model="model-b", hybrid_retrieval_enabled=False),
    )
    used = calls[0][2]["settings"]
    assert used.llm_model == "model-b" and used.hybrid_retrieval_enabled is False
    assert used.llm_verifier_model == base.llm_verifier_model  # left out, kept
    recorded = StepSettings.model_validate(store.get_input(started["run_id"], "start_request")["step_settings"])
    assert recorded.llm_model == "model-b" and recorded.grounding_fuzzy_threshold == base.grounding_fuzzy_threshold


def test_the_saved_universe_a_run_read_is_recorded(calls, tmp_path, pg):
    store = RunStore(pg, tmp_path)
    universe = tmp_path / "u.json"
    universe.write_text(json.dumps([{"company_id": "c1", "name": "Acme"}]))
    started = _start(run_store=store, profile="custom", datapoint_schema=SCHEMA, universe_path=str(universe))
    assert store.get_input(started["run_id"], "inputs") == {"universe_path": str(universe)}
    without = _start(run_store=store, profile="custom", datapoint_schema=SCHEMA)  # companies passed directly: no saved universe to record
    assert store.get_input(without["run_id"], "inputs") is None


def test_step_settings_are_bounded():
    with pytest.raises(ValueError):
        StepSettings(grounding_fuzzy_threshold=0.2)


def _finished_run(store, calls, monkeypatch, **body):
    """A run started through /start, then marked finished."""
    from arp.job_runtime.job_manager import JobManager

    run_id = JobManager(store).create_run("extraction", {}, 2).run_id  # the fixture's fake returns a fixed run id; give it a real one

    def create(req, settings, run_store, principal):
        calls.append(("custom", req, {"settings": settings, "run_store": run_store, "principal": principal}))
        return run_id, req.companies

    monkeypatch.setattr(extraction, "_create_run", create)
    req = extraction.StartRequest(
        profile="custom", datapoint_schema=SCHEMA,
        companies=[CompanyRef(company_id="c1", name="Acme"), CompanyRef(company_id="c2", name="Beta")],
        step_settings=StepSettings(llm_model="model-b"), **body,
    )
    asyncio.run(extraction.start_extraction(req, settings=Settings(), run_store=store))
    JobManager(store).finish_run(run_id)
    return run_id


def _restart(store, run_id, **body):
    return asyncio.run(
        extraction.restart_run(run_id, extraction.RestartRequest(**body), settings=Settings(), run_store=store)
    )


def test_restart_from_a_step_reruns_one_company_with_fresh_steps(calls, tmp_path, monkeypatch, pg):
    store = RunStore(pg, tmp_path)
    run_id = _finished_run(store, calls, monkeypatch)
    replace_results(store, run_id, [{"company_id": "c1", "name": "Acme"}])
    companies = extraction.get_run_companies(run_id, run_store=store)["companies"]
    assert [(c["company_id"], c["status"]) for c in companies] == [("c1", "done"), ("c2", "waiting")]
    calls.clear()

    _restart(store, run_id, from_step="verify", company_ids=["c2"])
    (_, req, kwargs), = calls
    assert [c.company_id for c in req.companies] == ["c2"]
    assert kwargs["settings"].llm_model == "model-b"  # the run's own step settings carry over
    assert kwargs["settings"].llm_verifier_cache_refresh is True and kwargs["settings"].llm_cache_refresh is False
    restarted = json.loads((store.run_dir(run_id) / "restarted_from.json").read_text())
    assert restarted == {"run_id": run_id, "step": "verify", "company_count": 1}


def test_restart_refuses_a_running_run_or_an_unknown_step(calls, tmp_path, monkeypatch, pg):
    from arp.job_runtime.job_manager import JobManager

    store = RunStore(pg, tmp_path)
    run_id = _finished_run(store, calls, monkeypatch)
    with pytest.raises(HTTPException) as err:
        _restart(store, run_id, from_step="answer")  # unknown step
    assert err.value.status_code == 400
    running = JobManager(store).create_run("extraction", {}, 1).run_id
    with pytest.raises(HTTPException) as err:
        _restart(store, running, from_step="verify")
    assert err.value.status_code == 409


def test_restart_of_a_pre_gate_custom_run_runs_as_trial(calls, tmp_path, monkeypatch, pg):
    # A start_request saved before the release gate has no `trial`: that run was ungated,
    # so its restart runs as a trial rather than being refused for draft fields.
    from arp.job_runtime.job_manager import JobManager

    store = RunStore(pg, tmp_path)
    run_id = JobManager(store).create_run("extraction", {}, 1).run_id
    JobManager(store).finish_run(run_id)
    saved = {
        "profile": "custom",
        "datapoint_schema": {"schema_id": "s", "name": "s", "fields": []},
        "companies": [{"company_id": "c1", "name": "Acme"}],
    }
    store.put_input(run_id, "start_request", saved)
    _restart(store, run_id, from_step="extract")
    (_, req, _), = calls
    assert req.trial is True

    calls.clear()  # a saved request that says trial=false stays gated
    store.put_input(run_id, "start_request", {**saved, "trial": False})
    _restart(store, run_id, from_step="extract")
    (_, req, _), = calls
    assert req.trial is False


# --- transition_plan runs on the installed preset (spec 2026-10-21-retire-transition-plan-pipeline-design, section 1) ---

ACME = {"company_id": "c1", "name": "Acme"}


@pytest.fixture
def api(monkeypatch, tmp_path, pg):
    """The real /start route over the real registry; the run's job is queued and never worked."""
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse
    from fastapi.testclient import TestClient

    from arp.api.auth import Principal, current_user
    from arp.api.deps import get_run_store, settings_dep

    monkeypatch.setattr(extraction, "build_llm_client", lambda s: object())
    monkeypatch.setattr(extraction, "build_verifier_llm_client", lambda s: object())
    settings = Settings(anthropic_api_key="x", runs_dir=tmp_path / "runs")
    store = RunStore(pg, settings.runs_dir)
    app = FastAPI()
    app.include_router(extraction.router)

    @app.exception_handler(ValueError)  # as arp.api.main maps the release gate's refusal
    async def _ve(request, exc):
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    app.dependency_overrides[settings_dep] = lambda: settings
    app.dependency_overrides[get_run_store] = lambda: store
    app.dependency_overrides[current_user] = lambda: Principal(user_id="u", name="U", role="approver")
    client = TestClient(app)
    client.store, client.pg = store, pg
    return client


def _tp_start(api, **body):
    return api.post("/api/extraction/start", json={"profile": "transition_plan", "companies": [ACME], **body})


def _release_preset(pg, preset=None):
    from arp.db.fields import SchemaRegistry
    from arp.presets.transition_plan import build_transition_plan_schema

    reg = SchemaRegistry(pg)
    saved = reg.save(preset or build_transition_plan_schema())
    return reg.release(saved.schema_id, saved.version)


def test_transition_plan_starts_a_generic_extraction_run_on_the_preset(api):  # AC-1, AC-2, AC-30
    _release_preset(api.pg)
    r = _tp_start(api)
    assert r.status_code == 200, r.text
    assert r.json()["run_type"] == "extraction"
    params = api.store.load_manifest(r.json()["run_id"]).params
    assert params["schema_id"] == "transition_plan_indicators" and params["trial"] is False


def _main_preset():
    """The preset as `main` shipped it: before the contradiction rules."""
    import json
    from pathlib import Path

    from arp.schemas.datapoints import DataPointSchema, FieldDefinition

    fields = json.loads((Path(__file__).parent / "fixtures" / "transition_plan_preset_main.json").read_text())
    from arp.presets.transition_plan import build_transition_plan_schema

    built = build_transition_plan_schema()
    return DataPointSchema(schema_id=built.schema_id, name=built.name, fields=[FieldDefinition.model_validate(f) for f in fields])


def test_unreleased_preset_version_is_refused_unless_trial_then_released_starts(api):  # AC-3, AC-4, AC-31, AC-32
    _release_preset(api.pg, _main_preset())
    refused = _tp_start(api)
    assert refused.status_code == 400 and "is not released" in refused.text
    trial = _tp_start(api, trial=True)
    assert trial.status_code == 200
    assert api.store.load_manifest(trial.json()["run_id"]).params["trial"] is True

    from arp.db.fields import SchemaRegistry

    reg = SchemaRegistry(api.pg)
    reg.release("transition_plan_indicators", reg.get("transition_plan_indicators").version)
    ok = _tp_start(api)
    assert ok.status_code == 200, ok.text
    params = api.store.load_manifest(ok.json()["run_id"]).params
    schema_id, version = params["schema_version"].split(":v")
    field = {f.field_id: f for f in reg.get(schema_id, int(version)).fields}["tp_a_headline_2"]
    assert field.version == 3 and "tp_r_req_headline_2" in [r.rule_id for r in field.rules]


def test_transition_plan_pipeline_shape_equals_custom(api):  # AC-33
    tp = api.get("/api/extraction/pipeline", params={"profile": "transition_plan"})
    custom = api.get("/api/extraction/pipeline", params={"profile": "custom"})
    assert tp.status_code == 200
    assert tp.json() == custom.json()


def test_custom_profile_still_starts_on_its_own_schema(api):  # AC-47
    from arp.db.fields import SchemaRegistry
    from arp.schemas.datapoints import FieldDataType, FieldDefinition

    field = FieldDefinition(name="capex", description="Capex.", data_type=FieldDataType.NUMBER, extraction_instructions="Find it.", seed_keywords=["capex"])
    reg = SchemaRegistry(api.pg)
    saved = reg.save(DataPointSchema(name="S", fields=[field]))
    released = reg.release(saved.schema_id, saved.version)
    r = api.post("/api/extraction/start", json={"profile": "custom", "datapoint_schema": released.model_dump(mode="json"), "companies": [ACME]})
    assert r.status_code == 200, r.text
    assert r.json()["run_type"] == "extraction"
    assert api.store.load_manifest(r.json()["run_id"]).params["schema_id"] == released.schema_id


def test_starting_a_run_does_not_hold_the_event_loop(api, monkeypatch):
    """The first run after a start loads the model client for seconds: on the event loop every other request waits."""
    seen = []

    def create(*_args):
        with pytest.raises(RuntimeError):  # no loop runs in a worker thread
            asyncio.get_running_loop()
        seen.append(1)
        raise HTTPException(400, "enough")

    monkeypatch.setattr(extraction, "_create_run", create)
    _tp_start(api)
    assert seen == [1]


def test_a_preset_is_readable_without_saving_it(api):
    from arp.db.fields import SchemaRegistry

    r = api.get("/api/extraction/presets/transition_plan_indicators")
    assert r.status_code == 200, r.text
    assert len(r.json()["fields"]) == 72  # 64 questions + 8 helpers
    assert api.get("/api/extraction/presets/no_such_preset").status_code == 404
    assert SchemaRegistry(api.pg).list_index() == []


def test_restart_of_an_argus_run_keeps_its_kept_documents(calls, tmp_path, monkeypatch, pg):
    from arp.ingestion.registry import ONLY_DOCUMENTS
    from arp.job_runtime.job_manager import JobManager

    store = RunStore(pg, tmp_path)
    run_id = _finished_run(store, calls, monkeypatch)
    store.put_input(run_id, ONLY_DOCUMENTS, {"c1": ["k1"]})
    calls.clear()
    new_id = JobManager(store).create_run("extraction", {}, 1).run_id
    monkeypatch.setattr(extraction, "_create_run", lambda req, settings, run_store, principal: (new_id, req.companies))
    started = _restart(store, run_id, from_step="verify")
    # the kept files are stored with the new run before its job is queued, so its job reads only them
    assert started["run_id"] == new_id
    assert store.get_input(new_id, ONLY_DOCUMENTS) == {"c1": ["k1"]}
