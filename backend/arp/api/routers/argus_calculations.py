"""The calculations of an Argus project (spec calculation-workbench): formulas that fill a field from the values the extraction read."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, Query, Response

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import get_flow_store, get_llm_client, get_run_store, settings_dep
from arp.argus.flows import FlowStore
from arp.config import Settings
from arp.db.runs import RunStore
from arp.domains.argus.calculations import service
from arp.domains.argus.calculations.views import (
    CalculationList,
    CalculationView,
    NewCalculation,
    Queued,
    Release,
    Results,
    SaveDraft,
    TryRequest,
    TryResult,
    WayDrafted,
    WayDraftRequest,
)
from arp.domains.argus.projects import store

router = APIRouter(prefix="/api/argus/projects/{project_id}/calculations", tags=["argus"])


@router.get("", dependencies=[Depends(current_user)])
async def list_calculations(project_id: str, run_store: RunStore = Depends(get_run_store), flows: FlowStore = Depends(get_flow_store)) -> CalculationList:
    return await asyncio.to_thread(lambda: service.listing(store.get_project(project_id), run_store, flows))


@router.post("", status_code=201)
async def create_calculation(project_id: str, body: NewCalculation, settings: Settings = Depends(settings_dep),
                             principal: Principal = Depends(require_role("analyst"))) -> CalculationView:
    return await asyncio.to_thread(lambda: service.create(store.get_project(project_id), body.field_id, body.addon_id, principal.name, settings))


@router.post("/run", status_code=202)
async def run_calculations(project_id: str, settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst"))) -> Queued:
    return await asyncio.to_thread(lambda: service.run(store.get_project(project_id), settings))


@router.get("/{calculation_id}", dependencies=[Depends(current_user)])
async def get_calculation(project_id: str, calculation_id: str, run_store: RunStore = Depends(get_run_store),
                          flows: FlowStore = Depends(get_flow_store)) -> CalculationView:
    return await asyncio.to_thread(lambda: service.get(store.get_project(project_id), calculation_id, run_store, flows))


@router.put("/{calculation_id}/draft", dependencies=[Depends(require_role("analyst"))])
async def save_draft(project_id: str, calculation_id: str, body: SaveDraft) -> CalculationView:
    return await asyncio.to_thread(lambda: service.save_draft(store.get_project(project_id), calculation_id, body))


@router.post("/{calculation_id}/try", dependencies=[Depends(require_role("analyst"))])
async def try_calculation(project_id: str, calculation_id: str, body: TryRequest, run_store: RunStore = Depends(get_run_store),
                          flows: FlowStore = Depends(get_flow_store)) -> TryResult:
    """What the formula gives for every company in the year. Nothing is stored."""
    return await asyncio.to_thread(lambda: service.try_out(store.get_project(project_id), calculation_id, body, run_store, flows))


@router.post("/{calculation_id}/formula-draft", dependencies=[Depends(require_role("analyst"))])
async def formula_draft(project_id: str, calculation_id: str, body: WayDraftRequest) -> WayDrafted:
    """A way a model wrote for a sentence. Only a proposal: nothing is stored."""
    project = await asyncio.to_thread(store.get_project, project_id)
    return await service.formula_draft(project, calculation_id, body.text, get_llm_client())


@router.post("/{calculation_id}/release")
async def release_calculation(project_id: str, calculation_id: str, body: Release, settings: Settings = Depends(settings_dep),
                              principal: Principal = Depends(require_role("analyst"))) -> CalculationView:
    return await asyncio.to_thread(lambda: service.release(store.get_project(project_id), calculation_id, body, principal.name, settings))


@router.delete("/{calculation_id}", status_code=204)
async def remove_calculation(project_id: str, calculation_id: str, settings: Settings = Depends(settings_dep),
                             _: Principal = Depends(require_role("analyst"))) -> Response:
    await asyncio.to_thread(lambda: service.remove(store.get_project(project_id), calculation_id, settings))
    return Response(status_code=204)


@router.get("/{calculation_id}/results", dependencies=[Depends(current_user)])
async def get_results(project_id: str, calculation_id: str, year: int | None = Query(None), run_store: RunStore = Depends(get_run_store),
                      flows: FlowStore = Depends(get_flow_store)) -> Results:
    """The stored results of the released version, for the year (that of Results by default)."""
    return await asyncio.to_thread(lambda: service.results(store.get_project(project_id), calculation_id, year, run_store, flows))
