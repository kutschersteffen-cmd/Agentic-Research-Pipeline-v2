"""Theme drivers API (spec theme-drivers, slice 1): create, read and change drivers, propose links to graph nodes or
backbone codes, review links, read a driver's impact (slice 2) and a company's drivers. Router auth is `authorize` (viewer reads, analyst writes); a review also needs role
`approver`; errors are `ThemeGraphError`s."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import get_taxonomy_store, settings_dep
from arp.config import Settings
from arp.db import company_view as view
from arp.db.session import require_dsn, transaction
from arp.domains.rd_lab import public as rd_lab
from arp.domains.rd_lab.public import (
    Driver,
    DriverDetail,
    DriverIn,
    DriverLink,
    DriverLinkIn,
    DriverLinkReviewIn,
    DriverPatch,
    TaxonomyStore,
)
from arp.platform.semantic.query_engine import CompanyDrivers, DriverImpact

router = APIRouter(prefix="/api/drivers", tags=["drivers"])
company_router = APIRouter(prefix="/api/companies", tags=["drivers"])


@router.get("", response_model=list[Driver])
def list_drivers(kind: str | None = None, stage: str | None = None, jurisdiction: str | None = None,
                 settings: Settings = Depends(settings_dep)) -> list[Driver]:
    trends = rd_lab.driver_trends(rd_lab.load_documents(require_dsn(settings)))
    return [d.model_copy(update={"trend": trends.get(d.driver_id)}) for d in rd_lab.list_drivers(kind, stage, jurisdiction)]


@router.post("", status_code=201, response_model=Driver)
def create_driver(body: DriverIn, user: Principal = Depends(current_user)) -> Driver:
    return rd_lab.create_driver(body, user.user_id)


# Declared before `/{driver_id}` routes so that `links` is not read as a driver id.
@router.post("/links/review", response_model=DriverLink)
def review_link(body: DriverLinkReviewIn, user: Principal = Depends(require_role("approver"))) -> DriverLink:
    return rd_lab.review_driver_link(body, user.user_id, user.approves_own)


@router.get("/{driver_id}", response_model=DriverDetail)
def read_driver(driver_id: str, settings: Settings = Depends(settings_dep)) -> DriverDetail:
    driver = rd_lab.get_driver(driver_id)
    return driver.model_copy(update={"trend": rd_lab.driver_trends(rd_lab.load_documents(require_dsn(settings))).get(driver_id)})


@router.patch("/{driver_id}", response_model=Driver)
def update_driver(driver_id: str, body: DriverPatch, user: Principal = Depends(current_user)) -> Driver:
    return rd_lab.update_driver(driver_id, body, user.user_id)


@router.post("/{driver_id}/links", status_code=201, response_model=DriverLink)
def propose_link(driver_id: str, body: DriverLinkIn, user: Principal = Depends(current_user),
                 store: TaxonomyStore = Depends(get_taxonomy_store)) -> DriverLink:
    return rd_lab.propose_driver_link(store, driver_id, body, user.user_id)


@router.get("/{driver_id}/impact", response_model=DriverImpact)
def read_impact(driver_id: str) -> DriverImpact:
    return rd_lab.driver_impact(driver_id)


@company_router.get("/{ref}/drivers", response_model=CompanyDrivers)
def read_company_drivers(ref: str) -> CompanyDrivers:
    with transaction() as s:
        company_id = view.resolve_ref(s, ref)
    if company_id is None:
        raise HTTPException(404, "Company not found")
    return rd_lab.company_drivers(company_id)
