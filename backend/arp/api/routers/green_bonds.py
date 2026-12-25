"""Green Bonds: dated lists of a portfolio, what its bonds achieve on a date, and what changed between two dates."""

from __future__ import annotations

import asyncio
import uuid
from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import settings_dep
from arp.config import Settings
from arp.domains.argus.green_bonds import service
from arp.domains.argus.green_bonds.comparison import ListComparison
from arp.domains.argus.green_bonds.model import ImpactResult
from arp.domains.argus.green_bonds.reading import CheckedCalculation, SavedCalculation
from arp.holdings.file_source import Mapping, read_sheet

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_AS_IT_IS = Mapping(provider="green_bonds", columns={})

router = APIRouter(prefix="/api/argus/green-bonds", tags=["argus"], dependencies=[Depends(current_user)])


class ListRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    portfolio_id: str
    as_of_date: date


@router.get("/portfolios")
async def get_portfolios() -> service.Portfolios:
    """The portfolios with their dated lists."""
    return await asyncio.to_thread(service.portfolios)


@router.get("/impact")
async def get_impact(portfolio_id: str, as_of_date: date) -> ImpactResult:
    """What the bonds of one list achieve, calculated now from the current figures."""
    return await asyncio.to_thread(service.impact, portfolio_id, as_of_date.isoformat())


@router.get("/impact/workbook", response_class=Response)
async def get_workbook(portfolio_id: str, as_of_date: date) -> Response:
    """The result of a list as an Excel file whose totals are formulas over the reported figures."""
    return _file(await asyncio.to_thread(service.impact_workbook, portfolio_id, as_of_date.isoformat()), f"green-bonds-{as_of_date}.xlsx", XLSX)


@router.get("/changes")
async def get_changes(portfolio_id: str, before: date, after: date) -> ListComparison:
    """New, gone and changed bonds between two lists, and what each group does to avoided CO2."""
    return await asyncio.to_thread(service.changes, portfolio_id, before.isoformat(), after.isoformat())


@router.get("/bonds/{security_id}")
async def get_bond(security_id: str) -> service.BondDetail:
    """One bond: terms, where it is held, and every reported figure with its page and quote."""
    return await asyncio.to_thread(service.bond, security_id)


@router.post("/lists", status_code=201)
async def add_list(
    portfolio: str = Form(min_length=1, max_length=200), as_of_date: date = Form(), volume_eur: float = Form(gt=0),
    portfolio_id: str | None = Form(default=None), file: UploadFile = File(...),
    settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst")),
) -> service.AddedList:
    """Stores a dated list from a CSV or Excel file; a stored list is never changed."""
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(413, f"File is larger than the {settings.max_upload_bytes // 1_000_000} MB upload limit.")
    new = service.NewList(portfolio=portfolio, portfolio_id=portfolio_id, as_of_date=as_of_date, volume_eur=volume_eur, source=file.filename)
    try:
        sheet = await asyncio.to_thread(read_sheet, data, file.filename or "", _AS_IT_IS)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return await asyncio.to_thread(service.add_list, new, sheet, principal.user_id)


@router.get("/calculations")
async def get_calculations(portfolio_id: str) -> service.SavedCalculations:
    """The saved results of a portfolio, newest first."""
    return await asyncio.to_thread(service.saved_calculations, portfolio_id)


@router.post("/calculations", status_code=201)
async def save_calculation(body: ListRef, principal: Principal = Depends(require_role("analyst"))) -> SavedCalculation:
    """Saves the result of a list with everything it was made from."""
    return await asyncio.to_thread(service.save_calculation, body.portfolio_id, body.as_of_date.isoformat(), principal.user_id)


@router.get("/calculations/{calculation_id}")
async def get_calculation(calculation_id: uuid.UUID) -> CheckedCalculation:
    """A saved result, and whether its saved inputs still give it."""
    return await asyncio.to_thread(service.checked_calculation, calculation_id)


@router.get("/calculations/{calculation_id}/package", response_class=Response)
async def get_package(calculation_id: uuid.UUID) -> Response:
    """A saved result for a person who checks it: Excel file, inputs, list of the reports and checksums, as one zip file."""
    return _file(await asyncio.to_thread(service.calculation_package, calculation_id), "green-bonds-result.zip", "application/zip")


def _file(content: bytes, name: str, media_type: str) -> Response:
    return Response(content, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{name}"'})
