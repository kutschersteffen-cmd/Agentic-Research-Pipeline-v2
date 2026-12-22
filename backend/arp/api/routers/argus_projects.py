"""Argus projects (spec argus-projects): four projects on the standard Argus process, each with its own schema copy."""

from __future__ import annotations

import asyncio
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import get_flow_store, get_run_store, settings_dep
from arp.argus.flows import ArgusFlow, FlowSettings, FlowStore, SchemaChoice, safe_key
from arp.argus.profiles import ProfileStore
from arp.config import Settings
from arp.db.companies import universe_keys
from arp.db.models import Company
from arp.db.runs import RunStore
from arp.db.session import require_dsn, transaction
from arp.domains.argus.projects import calibration, rules, store
from arp.domains.argus.projects import results as project_results
from arp.domains.argus.projects.model import Project, ProjectPatch, ReviewRules
from arp.domains.argus.projects.schema_copy import copy_schema
from arp.schemas.common import CompanyRef
from arp.schemas.datapoints import SchemaRef

router = APIRouter(prefix="/api/argus/projects", tags=["argus"])


class ProjectList(BaseModel):
    projects: list[project_results.ProjectSummary]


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


@router.get("/{project_id}", dependencies=[Depends(current_user)])
async def get_project(project_id: str) -> Project:
    return await asyncio.to_thread(store.get_project, project_id)


@router.patch("/{project_id}")
async def patch_project(
    project_id: str, patch: ProjectPatch, principal: Principal = Depends(require_role("analyst")),
) -> Project:
    return await asyncio.to_thread(lambda: store.update_project(project_id, principal.user_id, patch=patch))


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


@router.put("/{project_id}/review-rules")
async def save_review_rules(
    project_id: str, review: ReviewRules, principal: Principal = Depends(require_role("analyst")),
) -> Project:
    """Replaces the project's review rules: the sample of auto-accepted values and the always-reviewed fields."""
    return await asyncio.to_thread(rules.save_review_rules, project_id, principal.user_id, review)


@router.get("/{project_id}/results", dependencies=[Depends(current_user)])
async def get_results(
    project_id: str, run_store: RunStore = Depends(get_run_store), flows: FlowStore = Depends(get_flow_store),
) -> project_results.ProjectResults:
    return await asyncio.to_thread(lambda: project_results.results(store.get_project(project_id), run_store, flows))


def _company_refs(project: Project) -> list[CompanyRef]:
    keys = [uuid.UUID(i) for i in project.universe]
    with transaction() as session:
        by_id = {c.id: c for c in session.scalars(select(Company).where(Company.id.in_(keys)))}
        filed = universe_keys(session, [k for k in keys if k in by_id])
        return [
            CompanyRef(
                company_id=safe_key(filed[k]), entity_id=k, name=by_id[k].name, country=by_id[k].country,
                sector=by_id[k].sector, isic_code=by_id[k].isic_code, fiscal_year_end=by_id[k].fiscal_year_end,
                regimes=list(by_id[k].regimes or []))
            for k in keys if k in by_id]


def _make_flow(project: Project, flows: FlowStore, settings: Settings, principal: Principal) -> ArgusFlow:
    if project.schema_ref is None:
        raise store.Conflict("Copy a schema first.")
    if not project.universe:
        raise store.Conflict("Choose companies first.")
    companies = _company_refs(project)
    profile = ProfileStore(require_dsn(settings)).default().name
    choice = SchemaChoice(schema_id=project.schema_ref.schema_id, version=project.schema_ref.version, pinned=True)

    def fill(f: ArgusFlow) -> None:
        f.companies, f.started_from, f.step = companies, "Saved universe", 2
        f.schema_choice, f.settings = choice, FlowSettings(profile=profile, overrides=project.settings)
        f.project_id, f.project_rev, f.project_review = project.project_id, project.rev, project.review.model_dump()
        f.doc_types = list(project.document_kinds)

    flow = flows.update(flows.create(principal).flow_id, fill)
    assert flow is not None
    return flow


@router.post("/{project_id}/flows", status_code=201)
async def create_project_flow(
    project_id: str, flows: FlowStore = Depends(get_flow_store), settings: Settings = Depends(settings_dep),
    principal: Principal = Depends(require_role("analyst")),
) -> ArgusFlow:
    """An Argus flow prefilled from the project: its companies, schema, settings and document kinds."""
    return await asyncio.to_thread(lambda: _make_flow(store.get_project(project_id), flows, settings, principal))


@router.post("/{project_id}/calibration", status_code=202)
async def start_calibration(
    project_id: str, settings: Settings = Depends(settings_dep), _: Principal = Depends(require_role("analyst")),
) -> calibration.CalibrationStarted:
    """Reads the project's reviewed runs and proposes rule changes (no model call); poll `GET .../calibration/{id}`."""
    return await asyncio.to_thread(calibration.start, project_id, settings)


@router.get("/{project_id}/calibration/latest", dependencies=[Depends(current_user)])
async def latest_calibration(project_id: str, settings: Settings = Depends(settings_dep)) -> calibration.Calibration:
    return await asyncio.to_thread(calibration.latest, project_id, settings)


@router.get("/{project_id}/calibration/{calibration_id}", dependencies=[Depends(current_user)])
async def get_calibration(project_id: str, calibration_id: str, settings: Settings = Depends(settings_dep)) -> calibration.Calibration:
    return await asyncio.to_thread(calibration.get, project_id, calibration_id, settings)
