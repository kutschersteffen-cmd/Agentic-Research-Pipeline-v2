"""Green Bonds: dated lists of a portfolio, what its bonds achieve on a date, and what changed between two dates."""

from __future__ import annotations

import asyncio
import uuid
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, ConfigDict

from arp.api.auth import Principal, require_holdings_reader, require_role
from arp.api.deps import settings_dep
from arp.checks.numeric import candidates
from arp.config import Settings
from arp.db.session import require_dsn
from arp.domains.argus.green_bonds import report_search, service
from arp.domains.argus.green_bonds.bond_checks import ChecksOfList
from arp.domains.argus.green_bonds.checking import ToCheck, stored_report
from arp.domains.argus.green_bonds.comparison import ListComparison
from arp.domains.argus.green_bonds.model import ImpactResult
from arp.domains.argus.green_bonds.reading import CheckedCalculation, SavedCalculation
from arp.domains.argus.green_bonds.sign_off import ReleaseState
from arp.domains.argus.green_bonds.sums import Goals, ImpactSums
from arp.extraction.page_layout import text_in_box
from arp.holdings.file_source import Mapping, read_sheet
from arp.ingestion.pdf_page import find_boxes, render_page
from arp.job_runtime.jobs import enqueue
from arp.runtime.schedulers import get_green_bond_search_scheduler

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_AS_IT_IS = Mapping(provider="green_bonds", columns={})

router = APIRouter(prefix="/api/argus/green-bonds", tags=["argus"], dependencies=[Depends(require_holdings_reader)])  # every page shows what a portfolio holds


class ListRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    portfolio_id: str
    as_of_date: date


class Box(BaseModel):
    l: float  # noqa: E741 - the names `find_boxes` and the page view share
    t: float
    r: float
    b: float


class Boxes(BaseModel):
    boxes: list[Box]


class FindDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: report_search.Decision


class BoxText(BaseModel):
    text: str
    numbers: list[float]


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


@router.get("/impact/sums")
async def get_sums(portfolio_id: str, as_of_date: date) -> ImpactSums:
    """How avoided CO2 adds up: for each bond the nominal held, the amount the report relates to, its figure and its pages."""
    return await asyncio.to_thread(service.impact_sums, portfolio_id, as_of_date.isoformat())


@router.get("/impact/goals")
async def get_goals(portfolio_id: str, as_of_date: date) -> Goals:
    """The UN goals the reports about the bonds name."""
    return await asyncio.to_thread(service.goals, portfolio_id, as_of_date.isoformat())


@router.get("/impact/checks")
async def get_checks(portfolio_id: str, as_of_date: date) -> ChecksOfList:
    """What is in order around each bond of a list, as ARP knows it today: excluded activities, label, documents, assignment."""
    return await asyncio.to_thread(service.bond_checks, portfolio_id, as_of_date.isoformat())


@router.get("/changes")
async def get_changes(portfolio_id: str, before: date, after: date) -> ListComparison:
    """New, gone and changed bonds between two lists, and what each group does to avoided CO2."""
    return await asyncio.to_thread(service.changes, portfolio_id, before.isoformat(), after.isoformat())


@router.get("/bonds/{security_id}")
async def get_bond(security_id: str) -> service.BondDetail:
    """One bond: terms, where it is held, and every reported figure with its page and quote."""
    return await asyncio.to_thread(service.bond, security_id)


@router.post("/bonds/{security_id}/reports/{pool_id}/confirm", status_code=204)
async def confirm_report(security_id: str, pool_id: str, principal: Principal = Depends(require_role("analyst"))) -> None:
    """A person checked that the report belongs to the bond in the way ARP says."""
    await asyncio.to_thread(service.confirm_assignment, security_id, pool_id, principal.user_id)


@router.get("/report-finds")
async def get_report_finds() -> report_search.Finds:
    """What the web search found for issuers without a current report, new ones first."""
    return await asyncio.to_thread(service.report_finds)


@router.post("/report-finds/search", status_code=202)
def search_reports(settings: Settings = Depends(settings_dep), _: Principal = Depends(require_role("analyst"))) -> None:
    """The worker searches, one question for each issuer. Only names of issuers leave ARP."""
    enqueue(require_dsn(settings), report_search.JOB, {})


@router.get("/report-finds/schedule")
def get_search_schedule() -> report_search.SearchSchedule:
    return get_green_bond_search_scheduler().load_config()


@router.put("/report-finds/schedule")
def put_search_schedule(body: report_search.SearchSchedule, _: Principal = Depends(require_role("analyst"))) -> report_search.SearchSchedule:
    get_green_bond_search_scheduler().save_config(body)
    return body


@router.post("/report-finds/{find_id}", status_code=204)
async def decide_find(find_id: int, body: FindDecision, principal: Principal = Depends(require_role("analyst"))) -> None:
    await asyncio.to_thread(service.decide_find, find_id, body.decision, principal.user_id)


def _reports(settings: Settings = Depends(settings_dep)) -> Path:
    return settings.documents_dir / "green-bonds"


@router.get("/figures")
async def get_figures_to_check(portfolio_id: str, as_of_date: date, reports: Path = Depends(_reports)) -> ToCheck:
    """The counted figures of a list, the ones with the most tonnes first, each with what the rules doubt and who confirmed it."""
    return await asyncio.to_thread(service.figures_to_check, portfolio_id, as_of_date.isoformat(), reports)


@router.post("/figures/{figure_id}/check", status_code=204)
async def check_figure(figure_id: int, body: service.FigureCheck, principal: Principal = Depends(require_role("analyst"))) -> None:
    """A person compared the figure with the page: it is right, it is another number, or it must not count."""
    await asyncio.to_thread(service.check_figure, figure_id, body, principal.user_id)


@router.get("/reports/{document}/pages/{page}", response_class=Response)
def get_report_page(document: str, page: int, reports: Path = Depends(_reports)) -> Response:
    """One page of a stored report as an image."""
    png = render_page(stored_report(reports, document), page)
    if png is None:
        raise HTTPException(404, "Page not found")
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/reports/{document}/pages/{page}/boxes")
def get_report_boxes(document: str, page: int, q: str = Query(min_length=1, max_length=2000), reports: Path = Depends(_reports)) -> Boxes:
    """Where a text stands on the page, as fractions of its size."""
    return Boxes(boxes=find_boxes(stored_report(reports, document), page, q))


@router.get("/reports/{document}/pages/{page}/text")
def get_report_text(
    document: str, page: int, left: float = Query(ge=0, le=1), top: float = Query(ge=0, le=1), right: float = Query(ge=0, le=1),
    bottom: float = Query(ge=0, le=1), reports: Path = Depends(_reports),
) -> BoxText:
    """What is printed inside a rectangle a person drew, and the numbers in it."""
    text = text_in_box(stored_report(reports, document), page, left, top, right, bottom)
    return BoxText(text=text, numbers=candidates(text))


@router.post("/lists", status_code=201)
async def add_list(
    portfolio: str = Form(min_length=1, max_length=200), as_of_date: date = Form(), volume_eur: float = Form(gt=0, allow_inf_nan=False),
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


@router.get("/calculations/{calculation_id}/release")
async def get_release_state(calculation_id: uuid.UUID) -> ReleaseState:
    """What still has to be done before the saved result can be released."""
    return await asyncio.to_thread(service.release_state, calculation_id)


@router.post("/calculations/{calculation_id}/release", status_code=204)
async def release_calculation(calculation_id: uuid.UUID, principal: Principal = Depends(require_role("approver"))) -> None:
    """An approver who did not save the result releases it."""
    await asyncio.to_thread(service.release, calculation_id, principal.user_id, principal.approves_own)


@router.get("/calculations/{calculation_id}/package", response_class=Response)
async def get_package(calculation_id: uuid.UUID) -> Response:
    """A saved result for a person who checks it: Excel file, inputs, list of the reports and checksums, as one zip file."""
    return _file(await asyncio.to_thread(service.calculation_package, calculation_id), "green-bonds-result.zip", "application/zip")


@router.get("/calculations/{calculation_id}/report", response_class=Response)
async def get_report(calculation_id: uuid.UUID) -> Response:
    """The report for investors about a saved result, as one HTML file. It is marked as a draft until the result is released."""
    return _file((await asyncio.to_thread(service.calculation_report, calculation_id)).encode(), f"green-bond-impact-report-{str(calculation_id)[:8]}.html", "text/html; charset=utf-8")


def _file(content: bytes, name: str, media_type: str) -> Response:
    return Response(content, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{name}"'})
