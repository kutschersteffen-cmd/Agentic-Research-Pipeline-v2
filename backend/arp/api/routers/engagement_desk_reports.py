"""The Engagement Desk (spec `engagement-desk`, slice 8): reports, from draft to approved, and their files. Reading needs a
viewer and changing an analyst, through the router-level `authorize`."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Literal, get_args

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from arp.api.auth import Principal, current_user
from arp.api.deps import get_run_store, settings_dep
from arp.api.routers.engagement_desk import DeskUser
from arp.api.routers.standard_reports import MEDIA, REPORTING_EXTRA, download, released_file
from arp.api.run_scheduling import schedule_job
from arp.config import Settings
from arp.core.errors import NotConfigured
from arp.db.runs import RunStore
from arp.domains.stewardiq.desk.engagement_actions import Text
from arp.domains.stewardiq.desk.engagements import today
from arp.domains.stewardiq.desk.report_charts import MAX_CHARTS, ReportPicture
from arp.domains.stewardiq.desk.report_slides import Audience, ReportSlides
from arp.domains.stewardiq.desk.reports import (
    ChangedReport,
    DecidedNotes,
    DeskReport,
    NewReport,
    ReportLine,
    Reports,
    ReportSignatureIn,
    SentReport,
)
from arp.job_runtime.job_manager import JobManager
from arp.llm.factory import build_llm_client
from arp.reporting.standard.content import prepare
from arp.reporting.standard.engagement_report import DRAFT, engagement_report
from arp.reporting.standard.voice_influence import voice_influence

router = APIRouter(prefix="/api/engagement/desk/reports", tags=["engagement"])
ONE = "/{report_id}"
Format = Literal["docx", "pdf", "pptx", "xlsx"]
FILES = {200: {"content": {MEDIA[f]: {} for f in get_args(Format)}}}
FORMATS = {"icswg": ("xlsx",), "voice": ("pdf", "pptx", "xlsx")}


class SeenReport(BaseModel):
    version: int  # the one the caller saw


class DrawnReport(BaseModel):
    format: Format
    pictures: list[ReportPicture] = Field([], max_length=MAX_CHARTS)


class DrawnSlides(BaseModel):
    pictures: list[ReportPicture] = Field([], max_length=MAX_CHARTS)


class ReportSendBackIn(BaseModel):
    reason: Text


def _reports(user: DeskUser = Depends()) -> Reports:
    return Reports(user.dsn, user.sees_holdings)


ReportsDep = Annotated[Reports, Depends(_reports)]
UserDep = Annotated[Principal, Depends(current_user)]


def _start(report_id: str, user: UserDep, settings: Settings = Depends(settings_dep), run_store: RunStore = Depends(get_run_store)) -> Callable[[], str]:
    """Queues the job that writes or checks this report and names its run."""
    try:
        build_llm_client(settings)
    except NotConfigured:
        raise NotConfigured("No model is set up, so ARP cannot write a draft.") from None
    return lambda: schedule_job(
        "report_draft", create_fn=lambda: JobManager(run_store).create_run("report_draft", {"report_id": report_id}, 0).run_id, settings=settings,
        run_store=run_store, started_by=user, params={"report_id": report_id, "holdings": "holdings_reader" in user.roles})


StartDep = Annotated[Callable[[], str], Depends(_start)]


@router.get("")
def list_reports(reports: ReportsDep) -> list[ReportLine]:
    return reports.all()


@router.post("", status_code=201)
def create_report(body: NewReport, reports: ReportsDep, user: UserDep) -> DeskReport:
    return reports.create(body, user.name)


@router.get(ONE)
def get_report(report_id: str, reports: ReportsDep) -> DeskReport:
    return reports.get(report_id)


@router.put(ONE)
def change_report(report_id: str, body: ChangedReport, reports: ReportsDep, user: UserDep) -> DeskReport:
    return reports.change(report_id, body, user.name)


@router.delete(ONE, status_code=204)
def delete_report(report_id: str, reports: ReportsDep) -> None:
    reports.delete(report_id)


@router.post(f"{ONE}/review")
def send_report_for_reading(report_id: str, body: SentReport, reports: ReportsDep) -> DeskReport:
    return reports.send_for_reading(report_id, body.version, body.pictures)


@router.post(f"{ONE}/approve")
def approve_report(report_id: str, body: SeenReport, reports: ReportsDep, user: UserDep) -> DeskReport:
    return reports.approve(report_id, body.version, user.name, user.role, user.approves_own)


@router.post(f"{ONE}/draft")
def draft_report(report_id: str, body: SeenReport, reports: ReportsDep, user: UserDep, start: StartDep) -> DeskReport:
    """ARP writes what is open or unchecked, then looks for contradictions; `code.drafting` says how far it is."""
    return reports.draft(report_id, body.version, user.name, start)


@router.post(f"{ONE}/check")
def check_report(report_id: str, body: SeenReport, reports: ReportsDep, user: UserDep, start: StartDep) -> DeskReport:
    """ARP looks for contradictions and writes no text."""
    return reports.draft(report_id, body.version, user.name, start, only_check=True)


@router.post(f"{ONE}/notes")
def decide_on_notes(report_id: str, body: DecidedNotes, reports: ReportsDep, user: UserDep) -> DeskReport:
    return reports.decide(report_id, body, user.name)


@router.post(f"{ONE}/draft/stop")
def stop_report_draft(report_id: str, reports: ReportsDep, run_store: RunStore = Depends(get_run_store)) -> DeskReport:
    return reports.stop(report_id, JobManager(run_store).mark_cancelled)


@router.post(f"{ONE}/sign")
def sign_report(report_id: str, body: ReportSignatureIn, reports: ReportsDep, user: UserDep) -> DeskReport:
    return reports.sign(report_id, body, user.role)


@router.post(f"{ONE}/send-back")
def send_report_back(report_id: str, body: ReportSendBackIn, reports: ReportsDep) -> DeskReport:
    return reports.send_back(report_id, body.reason)


@router.post(f"{ONE}/new-version", status_code=201)
def new_report_version(report_id: str, reports: ReportsDep, user: UserDep) -> DeskReport:
    return reports.new_version(report_id, user.name)


@router.get(f"{ONE}/pictures")
def get_report_pictures(report_id: str, reports: ReportsDep) -> list[ReportPicture]:
    """The charts of a report that was sent, as they were read."""
    return reports.pictures(report_id)


@router.post(f"{ONE}/file", response_class=Response, responses=FILES)
def post_report_file(report_id: str, body: DrawnReport, reports: ReportsDep) -> Response:
    """The file of a draft with charts, which only the browser can draw."""
    return _file(report_id, reports, body.format, body.pictures)


@router.get(f"{ONE}/file", response_class=Response, responses=FILES)
def get_report_file(report_id: str, reports: ReportsDep, format: Format = "docx") -> Response:
    return _file(report_id, reports, format, [])


@router.get(f"{ONE}/slides")
def get_report_slides(report_id: str, reports: ReportsDep, audience: Annotated[Audience, Query(alias="for")] = "board") -> ReportSlides:
    """What each slide says: for the governing body that approves the report, or for clients."""
    return ReportSlides(slides=reports.slides(report_id, audience)[1])


@router.post(f"{ONE}/slides", response_class=Response, responses={200: {"content": {MEDIA["pptx"]: {}}}})
def post_report_slides(report_id: str, body: DrawnSlides, reports: ReportsDep, audience: Annotated[Audience, Query(alias="for")] = "board") -> Response:
    """The slides as PowerPoint. The browser draws the charts of a draft."""
    try:
        from arp.reporting.standard.engagement_slides import slides_pptx
    except ImportError as exc:
        raise HTTPException(503, REPORTING_EXTRA) from exc
    report, slides, pictures = reports.for_slides(report_id, audience, body.pictures)
    data = slides_pptx(slides, pictures, "" if report.code.signature else DRAFT)
    return download(data, "pptx", f"{report.title}, {'governing body' if audience == 'board' else 'clients'}")


def _file(report_id: str, reports: Reports, format: str, drawn: list[ReportPicture]) -> Response:
    report, pictures = reports.for_file(report_id, drawn)
    if format not in FORMATS.get(report.kind, ("docx", "pdf")):
        raise HTTPException(422, "The ICSWG questionnaire is an Excel file, the VOICE influence report is PDF, PowerPoint or Excel, the other reports are Word or PDF.")
    content = voice_influence(report, today(), format) if report.kind == "voice" else engagement_report(report, today(), pictures)
    return released_file(prepare(content, format), format, report.title)
