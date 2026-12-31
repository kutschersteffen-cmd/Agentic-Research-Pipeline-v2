"""Data Hub: the Security Master (spec data-hub, slice 3). Every write answers with the change it made; undo is in
`data_hub_changes.py`."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from arp.api.auth import Principal, current_user, require_holdings_reader, require_role
from arp.api.deps import settings_dep
from arp.api.routers.data_hub_changes import DataChangeOut
from arp.config import Settings
from arp.db.session import require_dsn, transaction
from arp.domains.data_hub.public import security_master_companies as companies
from arp.domains.data_hub.public import security_master_to_match as to_match
from arp.domains.data_hub.public import security_master_twice as twice

router = APIRouter(prefix="/api/data-hub/master", tags=["data-hub"])
Analyst = Annotated[Principal, Depends(require_role("analyst"))]


def _dsn(settings: Settings = Depends(settings_dep)) -> str:
    return require_dsn(settings)


Dsn = Annotated[str, Depends(_dsn)]
sees_holdings = Depends(require_holdings_reader)


class MatchIn(BaseModel):
    security_id: str
    company_id: UUID


class SetAsideIn(BaseModel):
    security_ids: list[str] = Field(min_length=1)


class KeepApartIn(BaseModel):
    company_ids: list[UUID] = Field(min_length=2)
    names: dict[UUID, str] = {}  # the names to show; left out: the name with the country


class CompanyChanges(BaseModel):
    changes: list[DataChangeOut]


# --- to match ---


@router.get("/unmatched", dependencies=[sees_holdings])
def list_unmatched(dsn: Dsn) -> to_match.ToMatch:
    """Held securities without a company, with ARP's suggestion, and what is set aside."""
    return to_match.read_to_match(dsn)


@router.post("/match", status_code=201, dependencies=[sees_holdings])
def match_security(body: MatchIn, user: Analyst, dsn: Dsn) -> DataChangeOut:
    """The security belongs to the company, in every holding stored and in every later file."""
    with transaction(dsn) as session:
        return DataChangeOut.of(to_match.match(session, body.security_id, body.company_id, user))


@router.post("/set-aside", status_code=201, dependencies=[sees_holdings])
def set_securities_aside(body: SetAsideIn, user: Analyst, dsn: Dsn) -> DataChangeOut:
    """These securities need no company, also in later files."""
    with transaction(dsn) as session:
        return DataChangeOut.of(to_match.set_aside(session, body.security_ids, user))


# --- listed twice ---


@router.get("/twice", dependencies=[sees_holdings])
def list_companies_twice(dsn: Dsn) -> twice.ListedTwice:
    """Groups of companies of one name, with what ARP advises."""
    return twice.read_twice(dsn)


@router.post("/keep-apart", status_code=201)
def keep_companies_apart(body: KeepApartIn, user: Analyst, dsn: Dsn) -> DataChangeOut:
    """These are different companies: they get names that say so and are not asked about again."""
    with transaction(dsn) as session:
        return DataChangeOut.of(twice.keep_apart(session, body.company_ids, body.names, user))


@router.post("/twice/follow", dependencies=[sees_holdings])
def follow_advice(user: Analyst, dsn: Dsn) -> twice.Followed:
    """Merges or keeps apart every group as ARP advises, each as changes of its own."""
    return twice.follow_advice(dsn, user)


# --- all companies ---


@router.get("/companies", dependencies=[Depends(current_user)])
def list_master_companies(
    dsn: Dsn, wanted: Annotated[companies.MasterFilter, Depends()], offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500),
) -> companies.MasterPage:
    """By name; `q` finds names, ISIN, LEI, CIK and ticker, also ended ones."""
    with transaction(dsn) as session:
        return companies.list_companies(session, wanted, offset, limit)


@router.get("/companies.csv", response_class=Response, dependencies=[Depends(current_user)])
def export_master_companies(dsn: Dsn, wanted: Annotated[companies.MasterFilter, Depends()]) -> Response:
    with transaction(dsn) as session:
        content = companies.companies_csv(session, wanted)
    return Response(content, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="security-master.csv"'})


@router.post("/companies", status_code=201)
def create_company(body: companies.NewCompany, user: Analyst, dsn: Dsn) -> DataChangeOut:
    """A company with at least one identifier; with `security_id` that security is matched to it, as a change of its own."""
    if body.security_id and "holdings_reader" not in user.roles:
        raise HTTPException(403, "Requires role 'holdings_reader'")
    with transaction(dsn) as session:
        change = companies.create_company(session, body, user)
        if body.security_id:
            to_match.match(session, body.security_id, UUID(change.payload["company_ids"][0]), user)
        return DataChangeOut.of(change)


@router.get("/companies/{company_id}")
def get_master_company(company_id: UUID, dsn: Dsn, user: Principal = Depends(current_user)) -> companies.MasterCompany:
    """Master data, identifiers with their validity and, for readers of holdings, where it is held."""
    with transaction(dsn) as session:
        return companies.read_company(session, company_id, with_holdings="holdings_reader" in user.roles)


@router.get("/companies/{company_id}/changes", dependencies=[Depends(current_user)])
def list_company_changes(company_id: UUID, dsn: Dsn) -> CompanyChanges:
    with transaction(dsn) as session:
        return CompanyChanges(changes=[DataChangeOut.of(c) for c in companies.changes_of(session, company_id)])


@router.post("/companies/{company_id}/identifiers", status_code=201)
def add_identifier(company_id: UUID, body: companies.NewIdentifier, user: Analyst, dsn: Dsn) -> DataChangeOut:
    with transaction(dsn) as session:
        return DataChangeOut.of(companies.add_identifier(session, company_id, body, user))


@router.post("/companies/{company_id}/sector", status_code=201)
def set_sector(company_id: UUID, body: companies.NewSector, user: Analyst, dsn: Dsn) -> DataChangeOut:
    """The sector of the company, one of the 11 GICS sectors."""
    with transaction(dsn) as session:
        return DataChangeOut.of(companies.set_sector(session, company_id, body.sector, user))


@router.post("/companies/{company_id}/identifiers/{identifier_id}/correct", status_code=201)
def correct_identifier(company_id: UUID, identifier_id: int, body: companies.IdentifierCorrection, user: Analyst, dsn: Dsn) -> DataChangeOut:
    """A typing error is replaced; a value that changed ends on its day and the new one starts there."""
    with transaction(dsn) as session:
        return DataChangeOut.of(companies.correct_identifier(session, company_id, identifier_id, body, user))
