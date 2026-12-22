"""Argus projects (spec argus-projects): four projects on the standard Argus process, each with its own schema copy."""

from __future__ import annotations

import asyncio
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from starlette.responses import Response

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import get_flow_store, get_run_store, settings_dep
from arp.argus.flows import ArgusFlow, FlowSettings, FlowStore, SchemaChoice, safe_key
from arp.argus.profiles import ProfileStore
from arp.config import Settings, get_settings
from arp.db.companies import universe_keys
from arp.db.models import Company
from arp.db.origin_facts import activity_codes
from arp.db.runs import RunStore
from arp.db.session import require_dsn, transaction
from arp.domains.argus.projects import addons, calibration, readiness, rules, store
from arp.domains.argus.projects import results as project_results
from arp.domains.argus.projects.model import Name, Project, ProjectPatch, ReviewRules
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
    keys = [uuid.UUID(i) for i in project.universe]
    with transaction() as session:
        by_id = {c.id: c for c in session.scalars(select(Company).where(Company.id.in_(keys)))}
        filed = universe_keys(session, [k for k in keys if k in by_id])
        activities = activity_codes(list(by_id), min_pct=get_settings().sector_activity_min_pct, session=session)
        return [
            CompanyRef(
                company_id=safe_key(filed[k]), entity_id=k, name=by_id[k].name, country=by_id[k].country,
                sector=by_id[k].sector, isic_code=by_id[k].isic_code, activity_codes=activities.get(k, []),
                fiscal_year_end=by_id[k].fiscal_year_end, regimes=list(by_id[k].regimes or []))
            for k in keys if k in by_id]


def _make_flow(
    project: Project, flows: FlowStore, settings: Settings, principal: Principal, addon_id: str | None, run_store: RunStore,
) -> ArgusFlow:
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
    review = project.review.model_dump()
    if project.review.require_ready:  # the fields that are not ready now stay not ready for this whole run
        review["not_ready_fields"] = readiness.not_ready_fields(project, run_store, addon_id)

    def fill(f: ArgusFlow) -> None:
        f.companies, f.started_from, f.step = companies, "Saved universe", 2
        f.schema_choice, f.settings = choice, FlowSettings(profile=profile, overrides=project.settings)
        f.project_id, f.project_rev, f.project_review = project.project_id, project.rev, review
        f.project_addon = addon_id
        f.doc_types = list(project.document_kinds)

    flow = flows.update(flows.create(principal).flow_id, fill)
    assert flow is not None
    return flow


@router.post("/{project_id}/flows", status_code=201)
async def create_project_flow(
    project_id: str, body: FlowStart | None = None, flows: FlowStore = Depends(get_flow_store),
    settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst")),
    run_store: RunStore = Depends(get_run_store),
) -> ArgusFlow:
    """An Argus flow prefilled from the project: its companies, schema (the main one, or an add-on's), settings and
    document kinds."""
    addon_id = (body.addon_id if body else None) or None
    return await asyncio.to_thread(lambda: _make_flow(store.get_project(project_id), flows, settings, principal, addon_id, run_store))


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
