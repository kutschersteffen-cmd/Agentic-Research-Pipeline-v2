"""Starts a run without a person, for a due schedule or an Argus project, from its `StartRequest`: the way
`POST /api/extraction/start` does (`arp.api.routers.extraction._dispatch`), but without the API, as the worker has no request."""

from __future__ import annotations

from arp.argus.start_request import StartRequest
from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.db.runs import RunStore
from arp.db.trace_models import ScheduledRun
from arp.extraction.steps import MODES, StepSettings
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import enqueue_new_run
from arp.llm.factory import batch_settings, build_llm_client, build_verifier_llm_client
from arp.platform.hooks import get_extraction_runner
from arp.presets.registry import install_preset
from arp.transition_data.presets.plan import SCHEMA_ID as TRANSITION_PLAN_SCHEMA_ID


def start_scheduled_run(req: StartRequest, schedule: ScheduledRun, settings: Settings, run_store: RunStore) -> str:
    return start_saved_request(req, (f"schedule:{schedule.schedule_id}", schedule.name), settings, run_store)


def start_saved_request(req: StartRequest, started_by: tuple[str, str], settings: Settings, run_store: RunStore) -> str:
    """Creates the run, writes what it was started with (so it can be restarted) and queues its job. The request was
    saved with its companies resolved (`universe_path` is None)."""
    if req.mode:
        settings = MODES[req.mode].apply(settings)
    if req.step_settings:
        settings = req.step_settings.apply(settings)
    settings = batch_settings(settings, req.batch)
    companies = req.companies or []
    schema = req.datapoint_schema
    if req.profile == "transition_plan":
        schema = install_preset(TRANSITION_PLAN_SCHEMA_ID, SchemaRegistry(settings.postgres_dsn))
    elif req.schema_ref is not None:
        schema = SchemaRegistry(settings.postgres_dsn).get(req.schema_ref.schema_id, req.schema_ref.version)
    if schema is None or not companies:
        raise ValueError("The saved request needs companies and a schema.")

    create_extraction_run, _ = get_extraction_runner()
    build_llm_client(settings), build_verifier_llm_client(settings)  # fail fast: no run is created without a model
    run_id = create_extraction_run(
        schema, companies, settings, run_store, trial=req.trial, already_registered=req.schema_ref is not None,
        extra_params={**(req.profile_params.manifest_params() if req.profile_params else {}), "outputs": req.outputs},
        run_rules=req.run_rules,
    )
    jobs = JobManager(run_store)
    jobs.set_started_by(run_id, *started_by)
    if settings.llm_batch:
        jobs.mark_batch(run_id)
    saved = req.model_copy(update={"step_settings": StepSettings.effective(settings)})
    run_store.put_input(run_id, "start_request", saved.model_dump(mode="json"))

    enqueue_new_run(run_store, run_id, settings)
    return run_id
