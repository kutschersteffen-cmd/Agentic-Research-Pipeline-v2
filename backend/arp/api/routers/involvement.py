from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from arp.api.auth import Principal, require_role
from arp.api.deps import settings_dep
from arp.config import Settings
from arp.db import company_view as view
from arp.db.session import transaction
from arp.domains.argus.involvement import collect as collection
from arp.llm.factory import build_llm_client

router = APIRouter(prefix="/api/companies/{ref}/involvement", tags=["companies"])


class CollectStarted(BaseModel):
    collection: Literal["running"] = "running"


def _company_id(ref: str) -> UUID:
    with transaction() as s:
        company_id = view.resolve_ref(s, ref)
    if company_id is None:
        raise HTTPException(404, "Company not found")
    return company_id


@router.post("/collect", status_code=202)
def collect_involvement_evidence(
    ref: str, settings: Settings = Depends(settings_dep), _: Principal = Depends(require_role("analyst")),
) -> CollectStarted:
    """Starts collecting the evidence for what the company does and does not do, for its newest year with revenue by segment."""
    company_id = _company_id(ref)
    try:
        with collection.may_start(company_id, settings.postgres_dsn):
            build_llm_client(settings)  # a missing key answers 503 before a job exists
            collection.start(company_id, settings)
    except collection.CannotCollect as exc:
        raise HTTPException(409, str(exc)) from exc
    return CollectStarted()
