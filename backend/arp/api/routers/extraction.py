from __future__ import annotations

import asyncio
import json
import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import (
    Limit,
    Offset,
    get_document_content_store,
    get_llm_client,
    get_run_store,
    get_taxonomy_store,
    settings_dep,
)
from arp.api.routers.schema_drafts import named_schema_id, refuse_taken_id
from arp.api.saved_universe import load_saved_universe
from arp.argus.profiles import RunParams
from arp.argus.start_request import StartRequest
from arp.config import Settings
from arp.db.fields import SchemaRegistry, SchemaVersionConflict
from arp.db.runs import RunStore
from arp.db.trace_models import RUN_INPUT_NAMES
from arp.domains.argus.public import list_projects
from arp.domains.transition.public import RULEBOOK_SCHEMA_ID
from arp.extraction.pipeline import create_extraction_run
from arp.extraction.run_outputs import RunOutput, page_field
from arp.extraction.run_rules import RunRules
from arp.extraction.schema_builder import RuleSuggestions, draft_schema, suggest_rules
from arp.extraction.schema_drafts import field_prefix
from arp.extraction.steps import MODES, ExtractionProfile, StepSettings, pipeline_shape
from arp.job_runtime.batches import batch_runs, cancel_batch
from arp.job_runtime.job_manager import BATCH_SLOT, BatchSlot, JobManager
from arp.job_runtime.jobs import enqueue_new_run
from arp.job_runtime.review_queue import effective_decisions, item_states, public_decision, record_cosign
from arp.job_runtime.step_tally import step_counts
from arp.llm.factory import batch_settings, build_llm_client, build_verifier_llm_client
from arp.platform.hooks import get_preset_provider
from arp.presets.registry import PRESETS, SETUP_SCHEMAS, install_preset
from arp.research.ready_made import activity_schema, offered_groups
from arp.review.context import run_field_names, run_object_fields, similar_decisions, visible_history
from arp.review.decide import DecisionError, bulk_accept
from arp.review.items import get_item
from arp.runtime.extraction_kinds import kinds_overview, setup_group
from arp.runtime.schema_cards import schema_cards
from arp.schemas.common import CompanyRef, new_id
from arp.schemas.datapoints import DataPointSchema, FieldQuality, SchemaRef
from arp.schemas.review import BulkAcceptRequest
from arp.schemas.schema_template import TEMPLATE, TemplateEntry
from arp.storage.document_store import DocumentContentStore
from arp.storage.taxonomy_store import TaxonomyStore
from arp.transition_data.presets.capex import SCHEMA_ID as TRANSITION_CAPEX_SCHEMA_ID
from arp.transition_data.presets.delivery_kpis import SCHEMA_ID as TRANSITION_DELIVERY_KPIS_SCHEMA_ID
from arp.transition_data.presets.plan import SCHEMA_ID as TRANSITION_PLAN_SCHEMA_ID
from arp.transition_data.presets.plan_actions import SCHEMA_ID as TRANSITION_PLAN_ACTIONS_SCHEMA_ID

router = APIRouter(prefix="/api/extraction", tags=["extraction"])

RULEBOOK_READ_ONLY = "The rule book schema is read-only; change rule_book.json and sign it."


def refuse_rulebook_body(schema: DataPointSchema | None) -> None:
    if schema is not None and schema.schema_id == RULEBOOK_SCHEMA_ID:
        raise HTTPException(409, RULEBOOK_READ_ONLY)


@router.get("/schema-template", response_model=list[TemplateEntry])
def schema_template() -> tuple[TemplateEntry, ...]:
    """The one template every schema is filled by, in the order of its entries."""
    return TEMPLATE


class ReadyValue(BaseModel):
    key: str
    name: str
    meaning: str
    recommended: bool


class ReadyGroup(BaseModel):
    key: str
    name: str
    values: list[ReadyValue]


@router.get("/ready-made/activity", response_model=list[ReadyGroup])
def ready_made_values() -> list[ReadyGroup]:
    """The values about one activity a new schema can start with, in the groups of Theme Lab."""
    return [
        ReadyGroup(key=key, name=name, values=[ReadyValue(key=v.key, name=v.name, meaning=v.meaning, recommended=v.recommended) for v in values])
        for key, name, values in offered_groups()]


class ActivitySchemaRequest(BaseModel):
    name: str
    activity: str
    words: list[str]
    keys: list[str]


@router.post("/ready-made/activity", response_model=DataPointSchema)
def ready_made_schema(
    body: ActivitySchemaRequest, settings: Settings = Depends(settings_dep), _user: Principal = Depends(require_role("analyst")),
) -> DataPointSchema:
    """A schema with one field per chosen value. It is not registered: the page saves it as v1."""
    schema_id = named_schema_id(body.name)
    schema = activity_schema(schema_id, body.name.strip(), field_prefix(schema_id), body.activity, body.words, body.keys)
    refuse_taken_id(settings, schema_id)
    return schema


class DraftSchemaRequest(BaseModel):
    criteria_text: str


@router.post("/schemas/draft", response_model=DataPointSchema)
async def draft_schema_endpoint(req: DraftSchemaRequest) -> DataPointSchema:
    """Drafts a DataPointSchema from a plain-language ask (e.g. "green
    capex"). The user reviews/edits fields, instructions, and keywords
    before any run uses this schema; a schema can also be built entirely by
    hand and posted straight to /runs, bypassing this endpoint."""
    llm = get_llm_client()
    schema, _usage = await draft_schema(req.criteria_text, llm)
    return schema


@router.post("/schemas/suggest-rules", response_model=RuleSuggestions)
async def suggest_rules_endpoint(schema: DataPointSchema) -> RuleSuggestions:
    """Proposes rules and the helper fields they need for a drafted schema. Saves nothing: the user
    accepts, edits or drops each suggestion in the UI."""
    llm = get_llm_client()
    suggestions, _usage = await suggest_rules(schema, llm)
    return suggestions


def _registry_for(settings: Settings = Depends(settings_dep)) -> SchemaRegistry:
    return SchemaRegistry(settings.postgres_dsn)


@router.post("/schemas", response_model=DataPointSchema)
def register_schema(
    schema: DataPointSchema, registry: SchemaRegistry = Depends(_registry_for),
    principal: Principal = Depends(require_role("analyst")),
    base_version: Annotated[int | None, Query(ge=0, description="The version the content was made from; 0 for a new schema, which must not exist yet.")] = None,
) -> DataPointSchema:
    refuse_rulebook_body(schema)
    try:
        return registry.save(schema, base_version=base_version)
    except SchemaVersionConflict as exc:
        raise HTTPException(409, str(exc)) from exc


_WORKSPACES = ("Argus", "R&D Lab", "Transition")
_TRANSITION_SCHEMAS = {
    RULEBOOK_SCHEMA_ID, TRANSITION_PLAN_SCHEMA_ID, TRANSITION_CAPEX_SCHEMA_ID,
    TRANSITION_PLAN_ACTIONS_SCHEMA_ID, TRANSITION_DELIVERY_KPIS_SCHEMA_ID,
}
_TAXONOMY_SCHEMA_ID = re.compile(r"sch_(.+)_v(\d+)")


def _workspace(schema_id: str, store: TaxonomyStore) -> str:
    if schema_id in _TRANSITION_SCHEMAS:
        return "Transition"
    generated = _TAXONOMY_SCHEMA_ID.fullmatch(schema_id)
    return "R&D Lab" if generated and store.get(generated[1], int(generated[2])) is not None else "Argus"


def _of_theme(schema_id: str, store: TaxonomyStore) -> bool:
    return _workspace(schema_id, store) == "R&D Lab"


class SchemaListRow(BaseModel):
    schema_id: str
    version: int
    name: str
    description: str
    release_flag: bool
    saved_at: str
    field_count: int
    setup: Literal["standard", "own"] | None


@router.get("/schemas", response_model=list[SchemaListRow])
def list_schemas(registry: SchemaRegistry = Depends(_registry_for), store: TaxonomyStore = Depends(get_taxonomy_store)) -> list[dict]:
    """Every stored version. `setup` is the group Argus Setup offers the schema in, null where it does not; the standard ones come first, in their order."""
    rows = registry.list_index()
    copies = tuple(f"{p.project_id}__" for p in list_projects())
    groups = {i: None if i.startswith(copies) else setup_group(i, lambda s: _of_theme(s, store)) for i in {r["schema_id"] for r in rows}}
    place = {schema_id: n for n, schema_id in enumerate(SETUP_SCHEMAS)}
    return sorted(({**r, "setup": groups[r["schema_id"]]} for r in rows), key=lambda r: place.get(r["schema_id"], len(place)))


class SchemaOverviewRow(BaseModel):
    schema_id: str
    name: str
    workspace: Literal["Argus", "R&D Lab", "Transition"]
    latest_version: int
    latest_released_version: int | None
    state: Literal["draft", "released", "read-only"]
    field_count: int
    field_names: list[str]
    read_only: bool


@router.get("/schemas/overview", response_model=list[SchemaOverviewRow])
def schemas_overview(registry: SchemaRegistry = Depends(_registry_for), store: TaxonomyStore = Depends(get_taxonomy_store)) -> list[dict]:
    """One row per schema id for the lists of schemas: workspace, latest and latest released version, state, field names."""
    rows = []
    for row in registry.overview():
        read_only = row["schema_id"] == RULEBOOK_SCHEMA_ID
        state = "read-only" if read_only else "draft" if row["latest_released_version"] != row["latest_version"] else "released"
        rows.append({**row, "workspace": _workspace(row["schema_id"], store), "state": state, "read_only": read_only})
    return sorted(rows, key=lambda r: (_WORKSPACES.index(r["workspace"]), r["name"].casefold(), r["schema_id"]))


class ExtractionKindRow(BaseModel):
    kind: str
    schema_id: str | None
    schema_name: str | None
    owner: str
    version: int | None
    fields: int | None
    open_entries: int | None
    template_complete: bool | None


@router.get("/kinds", response_model=list[ExtractionKindRow])
def extraction_kinds(registry: SchemaRegistry = Depends(_registry_for)) -> list[dict]:
    """Every kind of extraction with the schema it reads, its latest released version and the entries of the template it still misses."""
    return kinds_overview(registry)


class SchemaCardRow(BaseModel):
    id: str
    kind: str | None
    schema_id: str | None
    name: str
    group: Literal["standard", "domain", "research", "rulebook", "own"]
    version: int | None
    released: bool | None
    fields: int | None
    numbers: int | None
    groups: int | None
    level_1: int | None
    level_2: int | None
    level_3: int | None
    with_gaps: int | None


@router.get("/schema-cards", response_model=list[SchemaCardRow])
def schema_card_rows(registry: SchemaRegistry = Depends(_registry_for), store: TaxonomyStore = Depends(get_taxonomy_store)) -> list[dict]:
    """Every schema as a card of the schema crate: its group, its size and how many fields each level of the check rules covers."""
    return schema_cards(registry, lambda schema_id: _of_theme(schema_id, store))


@router.get("/schemas/{schema_id}", response_model=DataPointSchema)
def get_schema(schema_id: str, version: int | None = None, registry: SchemaRegistry = Depends(_registry_for)) -> DataPointSchema:
    try:
        return registry.get(schema_id, version)
    except KeyError:
        raise HTTPException(404, "Schema not found") from None


def _published() -> dict[str, DataPointSchema]:
    """Presets published from Transition Intel (the provider `wire()` registers), by schema id, bundled ids left out."""
    provider = get_preset_provider()
    return {sch.schema_id: sch for sch in (provider() if provider else []) if sch.schema_id not in PRESETS}


def _preset(preset_id: str) -> DataPointSchema:
    if preset_id in PRESETS:
        return PRESETS[preset_id]()
    if (published := _published().get(preset_id)) is not None:
        return published
    raise HTTPException(404, "Preset not found")


@router.get("/presets/{preset_id}", response_model=DataPointSchema)
def get_preset(preset_id: str) -> DataPointSchema:
    """The preset's schema as the code builds it now (or as published); nothing is saved."""
    return _preset(preset_id)


@router.post("/presets/{preset_id}/install")
def install_preset_endpoint(
    preset_id: str, registry: SchemaRegistry = Depends(_registry_for),
    principal: Principal = Depends(require_role("analyst")),
) -> dict:
    saved = install_preset(preset_id, registry) if preset_id in PRESETS else registry.save(_preset(preset_id))
    return {"schema_id": saved.schema_id, "version": saved.version}


class ReleaseRequest(BaseModel):
    expected: DataPointSchema | None = Field(default=None, description="The version as the page shows it; 409 when other content is stored.")


@router.post("/schemas/{schema_id}/versions/{version}/release", response_model=DataPointSchema)
def release_schema(
    schema_id: str, version: int, body: ReleaseRequest | None = None, registry: SchemaRegistry = Depends(_registry_for),
    principal: Principal = Depends(require_role("approver")),
) -> DataPointSchema:
    try:
        return registry.release(schema_id, version, released_by=principal.user_id, expected=body and body.expected, filled=True)
    except KeyError:
        raise HTTPException(404, "Schema not found") from None
    except SchemaVersionConflict as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/fields/{field_id}/versions/{version}/first-audit", response_model=FieldQuality)
def first_audit(
    field_id: str, version: int, registry: SchemaRegistry = Depends(_registry_for),
    principal: Principal = Depends(require_role("approver")),
) -> FieldQuality:
    try:
        return registry.record_first_audit(field_id, version, audited_by=principal.user_id)
    except KeyError:
        raise HTTPException(404, "Field version not found") from None


class RunRequest(BaseModel):
    batch: bool = Field(default=False, description="Run through the Message Batches API: 50% cheaper, slower.")
    datapoint_schema: DataPointSchema | None = None
    schema_ref: SchemaRef | None = None
    trial: bool = Field(default=False, description="Allow a schema with draft fields; the run is marked as a trial.")
    companies: list[CompanyRef] | None = None
    universe_path: str | None = None
    profile_params: RunParams | None = Field(default=None, description="Argus: the settings profile the run was started with.")
    run_rules: RunRules | None = Field(default=None, description="Argus: rules this run uses instead of the schema's own.")
    outputs: list[RunOutput] = Field(
        default=["database"], description="What the run writes: facts to the database, an Excel file, a CSV file.",
    )


def _create_run(req: RunRequest, settings: Settings, run_store: RunStore, principal: Principal) -> tuple[str, list[CompanyRef]]:
    """Validates the request and creates the run (not started: the caller enqueues its job, last)."""
    settings = batch_settings(settings, req.batch)
    companies = req.companies or (load_saved_universe(req.universe_path, settings) if req.universe_path else None)
    if not companies:
        raise HTTPException(400, "Provide either `companies` or `universe_path`.")

    schema = req.datapoint_schema
    refuse_rulebook_body(schema)
    if req.schema_ref is not None:
        if schema is not None:
            raise HTTPException(400, "Provide one of datapoint_schema or schema_ref.")
        try:
            schema = _registry_for(settings).get(req.schema_ref.schema_id, req.schema_ref.version)
        except KeyError:
            raise HTTPException(404, "Schema version not found.") from None
    if schema is None:
        raise HTTPException(400, "Provide one of datapoint_schema or schema_ref.")

    params = req.profile_params.manifest_params() if req.profile_params else {}
    params["outputs"] = req.outputs
    build_llm_client(settings), build_verifier_llm_client(settings)  # fail fast: a missing key answers 503 before any run exists
    try:
        run_id = create_extraction_run(schema, companies, settings, run_store, trial=req.trial,
                                       already_registered=req.schema_ref is not None, extra_params=params, run_rules=req.run_rules)
    except SchemaVersionConflict as exc:
        raise HTTPException(409, str(exc)) from None
    JobManager(run_store).set_started_by(run_id, principal.user_id, principal.name)
    return run_id, companies


def _enqueue_run(run_store: RunStore, run_id: str, settings: Settings) -> None:
    """The run's job; if it cannot be queued the run is finished failed."""
    enqueue_new_run(run_store, run_id, settings)


@router.post("/runs")
def start_extraction_run(
    req: RunRequest,
    settings: Settings = Depends(settings_dep),
    run_store: RunStore = Depends(get_run_store),
    principal: Principal = Depends(current_user),
) -> dict:
    run_id, companies = _create_run(req, settings, run_store, principal)
    _enqueue_run(run_store, run_id, batch_settings(settings, req.batch))
    return {"run_id": run_id, "company_count": len(companies)}


@router.post("/start")
async def start_extraction(
    req: StartRequest,
    settings: Settings = Depends(settings_dep),
    run_store: RunStore = Depends(get_run_store),
    principal: Principal = Depends(current_user),
) -> dict:
    """The single entry point for the extraction pipelines: custom schema,
    financials, TNFD and transition plan, over a batch or a single company.
    It hands the request to that pipeline's own start endpoint, which stays
    available for existing callers. Returns `run_type` so a caller knows
    which results to read."""
    return await start_with_files(req, settings, run_store, principal)


async def start_with_files(req: StartRequest, settings: Settings, run_store: RunStore, principal: Principal,
                           files: dict[str, str] | None = None) -> dict:
    """`start_extraction`, and `files` (name -> text) written into the run's folder before its job is queued."""
    if req.mode:
        settings = MODES[req.mode].apply(settings)
    if req.step_settings:
        settings = req.step_settings.apply(settings)
    return await _dispatch(req, settings, run_store, principal, files)


class BatchStartRequest(StartRequest):
    batch_size: int = Field(default=50, ge=1, le=500, description="Companies per sub-run.")


@router.post("/batches")
async def start_extraction_batch(
    req: BatchStartRequest,
    settings: Settings = Depends(settings_dep),
    run_store: RunStore = Depends(get_run_store),
    principal: Principal = Depends(current_user),
) -> dict:
    """Splits one start request into sub-runs of at most `batch_size` companies, in request order. All are
    created and queued now (`pending`); they run one after another, each started when the one before has ended."""
    if req.mode:
        settings = MODES[req.mode].apply(settings)
    if req.step_settings:
        settings = req.step_settings.apply(settings)
    companies = req.companies or (load_saved_universe(req.universe_path, settings) if req.universe_path else None)
    if not companies:
        raise HTTPException(400, "Provide either `companies` or `universe_path`.")
    batch_id = new_id("bat")
    run_ids: list[str] = []
    try:
        for index, start in enumerate(range(0, len(companies), req.batch_size)):
            token = BATCH_SLOT.set(BatchSlot(batch_id, index, req.batch_size))
            try:
                sub = req.model_copy(update={"companies": companies[start:start + req.batch_size]})
                run_ids.append((await _dispatch(sub, settings, run_store, principal))["run_id"])
            finally:
                BATCH_SLOT.reset(token)
    except Exception:
        cancel_batch(run_store, batch_id)  # no half-made batch is left waiting
        raise
    return {"batch_id": batch_id, "run_ids": run_ids}


@router.post("/batches/{batch_id}/cancel")
def cancel_extraction_batch(batch_id: str, run_store: RunStore = Depends(get_run_store)) -> dict:
    """Cancels the running sub-run (as `/runs/{id}/cancel`) and every pending one."""
    if not batch_runs(run_store, batch_id):
        raise HTTPException(404, "Batch not found")
    return cancel_batch(run_store, batch_id)


def _write_run_files(run_store: RunStore, run_id: str, req: StartRequest, companies: list[CompanyRef], settings: Settings,
                     files: dict[str, str | dict] | None) -> None:
    # What it was started with, companies resolved, so it can be restarted (the step settings it used, overrides or
    # not, are stored when the run is created). `files`: an input name (`only_documents`) or a file for the run's folder.
    saved = req.model_copy(update={"companies": companies, "universe_path": None, "step_settings": StepSettings.effective(settings)})
    run_store.put_input(run_id, "start_request", saved.model_dump(mode="json"))
    if req.universe_path:  # the saved universe it read: the output catalog's "used by" link
        run_store.put_input(run_id, "inputs", {"universe_path": req.universe_path})
    for name, text in (files or {}).items():  # text: a file's text, or the body of a run input
        if name in RUN_INPUT_NAMES:
            run_store.put_input(run_id, name, text)
        else:
            (run_store.run_dir(run_id) / name).write_text(text)


async def _dispatch(req: StartRequest, settings: Settings, run_store: RunStore, principal, files: dict[str, str] | None = None) -> dict:
    """In a thread, because the first run after a start loads the model client, seconds of work. All of it, so that a
    request cancelled meanwhile leaves no run without a job."""
    return await asyncio.to_thread(_create_and_enqueue, req, settings, run_store, principal, files)


def _create_and_enqueue(req: StartRequest, settings: Settings, run_store: RunStore, principal, files: dict[str, str] | None) -> dict:
    companies = req.companies or (load_saved_universe(req.universe_path, settings) if req.universe_path else None)
    if not companies:
        raise HTTPException(400, "Provide either `companies` or `universe_path`.")
    schema = req.datapoint_schema
    if req.profile == "transition_plan":  # the preset, installed (a no-op when saved) and run like a custom schema
        if req.schema_ref is not None:
            raise HTTPException(400, "schema_ref is for the custom profile.")
        schema = install_preset(TRANSITION_PLAN_SCHEMA_ID, _registry_for(settings))
    elif schema is None and req.schema_ref is None:
        raise HTTPException(400, "The custom profile needs `datapoint_schema`.")
    run_id, companies = _create_run(
        RunRequest(datapoint_schema=schema, schema_ref=req.schema_ref, trial=req.trial, profile_params=req.profile_params,
                   run_rules=req.run_rules, outputs=req.outputs, companies=companies, batch=req.batch),
        settings, run_store, principal)
    try:  # what the handler reads goes in before the job: if a file cannot be written no job will ever end the run
        _write_run_files(run_store, run_id, req, companies, settings, files)
    except Exception as exc:
        JobManager(run_store).finish_run(run_id, error=f"Could not start the run: {exc}")
        raise
    _enqueue_run(run_store, run_id, batch_settings(settings, req.batch))
    return {"run_id": run_id, "company_count": len(companies), "run_type": "extraction"}


@router.get("/pipeline")
def get_pipeline(profile: ExtractionProfile, settings: Settings = Depends(settings_dep)) -> dict:
    """The profile's steps for the node editor: nodes, edges, the settings
    each node exposes, and the app's current values for them."""
    return pipeline_shape(profile, settings)


def _manifest_or_404(run_store: RunStore, run_id: str):
    manifest = run_store.load_manifest(run_id)
    if manifest is None:
        raise HTTPException(404, "Run not found")
    return manifest


def _saved(run_store: RunStore, run_id: str, name: str) -> str | None:
    """A file `restart_run` wrote into the run's folder, or None."""
    path = run_store.run_dir(run_id) / name
    return path.read_text() if path.exists() else None


@router.get("/runs/{run_id}/steps")
def get_run_steps(run_id: str, company_id: str | None = None, run_store: RunStore = Depends(get_run_store)) -> dict:
    """How many items went through each step and the seconds they spent
    there, for the run or one company, live while the run executes; the
    step settings it was started with (null for runs started before the
    node editor, or not through /start); and the run it restarted, if any."""
    _manifest_or_404(run_store, run_id)
    view, live = step_counts(run_store, run_id, company_id)
    settings = run_store.get_input(run_id, "step_settings")
    restarted = _saved(run_store, run_id, "restarted_from.json")
    return {
        **view,
        "live": live,
        "settings": StepSettings.model_construct(**settings) if settings else None,  # as stored: today's rules are for new runs
        "restarted_from": json.loads(restarted) if restarted else None,
    }


@router.get("/runs/{run_id}/companies")
def get_run_companies(run_id: str, run_store: RunStore = Depends(get_run_store)) -> dict:
    """Every company in the run with where it stands: done, failed, in
    review (a step before extraction stopped it, with an error report in
    the review queue), or still waiting (queued or in flight)."""
    _manifest_or_404(run_store, run_id)
    return {"companies": run_companies(run_store, run_id, run_store.read_results(run_id), run_store.read_errors(run_id))}


def run_companies(run_store: RunStore, run_id: str, results: list[dict], errors: list[dict]) -> list[dict]:
    """`get_run_companies`' rows from results and errors the caller already read."""
    saved = run_store.get_input(run_id, "start_request")
    done = {r.get("company_id") for r in results}
    review = {r.get("key") for r in errors if r.get("review")} - done
    failed = {r.get("key") for r in errors} - done - review
    if saved:
        companies = [CompanyRef.model_validate(c) for c in saved.get("companies") or []]
        # entity_id: the central id the company was matched to, so its company link opens that record
        rows = [{"company_id": c.company_id, "name": c.name, "entity_id": str(c.entity_id) if c.entity_id else None} for c in companies]
    else:  # a run started before /start saved its companies: only those with an outcome
        rows = [{"company_id": r.get("company_id"), "name": r.get("name")} for r in results]
        rows += [{"company_id": k, "name": k} for k in failed | review]
    for row in rows:
        cid = row["company_id"]
        row["status"] = "done" if cid in done else "review" if cid in review else "failed" if cid in failed else "waiting"
    return rows


SLIM_FIELD_KEYS = (
    "field_id", "field_name", "value", "value_state", "unit", "period_start", "period_end", "confidence", "grounded",
    "conflicting_sources", "route", "corrections", "review_status",
    "canonical_unit", "scale_applied", "fx_rate",  # the currency of an amount whose unit names none ("In millions")
    "not_found_reason",
)  # what a list of values shows; a field's checks, alternatives, notes and all but one citation are left out
SLIM_OBJECT_KEYS = ("object_type", "object_name", "basis")  # of a fact about an object: what tells it from the field's other rows
SLIM_CITATION_KEYS = ("doc_id", "page", "grounded")  # the kept citation says where the value stands, not its quote (hundreds of kB over a page)


def _slim(row: dict, decided: dict[str, dict], queued: dict[str, dict]) -> dict:
    """The row with each field as the reviewers left it (`page_field`), cut to `SLIM_FIELD_KEYS` and its best citation
    (the first grounded one, else the first)."""
    fields = []
    for f in row["fields"]:
        cites = f.get("citations", [])
        f = page_field(row, f, decided, queued)
        best = [c for c in cites if c.get("grounded")][:1] or cites[:1]
        keys = SLIM_FIELD_KEYS + SLIM_OBJECT_KEYS if f.get("object_type") else SLIM_FIELD_KEYS
        fields.append({k: f[k] for k in keys if k in f} | {"citations": [{k: c[k] for k in SLIM_CITATION_KEYS if k in c} for c in best]})
    return row | {"fields": fields}


@router.get("/runs/{run_id}/results")
def get_extraction_results(
    run_id: str, offset: Offset = 0, limit: Limit = 200, slim: bool = False, needs_review: bool = False, missing: bool = False,
    company_id: Annotated[list[str] | None, Query()] = None, run_store: RunStore = Depends(get_run_store),
) -> dict:
    """One page of the run's results, cut in SQL. `slim`: each field without its checks and all but its best citation
    (a page is then a small part of the stored rows; the value's own panel reads its full row); `needs_review`, `missing` (a field holds no value) and
    `company_id` (repeatable) narrow the rows, and `total` counts the rows that match. A slim field carries the reviewed value
    and its `review_status`, as an export gives them."""
    total, rows = run_store.read_results_page(run_id, offset, limit, needs_review=needs_review, missing=missing, company_ids=company_id)
    names = run_field_names(run_store, run_id)
    for r in rows:
        for f in r.get("fields", []):
            f.setdefault("corrections", [])  # rows stored before auto-corrections
        if names:
            r["field_names"] = names  # a planned_move correction names a field the row may not hold
    if not slim:
        return {"total": total, "results": rows}
    decided = effective_decisions(run_store, run_id)
    queued = {r["item_key"]: r for r in run_store.read_review_queue(run_id) if r.get("item_key")}
    return {"total": total, "results": [_slim(r, decided, queued) if isinstance(r.get("fields"), list) else r for r in rows]}


@router.get("/runs/{run_id}/results/summary")
def get_extraction_results_summary(run_id: str, run_store: RunStore = Depends(get_run_store)) -> dict:
    """How many companies the run has results for and, per field, how many of them hold a value: counted in SQL, so
    a run page needs no result rows to show its totals. `field_names` is the run's schema ({field_id: name}), known before
    the first row is stored; `object_fields` ({field_id: {type, dated}}), only for a schema with object types, those of
    them that have one value per object."""
    _manifest_or_404(run_store, run_id)
    summary = run_store.results_summary(run_id) | {"field_names": run_field_names(run_store, run_id)}
    object_fields = run_object_fields(run_store, run_id)
    return summary | {"object_fields": object_fields} if object_fields else summary


@router.get("/runs/{run_id}/review-decisions")
def get_extraction_review_decisions(
    run_id: str, run_store: RunStore = Depends(get_run_store), principal: Principal = Depends(current_user),
) -> dict:
    """Public effective decision per final item_key, plus every decided key's state -- one call
    so the results table can show every field's review status without a request per field."""
    effective = effective_decisions(run_store, run_id)
    return {
        "decisions": {k: public_decision(d, principal) for k, d in effective.items()},
        "states": {k: {"state": s.state, "escalated": s.escalated}
                   for k, s in item_states(run_store, run_id).items()},
    }


@router.get("/runs/{run_id}/review-history")
def get_extraction_review_history(
    run_id: str, item_key: str, run_store: RunStore = Depends(get_run_store), principal: Principal = Depends(current_user),
) -> dict:
    item = get_item(run_store, run_id, item_key, principal)
    high_risk = item is not None and item.high_risk
    return {"item_key": item_key, "history": visible_history(run_store, run_id, item_key, principal, high_risk=high_risk)}


@router.get("/items/{item_key}/similar")
def get_similar_decisions(
    item_key: str, run_id: str, run_store: RunStore = Depends(get_run_store), principal: Principal = Depends(current_user),
) -> dict:
    items = similar_decisions(run_store, run_id=run_id, item_key=item_key)
    if items is None:
        raise HTTPException(404, "Run or item not found")
    return {"items": items}


@router.post("/items/bulk-accept", dependencies=[Depends(require_role("analyst"))])
def bulk_accept_items(
    req: BulkAcceptRequest, run_store: RunStore = Depends(get_run_store), principal: Principal = Depends(current_user),
    settings: Settings = Depends(settings_dep), content_store: DocumentContentStore = Depends(get_document_content_store),
) -> dict:
    try:
        return bulk_accept(run_store, req, principal, settings=settings, content_store=content_store)
    except DecisionError as exc:
        raise HTTPException(exc.status, exc.message) from None


class CosignRequest(BaseModel):
    item_key: str


@router.post("/runs/{run_id}/cosign")
def cosign_extraction_review(
    run_id: str, req: CosignRequest, run_store: RunStore = Depends(get_run_store),
    principal: Principal = Depends(require_role("approver")),
) -> dict:
    try:
        record_cosign(run_store, run_id, req.item_key, principal)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    return {"ok": True}
