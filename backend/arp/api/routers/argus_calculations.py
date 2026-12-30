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
    CalculationCase,
    CalculationList,
    CalculationView,
    CaseList,
    DecideCase,
    DecideSuggestion,
    NewCalculation,
    NewCase,
    Queued,
    Release,
    Results,
    SaveDraft,
    StoredValuesList,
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


@router.post("/{calculation_id}/suggestion", dependencies=[Depends(require_role("analyst"))])
async def decide_suggestion(project_id: str, calculation_id: str, body: DecideSuggestion) -> CalculationView:
    """`Use it` (`take`: the agent's formula becomes the draft) or `Discard`; the draft and the released version are never touched otherwise."""
    return await asyncio.to_thread(lambda: service.decide_suggestion(store.get_project(project_id), calculation_id, body))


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
async def get_results(project_id: str, calculation_id: str, year: int | None = Query(None), company_id: str | None = Query(None),
                      run_store: RunStore = Depends(get_run_store), flows: FlowStore = Depends(get_flow_store)) -> Results:
    """The stored results of the released version, for the year (that of Results by default). With `company_id`: that company's only,
    each input with the document and page it was read from."""
    return await asyncio.to_thread(lambda: service.results(store.get_project(project_id), calculation_id, year, run_store, flows, company_id))


@router.post("/{calculation_id}/cases", status_code=201, response_model_exclude_unset=True)
async def save_case(project_id: str, calculation_id: str, body: NewCase, run_store: RunStore = Depends(get_run_store),
                    flows: FlowStore = Depends(get_flow_store), principal: Principal = Depends(require_role("analyst"))) -> CalculationCase:
    """A case for one company and year, `proposed`; the one proposed before is withdrawn. Until it is approved the general result stays."""
    return await asyncio.to_thread(lambda: service.save_case(store.get_project(project_id), calculation_id, body, principal, run_store, flows))


@router.get("/{calculation_id}/cases", dependencies=[Depends(current_user)], response_model_exclude_unset=True)
async def list_cases(project_id: str, calculation_id: str, company_id: str | None = Query(None), year: int | None = Query(None),
                     run_store: RunStore = Depends(get_run_store), flows: FlowStore = Depends(get_flow_store)) -> CaseList:
    """The cases of the calculation, newest first, each with the result it gives by itself."""
    return await asyncio.to_thread(lambda: service.list_cases(store.get_project(project_id), calculation_id, company_id, year, run_store, flows))


@router.post("/{calculation_id}/cases/{case_id}/decision", response_model_exclude_unset=True)
async def decide_case(project_id: str, calculation_id: str, case_id: str, body: DecideCase, settings: Settings = Depends(settings_dep),
                      run_store: RunStore = Depends(get_run_store), flows: FlowStore = Depends(get_flow_store),
                      principal: Principal = Depends(require_role("analyst"))) -> CalculationCase:
    return await asyncio.to_thread(
        lambda: service.decide_case(store.get_project(project_id), calculation_id, case_id, body, principal, run_store, flows, settings))


@router.get("/{calculation_id}/values", dependencies=[Depends(current_user)])
async def get_stored_values(project_id: str, calculation_id: str, company_id: str = Query(...), run_store: RunStore = Depends(get_run_store),
                            flows: FlowStore = Depends(get_flow_store)) -> StoredValuesList:
    """What the company has stored in any run for each input of the formula: the values a case can take instead of the one shown."""
    return await asyncio.to_thread(lambda: service.stored_values(store.get_project(project_id), calculation_id, company_id, run_store, flows))
