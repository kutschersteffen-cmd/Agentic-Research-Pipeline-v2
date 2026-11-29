"""Transition Intel workbench API (spec transition-intel-workbench §4): projects, overlays, company inputs and
the scorecard store. Reads need any signed-in user, edits role `analyst` (router-level `authorize`), every
`.../ratify` role `approver`. Domain errors map to their status in arp/api/main.py."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Body, Depends
from pydantic import BaseModel, Field

from arp.api.auth import Principal, current_user, require_role
from arp.domains.transition import public as transition

router = APIRouter(prefix="/api/transition-projects", tags=["transition-projects"])
P = "/{project_id}"
approver = require_role("approver")


class NewProject(BaseModel):
    name: str = Field(min_length=1)
    theme: transition.Theme


class CellProposal(BaseModel):
    rating: Literal["H", "M", "L"]
    confidence: Literal["high", "medium", "low"] | None = None
    evidence: str | None = None
    rationale: str | None = None


class NewCriterion(BaseModel):
    code: str
    sector: str = ""
    category: str = ""
    criterion: str = ""
    pillar: str | None = None


class PathwayProposal(BaseModel):
    low_carbon_capex_pct: float | None = None
    rd_tests: list[dict] | None = None
    redlines: list[dict] | None = None
    delivery_kpis: list[dict] | None = None
    scenario_prices: list[dict] | None = None


class IndicatorProposal(BaseModel):
    category: Literal["target", "governance", "strategy", "tracking"] | None = None
    classification: Literal["walk", "talk"] | None = None
    data_type: Literal["boolean", "percentage", "number", "currency_amount", "enum"] | None = None
    question: str | None = None
    guideline: str | None = None
    rules: list[dict] | None = None


class NewIndicator(IndicatorProposal):
    id: str = Field(min_length=1)


@router.get("")
def list_projects() -> list[dict]:
    return transition.list_projects()


@router.post("", status_code=201)
def create_project(body: NewProject, user: Principal = Depends(current_user)) -> dict:
    return transition.create_project(body.name, body.theme, user.user_id)


@router.get(P)
def get_project(project_id: str) -> dict:
    return transition.get_project(project_id)


@router.get(P + "/analysis")
def plan_analysis(project_id: str) -> dict:
    return transition.plan_analysis(project_id)


@router.get(P + "/companies/{ref}/detail")
def company_detail(project_id: str, ref: str) -> dict:
    return transition.company_detail(project_id, ref)


@router.get(P + "/barriers/matrix")
def barrier_matrix(project_id: str) -> dict:
    return transition.barrier_matrix(project_id)


@router.post(P + "/barriers/criteria", status_code=201)
def propose_criterion(project_id: str, body: NewCriterion, user: Principal = Depends(current_user)) -> dict:
    value = body.model_dump()
    value["pillar"] = value["pillar"] or value["category"]
    return transition.propose_criterion(project_id, value, user.user_id)


@router.post(P + "/barriers/criteria/{code}/ratify")
def ratify_criterion(project_id: str, code: str, user: Principal = Depends(approver)) -> dict:
    return transition.ratify_criterion(project_id, code, user.user_id)


@router.put(P + "/barriers/cells/{code}/{region}")
def propose_cell(project_id: str, code: str, region: str, body: CellProposal,
                 user: Principal = Depends(current_user)) -> dict:
    return transition.propose_cell(project_id, code, region, body.model_dump(), user.user_id)


@router.post(P + "/barriers/cells/{code}/{region}/ratify")
def ratify_cell(project_id: str, code: str, region: str, user: Principal = Depends(approver)) -> dict:
    return transition.ratify_cell(project_id, code, region, user.user_id)


@router.get(P + "/barriers/cells/{code}/{region}/history")
def cell_history(project_id: str, code: str, region: str) -> list[dict]:
    return transition.cell_history(project_id, code, region)


@router.get(P + "/pathways")
def pathways(project_id: str) -> list[dict]:
    return transition.pathways(project_id)


@router.put(P + "/pathways/{sector}")
def propose_pathway(project_id: str, sector: str, body: PathwayProposal,
                    user: Principal = Depends(current_user)) -> dict:
    return transition.propose_pathway(project_id, sector, body.model_dump(), user.user_id)


@router.post(P + "/pathways/{sector}/ratify")
def ratify_pathway(project_id: str, sector: str, user: Principal = Depends(approver)) -> dict:
    return transition.ratify_pathway(project_id, sector, user.user_id)


@router.get(P + "/indicators")
def indicators(project_id: str) -> list[dict]:
    return transition.indicators(project_id)


@router.post(P + "/indicators", status_code=201)
def add_indicator(project_id: str, body: NewIndicator, user: Principal = Depends(current_user)) -> dict:
    value = body.model_dump(exclude={"id"})
    return transition.propose_indicator(project_id, body.id, value, user.user_id, new=True)


@router.put(P + "/indicators/{indicator_id}")
def propose_indicator(project_id: str, indicator_id: str, body: IndicatorProposal,
                      user: Principal = Depends(current_user)) -> dict:
    return transition.propose_indicator(project_id, indicator_id, body.model_dump(), user.user_id)


@router.post(P + "/indicators/{indicator_id}/ratify")
def ratify_indicator(project_id: str, indicator_id: str, user: Principal = Depends(approver)) -> dict:
    return transition.ratify_indicator(project_id, indicator_id, user.user_id)


@router.put(P + "/companies/{ref}/inputs")
def save_inputs(project_id: str, ref: str, body: transition.CompanyInputs,
                user: Principal = Depends(current_user)) -> dict:
    return transition.save_inputs(project_id, ref, body, user.user_id)


@router.get(P + "/scorecards")
def list_scorecards(project_id: str) -> list[dict]:
    return transition.list_scorecards(project_id)


@router.post(P + "/scorecards", status_code=201)
def create_scorecard(project_id: str, body: dict = Body(...), user: Principal = Depends(current_user)) -> dict:
    return transition.create_scorecard(project_id, body, user.user_id)


@router.post(P + "/scorecards/preview")
def preview_scorecard(project_id: str, body: dict = Body(...)) -> dict:
    return transition.preview(project_id, body)


@router.get(P + "/scorecards/{scorecard_id}")
def get_scorecard(project_id: str, scorecard_id: str) -> dict:
    return transition.get_scorecard(project_id, scorecard_id)


@router.post(P + "/scorecards/{scorecard_id}/versions", status_code=201)
def new_version(project_id: str, scorecard_id: str, body: dict | None = Body(None),
                user: Principal = Depends(current_user)) -> dict:
    return transition.new_version(project_id, scorecard_id, body, user.user_id)


@router.put(P + "/scorecards/{scorecard_id}/versions/{version}")
def update_version(project_id: str, scorecard_id: str, version: int, body: dict = Body(...),
                   user: Principal = Depends(current_user)) -> dict:
    return transition.update_version(project_id, scorecard_id, version, body, user.user_id)


@router.post(P + "/scorecards/{scorecard_id}/versions/{version}/ratify")
def ratify_version(project_id: str, scorecard_id: str, version: int, user: Principal = Depends(approver)) -> dict:
    return transition.ratify_version(project_id, scorecard_id, version, user.user_id)
