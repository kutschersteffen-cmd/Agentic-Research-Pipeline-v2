"""Argus projects (spec argus-projects): the four first projects and those people add, on the standard Argus process, each with its own schema copy."""

from __future__ import annotations

import asyncio
import logging
import uuid
from pathlib import Path

from anyio import from_thread
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import Response

from arp.api import data_hub_datasets
from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import get_document_content_store, get_flow_store, get_run_store, settings_dep
from arp.api.routers.documents import upload_document
from arp.api.routers.extraction import start_extraction
from arp.argus.flows import ArgusFlow, FlowSettings, FlowStore, SchemaChoice
from arp.argus.profiles import ProfileStore
from arp.argus.start_request import StartRequest
from arp.config import Settings
from arp.core.errors import ClientInputError
from arp.db.runs import RunStore
from arp.db.session import require_dsn, transaction
from arp.domains.argus.companies import register_refs
from arp.domains.argus.projects import (
    addons,
    bonds,
    calibration,
    datasets,
    final_check,
    findings,
    measure,
    new_field,
    readiness,
    reviewed,
    rules,
    run_companies,
    runs,
    schema_compare,
    setup,
    store,
    theme_views,
    themes,
    tries,
)
from arp.domains.argus.projects import results as project_results
from arp.domains.argus.projects.documents import StoredDocument, register_upload
from arp.domains.argus.projects.model import Name, NewProject, Project, ProjectPatch, ReviewRules, SetupPatch
from arp.domains.argus.projects.schema_copy import copy_schema
from arp.schemas.common import CompanyRef, DocType
from arp.schemas.datapoints import SchemaRef
from arp.storage.document_store import DocumentContentStore

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/argus/projects", tags=["argus"])


class ProjectList(BaseModel):
    projects: list[project_results.ProjectSummary]


class DataHubState(BaseModel):
    state_name: str


class HandedOverDataset(datasets.Dataset):
    data_hub: DataHubState | None = None  # the new data state that took it in; None when the Data Hub refused it


class CopySchema(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_: SchemaRef = Field(alias="from")


@router.get("", dependencies=[Depends(current_user)])
async def list_projects(
    run_store: RunStore = Depends(get_run_store), flows: FlowStore = Depends(get_flow_store),
    principal: Principal = Depends(current_user),
) -> ProjectList:
    def build() -> ProjectList:
        return ProjectList(projects=[project_results.summary(p, run_store, flows, principal) for p in store.list_projects()])

    return await asyncio.to_thread(build)


@router.post("", status_code=201)
async def create_project(body: NewProject, principal: Principal = Depends(require_role("analyst"))) -> Project:
    return await asyncio.to_thread(store.create_project, body.name, principal.user_id)


@router.get("/{project_id}", dependencies=[Depends(current_user)])
async def get_project(project_id: str) -> Project:
    return await asyncio.to_thread(store.get_project, project_id)


@router.patch("/{project_id}")
async def patch_project(
    project_id: str, patch: ProjectPatch, principal: Principal = Depends(require_role("analyst")),
) -> Project:
    return await asyncio.to_thread(lambda: store.update_project(project_id, principal.user_id, patch=patch))


@router.put("/{project_id}/setup")
async def save_setup(project_id: str, patch: SetupPatch, principal: Principal = Depends(require_role("analyst"))) -> Project:
    """Changes the given keys of the project's setup; the companies of its sources become its companies."""
    return await asyncio.to_thread(setup.save_setup, project_id, patch, principal.user_id)


@router.post("/{project_id}/setup/preview", dependencies=[Depends(require_role("analyst"))])
async def preview_setup(project_id: str, body: setup.SourceList) -> setup.SetupPreview:
    """How many companies these sources would bring; nothing is stored."""
    return await asyncio.to_thread(setup.preview, project_id, body.sources)


@router.post("/{project_id}/setup/resolve", dependencies=[Depends(require_role("analyst"))])
async def resolve_company_file(
    project_id: str, file: UploadFile = File(...), settings: Settings = Depends(settings_dep),
) -> setup.ResolvedCompanies:
    """The registered companies a CSV or text file names; nothing is stored."""
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, f"File is larger than the {settings.max_upload_bytes // 1_000_000} MB upload limit.")
    return await asyncio.to_thread(setup.resolve_file, project_id, file.filename or "", data)


@router.get("/{project_id}/themes")
async def list_themes(
    project_id: str, run_store: RunStore = Depends(get_run_store), principal: Principal = Depends(current_user),
) -> theme_views.ProjectThemes:
    """The themes Theme Lab sent to the project, taken or not, with their companies as they were rated."""
    return await asyncio.to_thread(lambda: theme_views.project_themes(store.get_project(project_id), run_store, principal))


@router.post("/{project_id}/themes/{theme_id}/take")
async def take_theme(project_id: str, theme_id: str, principal: Principal = Depends(require_role("analyst"))) -> Project:
    """The theme's companies and schema join the project; every other version of the theme leaves."""
    return await asyncio.to_thread(themes.take_theme, project_id, theme_id, principal.user_id)


@router.post("/{project_id}/themes/{theme_id}/drop")
async def drop_theme(project_id: str, theme_id: str, principal: Principal = Depends(require_role("analyst"))) -> Project:
    """Removes a theme that waits; the version taken before stays."""
    return await asyncio.to_thread(themes.drop_theme, project_id, theme_id, principal.user_id)


@router.post("/{project_id}/documents", status_code=201)
async def upload_project_document(
    project_id: str, company_id: str = Form(...), doc_type: DocType = Form(...), file: UploadFile = File(...),
    settings: Settings = Depends(settings_dep), content: DocumentContentStore = Depends(get_document_content_store),
    _: Principal = Depends(require_role("analyst")),
) -> StoredDocument:
    """Stores a report of one of the project's companies and registers it, so the next run plan counts it."""
    project = await asyncio.to_thread(store.get_project, project_id)
    if company_id not in project.universe:
        raise store.Invalid("Not in the project's companies.")
    stored = await upload_document(company_id, doc_type, file, settings)
    return await asyncio.to_thread(register_upload, company_id, doc_type, Path(stored["path"]), content)


@router.get("/{project_id}/bonds", dependencies=[Depends(current_user)])
async def get_bonds(project_id: str) -> bonds.Bonds:
    """The bonds the project follows, what is held of them, and whether their issuer's report is overdue."""
    return await asyncio.to_thread(lambda: bonds.project_bonds(store.get_project(project_id)))


@router.get("/{project_id}/bonds/on-offer", dependencies=[Depends(current_user)])
async def get_bonds_on_offer(project_id: str) -> bonds.BondsOnOffer:
    """Every corporate and government bond a portfolio holds now, to pick from."""
    await asyncio.to_thread(store.get_project, project_id)  # 404 for an unknown project
    return await asyncio.to_thread(bonds.bonds_on_offer)


@router.put("/{project_id}/bonds/{security_id}/accepted")
async def accept_missing_report(
    project_id: str, security_id: str, body: bonds.AcceptedYear, principal: Principal = Depends(require_role("analyst")),
) -> Project:
    """Accepts that no report comes for this fiscal year; the bond is not overdue for it."""
    return await asyncio.to_thread(bonds.accept_without_report, project_id, security_id, body.fiscal_year, principal.user_id)


@router.get("/{project_id}/run-plan", dependencies=[Depends(current_user)])
async def get_run_plan(
    project_id: str, addon: str | None = None, settings: Settings = Depends(settings_dep), run_store: RunStore = Depends(get_run_store),
) -> runs.RunPlan:
    """What a run would read and cost, by scope, and what still stands in its way."""
    return await asyncio.to_thread(lambda: runs.run_plan(store.get_project(project_id), addon or None, settings, run_store))


@router.post("/{project_id}/runs", status_code=201)
def start_project_run(  # not async: the start holds a database lock while it waits for `start_extraction`
    project_id: str, body: runs.RunStart, settings: Settings = Depends(settings_dep), run_store: RunStore = Depends(get_run_store),
    principal: Principal = Depends(require_role("analyst")),
) -> runs.StartedRun:
    async def start(req: StartRequest) -> dict:
        return await start_extraction(req, settings=settings, run_store=run_store, principal=principal)

    return runs.start_run(project_id, body, settings, run_store, lambda req: from_thread.run(start, req)["run_id"])


@router.get("/{project_id}/runs/{run_id}/companies", dependencies=[Depends(current_user)])
async def get_run_companies(project_id: str, run_id: str, run_store: RunStore = Depends(get_run_store)) -> run_companies.RunCompanies:
    return await asyncio.to_thread(run_companies.run_companies, project_id, run_id, run_store)


@router.get("/{project_id}/decisions", dependencies=[Depends(current_user)])
async def get_decision_counts(project_id: str, run_store: RunStore = Depends(get_run_store)) -> reviewed.DecisionCounts:
    return await asyncio.to_thread(lambda: reviewed.decision_counts(store.get_project(project_id), run_store))


@router.get("/{project_id}/schema/compare", dependencies=[Depends(current_user)])
async def compare_schema(project_id: str) -> schema_compare.SchemaComparison:
    """The project's schema against the newest released version of the one it was copied from."""
    return await asyncio.to_thread(lambda: schema_compare.compare(store.get_project(project_id)))


@router.post("/{project_id}/schema/take")
async def take_schema_changes(
    project_id: str, body: schema_compare.TakeChanges, principal: Principal = Depends(require_role("analyst")),
) -> Project:
    """The project's schema with the chosen changes of its source, as the next released version."""
    return await asyncio.to_thread(schema_compare.take, project_id, body, principal.user_id)


@router.post("/{project_id}/schema/version")
async def use_schema_version(
    project_id: str, body: schema_compare.UseVersion, principal: Principal = Depends(require_role("analyst")),
) -> Project:
    """The project on another released version of its own schema."""
    return await asyncio.to_thread(schema_compare.use_version, project_id, body, principal.user_id)


@router.post("/{project_id}/schema")
async def copy_project_schema(
    project_id: str, body: CopySchema, principal: Principal = Depends(require_role("analyst")),
) -> Project:
    """Copies a released schema version into the project as its own schema."""
    return await asyncio.to_thread(lambda: copy_schema(store.get_project(project_id), body.from_, principal.user_id))


@router.put("/{project_id}/schema/rules")
async def save_rules(
    project_id: str, body: rules.RulesBody, principal: Principal = Depends(require_role("analyst")),
) -> Project:
    """The next released version of the project's own schema with these rule changes."""
    return await asyncio.to_thread(rules.save_rules, project_id, principal.user_id, body)


@router.post("/{project_id}/schema/fields", status_code=201)
async def add_schema_field(
    project_id: str, body: new_field.NewSchemaField, principal: Principal = Depends(require_role("analyst")),
) -> new_field.AddedSchemaField:
    """A field in the next released version of the project's own schema (or an add-on's)."""
    return await asyncio.to_thread(new_field.add_field, project_id, principal.user_id, body)


@router.put("/{project_id}/review-rules")
async def save_review_rules(
    project_id: str, review: ReviewRules, principal: Principal = Depends(require_role("analyst")),
) -> Project:
    """Replaces the project's review rules: the sample of auto-accepted values and the always-reviewed fields."""
    return await asyncio.to_thread(rules.save_review_rules, project_id, principal.user_id, review)


class AddAddon(CopySchema):
    label: Name


class FlowStart(BaseModel):
    model_config = ConfigDict(extra="forbid")

    addon_id: str | None = None


@router.get("/{project_id}/readiness", dependencies=[Depends(current_user)])
async def get_readiness(project_id: str, addon: str | None = None, run_store: RunStore = Depends(get_run_store)) -> readiness.ProjectReadiness:
    """Per field of the project's schema (or an add-on's): how many values people decided, how many were right, and whether
    the field may be accepted without a person."""
    return await asyncio.to_thread(lambda: readiness.readiness(store.get_project(project_id), run_store, addon or None))


@router.get("/{project_id}/results", dependencies=[Depends(current_user)])
async def get_results(
    project_id: str, addon: str | None = None, sector: str | None = None, run_store: RunStore = Depends(get_run_store),
    flows: FlowStore = Depends(get_flow_store),
) -> project_results.ProjectResults:
    return await asyncio.to_thread(lambda: project_results.results(store.get_project(project_id), run_store, flows, addon or None, sector or None))


@router.get("/{project_id}/results.csv", dependencies=[Depends(current_user)], response_class=Response)
async def get_results_csv(
    project_id: str, addon: str | None = None, sector: str | None = None, run_store: RunStore = Depends(get_run_store),
    flows: FlowStore = Depends(get_flow_store),
) -> Response:
    text = await asyncio.to_thread(lambda: project_results.results_csv(store.get_project(project_id), run_store, flows, addon or None, sector or None))
    name = f"{project_id}-{addon + '-' if addon else ''}results.csv"  # an empty `addon` means the main schema
    return Response(text, media_type="text/csv; charset=utf-8", headers={"content-disposition": f'attachment; filename="{name}"'})


@router.get("/{project_id}/matrix", dependencies=[Depends(current_user)])
async def get_matrix(
    project_id: str, years: int = Query(3, ge=1, le=5), addon: str | None = None, run_store: RunStore = Depends(get_run_store),
    flows: FlowStore = Depends(get_flow_store),
) -> project_results.ProjectMatrix:
    """The project's values of its newest years, a cell per company, field and year."""
    return await asyncio.to_thread(lambda: project_results.matrix(store.get_project(project_id), run_store, flows, years, addon or None))


@router.post("/{project_id}/datasets", status_code=201)
async def create_dataset(
    project_id: str, body: datasets.DatasetRequest, settings: Settings = Depends(settings_dep), run_store: RunStore = Depends(get_run_store),
    flows: FlowStore = Depends(get_flow_store), principal: Principal = Depends(require_role("analyst")),
) -> HandedOverDataset:
    """Freezes the project's settled values of one year as its next dataset version and hands it to the Data Hub's new state."""

    def hand_over() -> HandedOverDataset:
        project = store.get_project(project_id)
        dataset = datasets.create_dataset(project, body, principal.name, settings, run_store, flows)
        try:
            _, state_name = data_hub_datasets.take(project, dataset, principal, settings)
        except ClientInputError:  # the version is stored all the same and can be taken in later
            logger.exception("The Data Hub refused version %s of project %s", dataset.version, project_id)
            return HandedOverDataset(**dataset.model_dump())
        return HandedOverDataset(**dataset.model_dump(), data_hub=DataHubState(state_name=state_name))

    return await asyncio.to_thread(hand_over)


@router.get("/{project_id}/datasets", dependencies=[Depends(current_user)])
async def list_datasets(project_id: str, settings: Settings = Depends(settings_dep)) -> datasets.DatasetList:
    return await asyncio.to_thread(lambda: datasets.list_datasets(store.get_project(project_id).project_id, settings))


@router.get("/{project_id}/datasets/{version}.csv", dependencies=[Depends(current_user)], response_class=Response)
async def get_dataset_csv(project_id: str, version: int, settings: Settings = Depends(settings_dep)) -> Response:
    text = await asyncio.to_thread(lambda: datasets.dataset_csv(datasets.get_dataset(project_id, version, settings)))
    name = f"{project_id}-dataset-{version}.csv"
    return Response(text, media_type="text/csv; charset=utf-8", headers={"content-disposition": f'attachment; filename="{name}"'})


@router.get("/{project_id}/datasets/{version}", dependencies=[Depends(current_user)])
async def get_dataset(project_id: str, version: int, settings: Settings = Depends(settings_dep)) -> datasets.Dataset:
    return await asyncio.to_thread(datasets.get_dataset, project_id, version, settings)


@router.post("/{project_id}/addons")
async def add_addon(project_id: str, body: AddAddon, principal: Principal = Depends(require_role("analyst"))) -> Project:
    """Copies a released schema version into the project as an add-on schema (at most 5)."""
    return await asyncio.to_thread(lambda: addons.add_addon(project_id, body.label, body.from_, principal.user_id))


@router.put("/{project_id}/addons/{addon_id}/rules")
async def save_addon_rules(
    project_id: str, addon_id: str, body: rules.RulesBody, principal: Principal = Depends(require_role("analyst")),
) -> Project:
    return await asyncio.to_thread(lambda: addons.save_addon_rules(project_id, addon_id, principal.user_id, body))


@router.delete("/{project_id}/addons/{addon_id}")
async def remove_addon(project_id: str, addon_id: str, principal: Principal = Depends(require_role("analyst"))) -> Project:
    return await asyncio.to_thread(lambda: addons.remove_addon(project_id, addon_id, principal.user_id))


def _company_refs(project: Project) -> list[CompanyRef]:
    with transaction() as session:
        return register_refs(session, [uuid.UUID(i) for i in project.universe])


def _make_flow(project: Project, flows: FlowStore, settings: Settings, principal: Principal, addon_id: str | None) -> ArgusFlow:
    if project.schema_ref is None:
        raise store.Conflict("Copy a schema first.")
    if not project.universe:
        raise store.Conflict("Choose companies first.")
    addon = project.addon(addon_id) if addon_id else None
    if addon_id and addon is None:
        raise store.Invalid("Unknown add-on.")
    ref = addon.schema_ref if addon else project.schema_ref
    companies = _company_refs(project)
    profile = ProfileStore(require_dsn(settings)).default().name
    choice = SchemaChoice(schema_id=ref.schema_id, version=ref.version, pinned=True)

    def fill(f: ArgusFlow) -> None:
        f.companies, f.started_from, f.step = companies, "Saved universe", 2
        f.schema_choice, f.settings = choice, FlowSettings(profile=profile, overrides=project.settings)
        f.project_id, f.project_rev, f.project_review = project.project_id, project.rev, project.review.model_dump()
        f.project_addon = addon_id
        f.doc_types = list(project.document_kinds)

    flow = flows.update(flows.create(principal).flow_id, fill)
    assert flow is not None
    return flow


@router.post("/{project_id}/flows", status_code=201)
async def create_project_flow(
    project_id: str, body: FlowStart | None = None, flows: FlowStore = Depends(get_flow_store),
    settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst")),
) -> ArgusFlow:
    """An Argus flow prefilled from the project: its companies, schema (the main one, or an add-on's), settings and
    document kinds."""
    addon_id = (body.addon_id if body else None) or None
    return await asyncio.to_thread(lambda: _make_flow(store.get_project(project_id), flows, settings, principal, addon_id))


@router.post("/{project_id}/calibration", status_code=202)
async def start_calibration(
    project_id: str, body: calibration.CalibrationStart | None = None, settings: Settings = Depends(settings_dep), _: Principal = Depends(require_role("analyst")),
) -> calibration.CalibrationStarted:
    """Reads the project's reviewed runs and checked values and proposes changes; a model is asked only with `wording`.
    With `schema_check` it reads the schema's field texts instead. Poll `GET .../calibration/{id}`."""
    ask = body or calibration.CalibrationStart()
    return await asyncio.to_thread(lambda: calibration.start(project_id, settings, wording=ask.wording, schema_check=ask.schema_check))


@router.get("/{project_id}/findings", dependencies=[Depends(current_user)])
async def get_findings(project_id: str, settings: Settings = Depends(settings_dep)) -> findings.FindingsBook:
    """What the project's errors taught: each kind of error, the strategy against it and the rules learned."""
    return await asyncio.to_thread(findings.get, project_id, settings)


@router.put("/{project_id}/findings/rules/{rule_id}")
async def put_learned_rule(
    project_id: str, rule_id: str, body: findings.RuleSwitch, settings: Settings = Depends(settings_dep),
    user: Principal = Depends(require_role("analyst")),
) -> findings.FindingsBook:
    """Turns a learned rule off or on again; it holds from the next run."""
    return await asyncio.to_thread(findings.switch, project_id, rule_id, body.active, user.user_id, settings)


@router.get("/{project_id}/tries", dependencies=[Depends(current_user)])
async def get_tries(project_id: str, run_store: RunStore = Depends(get_run_store), settings: Settings = Depends(settings_dep)) -> tries.Tries:
    """Every dry run of the project with what was expected of it and what came out."""
    return tries.Tries(tries=await asyncio.to_thread(tries.log, project_id, settings, run_store))


@router.get("/{project_id}/final-check", dependencies=[Depends(current_user)])
async def get_final_check(
    project_id: str, run_store: RunStore = Depends(get_run_store), settings: Settings = Depends(settings_dep),
) -> final_check.FinalCheck:
    """How many checked values are set aside and what earlier openings showed."""
    return await asyncio.to_thread(final_check.get, project_id, settings, run_store)


@router.post("/{project_id}/final-check")
async def open_final_check(
    project_id: str, run_store: RunStore = Depends(get_run_store), settings: Settings = Depends(settings_dep),
    user: Principal = Depends(require_role("analyst")),
) -> final_check.FinalCheck:
    """Measures the newest run on the values set aside; the opening is kept."""
    return await asyncio.to_thread(final_check.open_check, project_id, user.user_id, settings, run_store)


@router.get("/{project_id}/checked-values", dependencies=[Depends(current_user)])
async def get_checked_values(project_id: str, settings: Settings = Depends(settings_dep)) -> measure.CheckedValues:
    """The values people looked up in the reports, which the project's runs are measured against."""
    return await asyncio.to_thread(lambda: measure.saved_values(store.get_project(project_id).project_id, settings))


@router.put("/{project_id}/checked-values")
async def put_checked_values(
    project_id: str, body: measure.CheckedValues, settings: Settings = Depends(settings_dep), _: Principal = Depends(require_role("analyst")),
) -> measure.CheckedValues:
    """Replaces the project's checked values."""
    return await asyncio.to_thread(measure.save_values, project_id, body, settings)


@router.get("/{project_id}/calibration/latest", dependencies=[Depends(current_user)])
async def latest_calibration(project_id: str, settings: Settings = Depends(settings_dep)) -> calibration.Calibration:
    return await asyncio.to_thread(calibration.latest, project_id, settings)


@router.get("/{project_id}/calibration/schema-check", dependencies=[Depends(current_user)])
async def latest_schema_check(project_id: str, settings: Settings = Depends(settings_dep)) -> calibration.Calibration:
    """The newest finished check of the project's schema."""
    return await asyncio.to_thread(lambda: calibration.latest(project_id, settings, schema_check=True))


@router.get("/{project_id}/calibration/status", dependencies=[Depends(current_user)])
async def get_calibration_status(
    project_id: str, run_store: RunStore = Depends(get_run_store), settings: Settings = Depends(settings_dep),
) -> reviewed.CalibrationStatus:
    """Whether enough values are reviewed for an analysis, and what share of each run's values went to a person."""
    return await asyncio.to_thread(lambda: reviewed.calibration_status(store.get_project(project_id), run_store, settings))


@router.get("/{project_id}/calibration/{calibration_id}", dependencies=[Depends(current_user)])
async def get_calibration(project_id: str, calibration_id: str, settings: Settings = Depends(settings_dep)) -> calibration.Calibration:
    return await asyncio.to_thread(calibration.get, project_id, calibration_id, settings)
