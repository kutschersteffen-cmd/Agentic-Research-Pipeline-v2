"""Design Studio API, part 2 (spec design-studio-part2, slice 7): a live framework assesses its companies, stores and
exports assessments, hands grades to StewardIQ, and keeps its barrier criteria. Reads need any signed-in user, every
POST an analyst (router-level `authorize`)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from arp.api.auth import Principal, current_user
from arp.api.deps import settings_dep
from arp.api.routers.design_studio import frameworks_dep
from arp.config import Settings
from arp.domains.transition.framework_assessments import (
    AssessmentStore,
    FrameworkAssessment,
    FrameworkAssessmentList,
    FrameworkHandoffRequest,
    FrameworkHandoffResult,
    export_csv,
    send_grades,
)
from arp.domains.transition.framework_companies import (
    FrameworkBarriers,
    FrameworkCompanyRefs,
    FrameworkCriterion,
    NewFrameworkCriterion,
    add_criterion,
    barriers_view,
    company_details,
    company_refs,
)
from arp.domains.transition.framework_engine import FrameworkCompanyDetail, FrameworkCompanyRow
from arp.domains.transition.framework_store import FrameworkStore
from arp.domains.transition.framework_templates import TEMPLATES, FrameworkTemplateList
from arp.domains.transition.frameworks import FrameworkScoring, check_scoring
from arp.domains.transition.scoring_architectures import (
    ArchitectureEvalResponse,
    WhatIfRequest,
    evaluate_architecture,
    render_company_report_md,
)
from arp.domains.transition.store import NotFound

router = APIRouter(prefix="/api/design-studio", tags=["design-studio"])
F = "/frameworks/{framework_id}"


class FrameworkCompanyList(BaseModel):
    framework_id: str
    version: int
    companies: list[FrameworkCompanyRow]


class FrameworkTryRequest(BaseModel):
    scoring: FrameworkScoring


def assessments_dep(settings: Settings = Depends(settings_dep)) -> AssessmentStore:
    return AssessmentStore(settings.postgres_dsn)


def _rows(details: dict[str, dict]) -> list[dict]:
    return [{k: v for k, v in d.items() if k not in ("components", "rules", "actions")} for d in details.values()]


def _detail(framework: dict, ref: str) -> dict:
    found = company_details(framework, ref).get(ref)
    if found is None:
        raise NotFound(f"Unknown company: {ref}.")
    return found


@router.get("/framework-templates", response_model=FrameworkTemplateList)
def framework_templates() -> dict:
    return {"templates": TEMPLATES}


@router.get(F + "/companies", response_model=FrameworkCompanyList)
def list_companies(framework_id: str, store: FrameworkStore = Depends(frameworks_dep)) -> dict:
    live = store.live(framework_id)
    return {"framework_id": framework_id, "version": live["version"], "companies": _rows(company_details(live))}


@router.get(F + "/company-refs", response_model=FrameworkCompanyRefs)
def list_company_refs(framework_id: str, store: FrameworkStore = Depends(frameworks_dep)) -> dict:
    """Which issuers the framework has, for a page that only wants to know whether to link to it."""
    return {"framework_id": framework_id, "refs": company_refs(store.live(framework_id))}


@router.get(F + "/companies/{ref}", response_model=FrameworkCompanyDetail)
def get_company(framework_id: str, ref: str, store: FrameworkStore = Depends(frameworks_dep)) -> dict:
    return _detail(store.live(framework_id), ref)


@router.post(F + "/companies/{ref}/try", response_model=FrameworkCompanyDetail)
def try_scoring(framework_id: str, ref: str, req: FrameworkTryRequest, store: FrameworkStore = Depends(frameworks_dep)) -> dict:
    """The company's detail under `scoring` instead of the live one. Nothing is stored."""
    live = store.live(framework_id)
    scoring = req.scoring.model_dump()
    check_scoring(scoring)
    return _detail({**live, "scoring": scoring}, ref)


@router.post(F + "/assessments", status_code=201, response_model=FrameworkAssessment)
def run_assessment(framework_id: str, store: FrameworkStore = Depends(frameworks_dep),
                   assessments: AssessmentStore = Depends(assessments_dep), user: Principal = Depends(current_user)) -> dict:
    live = store.live(framework_id)
    return assessments.create(live, _rows(company_details(live)), user.user_id)


@router.get(F + "/assessments", response_model=FrameworkAssessmentList)
def list_assessments(framework_id: str, store: FrameworkStore = Depends(frameworks_dep),
                     assessments: AssessmentStore = Depends(assessments_dep)) -> dict:
    store.get(framework_id)
    return {"assessments": assessments.list_for(framework_id)}


@router.get(F + "/assessments/{assessment_id}", response_model=FrameworkAssessment)
def get_assessment(framework_id: str, assessment_id: str, assessments: AssessmentStore = Depends(assessments_dep)) -> dict:
    return assessments.get(framework_id, assessment_id)


@router.get(F + "/assessments/{assessment_id}/export.csv")
def export_assessment(framework_id: str, assessment_id: str, assessments: AssessmentStore = Depends(assessments_dep)) -> Response:
    text = export_csv(assessments.get(framework_id, assessment_id))
    return Response(content=text, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{assessment_id}.csv"'})


@router.post(F + "/assessments/{assessment_id}/handoff", status_code=201, response_model=FrameworkHandoffResult)
def hand_off_grades(framework_id: str, assessment_id: str, req: FrameworkHandoffRequest, store: FrameworkStore = Depends(frameworks_dep),
                    assessments: AssessmentStore = Depends(assessments_dep), user: Principal = Depends(current_user)) -> dict:
    framework = store.get(framework_id)
    return send_grades(assessments.get(framework_id, assessment_id), framework["project_id"], req.issuer_refs, user.user_id)


@router.get(F + "/barriers", response_model=FrameworkBarriers)
def framework_barriers(framework_id: str, store: FrameworkStore = Depends(frameworks_dep)) -> dict:
    return barriers_view(store.live_or_latest(framework_id))


@router.post(F + "/barriers/criteria", status_code=201, response_model=FrameworkCriterion)
def add_barrier_criterion(framework_id: str, req: NewFrameworkCriterion, store: FrameworkStore = Depends(frameworks_dep),
                          user: Principal = Depends(current_user)) -> dict:
    return add_criterion(store.live_or_latest(framework_id), req, user.user_id)


@router.post(F + "/companies/{ref}/what-if", response_model=ArchitectureEvalResponse)
def what_if_company(
    framework_id: str,
    ref: str,
    req: WhatIfRequest,
    store: FrameworkStore = Depends(frameworks_dep),
) -> ArchitectureEvalResponse:
    """Ephemeral what-if evaluation across all 4 architectures without mutating stored facts."""
    _ = ref
    fw = store.live_or_latest(framework_id)
    scoring = req.scoring.model_dump() if req.scoring is not None else fw["scoring"]
    check_scoring(scoring)
    return evaluate_architecture(scoring, fw.get("indicators", []), req.overrides)


@router.get(F + "/companies/{ref}/report.md")
def export_company_report_md(
    framework_id: str,
    ref: str,
    store: FrameworkStore = Depends(frameworks_dep),
) -> Response:
    fw = store.live(framework_id)
    text = render_company_report_md(fw, _detail(fw, ref))
    return Response(
        content=text,
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="{framework_id}-{ref}-report.md"'},
    )

