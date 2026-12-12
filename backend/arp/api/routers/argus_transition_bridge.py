"""Decoupled bridge router connecting Argus completed flows to Transition Intel assessments.

Keeps `arp.argus` and `arp.domains.argus` completely decoupled from `arp.domains.transition` (AC-29b):
cross-domain orchestration lives strictly here in the API router layer.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from arp.api.auth import Principal, current_user
from arp.api.deps import get_flow_store
from arp.domains.argus.public import FlowStore
from arp.domains.transition import public as transition
from arp.schemas.common import CompanyRef

router = APIRouter(prefix="/api/argus/flows", tags=["argus-transition-bridge"])


class ApplyTransitionFromArgusBody(BaseModel):
    project_id: str = "climate_transition"
    include_unreviewed: bool = False


def _allowed_transition_schemas() -> set[str]:
    allowed = set(transition.TRANSITION_PRESETS)
    try:
        for preset in transition.published_presets():
            sid = preset.get("schema_id")
            if sid:
                allowed.add(sid)
    except Exception:
        pass
    return allowed


def _match_flow_company(companies: list[CompanyRef], company_ref: str) -> CompanyRef | None:
    for comp in companies:
        candidates = {
            comp.company_id,
            comp.entity_id or "",
            comp.isin or "",
            f"isin_{comp.isin}" if comp.isin else "",
            comp.name,
        }
        if company_ref in candidates:
            return comp
    return None


@router.post("/{flow_id}/companies/{company_ref}/apply-transition-assessment")
def apply_transition_assessment(
    flow_id: str,
    company_ref: str,
    body: ApplyTransitionFromArgusBody | None = None,
    user: Principal = Depends(current_user),
    flow_store: FlowStore = Depends(get_flow_store),
) -> dict:
    payload = body or ApplyTransitionFromArgusBody()
    flow = flow_store.get(flow_id)
    if flow is None:
        raise HTTPException(status_code=404, detail=f"Unknown Argus flow {flow_id}")

    schema_id = flow.schema_choice.schema_id if flow.schema_choice else None
    if not schema_id or schema_id not in _allowed_transition_schemas():
        raise HTTPException(
            status_code=422,
            detail=f"Schema '{schema_id or 'none'}' is not a Transition Plan schema supported by Transition Intel.",
        )

    company = _match_flow_company(flow.companies, company_ref)
    if company is None:
        raise HTTPException(status_code=404, detail=f"Company '{company_ref}' not found in flow {flow_id}")

    issuer_ref = f"isin_{company.isin}" if company.isin else str(company.entity_id or company.company_id)
    detail = transition.apply_assessment_and_detail(
        payload.project_id,
        issuer_ref,
        run_id=flow.run_id,
        include_unreviewed=payload.include_unreviewed,
        by=user.user_id,
    )
    return {
        "issuer_ref": issuer_ref,
        "overall_score": detail["overall_score"],
        "canonical_href": f"#/transition/company/{issuer_ref}?from=argus:{flow_id}",
    }
