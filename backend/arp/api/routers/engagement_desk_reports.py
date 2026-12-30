"""The Engagement Desk (spec `engagement-desk`, slice 8): reports, from draft to approved, and their files. Reading needs a
viewer and changing an analyst, through the router-level `authorize`."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from arp.api.auth import Principal, current_user
from arp.api.routers.engagement_desk import DeskUser
from arp.api.routers.standard_reports import MEDIA, released_file
from arp.domains.stewardiq.desk.engagement_actions import Text
from arp.domains.stewardiq.desk.engagements import today
from arp.domains.stewardiq.desk.reports import ChangedReport, DeskReport, NewReport, ReportLine, Reports, ReportSignatureIn
from arp.reporting.standard.content import prepare
from arp.reporting.standard.engagement_report import engagement_report
from arp.reporting.standard.voice_influence import voice_influence

router = APIRouter(prefix="/api/engagement/desk/reports", tags=["engagement"])
ONE = "/{report_id}"
FORMATS = {"icswg": ("xlsx",), "voice": ("pdf", "pptx", "xlsx")}


class SeenReport(BaseModel):
    version: int  # the one the caller saw


class ReportSendBackIn(BaseModel):
    reason: Text


def _reports(user: DeskUser = Depends()) -> Reports:
    return Reports(user.dsn, user.sees_holdings)


ReportsDep = Annotated[Reports, Depends(_reports)]
UserDep = Annotated[Principal, Depends(current_user)]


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
def send_report_for_reading(report_id: str, body: SeenReport, reports: ReportsDep) -> DeskReport:
    return reports.send_for_reading(report_id, body.version)


@router.post(f"{ONE}/approve")
def approve_report(report_id: str, body: SeenReport, reports: ReportsDep, user: UserDep) -> DeskReport:
    return reports.approve(report_id, body.version, user.name, user.role, user.approves_own)


@router.post(f"{ONE}/sign")
def sign_report(report_id: str, body: ReportSignatureIn, reports: ReportsDep, user: UserDep) -> DeskReport:
    return reports.sign(report_id, body, user.role)


@router.post(f"{ONE}/send-back")
def send_report_back(report_id: str, body: ReportSendBackIn, reports: ReportsDep) -> DeskReport:
    return reports.send_back(report_id, body.reason)


@router.post(f"{ONE}/new-version", status_code=201)
def new_report_version(report_id: str, reports: ReportsDep, user: UserDep) -> DeskReport:
    return reports.new_version(report_id, user.name)


@router.get(f"{ONE}/file", response_class=Response, responses={200: {"content": {MEDIA[f]: {} for f in ("docx", "pdf", "pptx", "xlsx")}}})
def get_report_file(report_id: str, reports: ReportsDep, format: Literal["docx", "pdf", "pptx", "xlsx"] = "docx") -> Response:
    report = reports.get(report_id)
    if format not in FORMATS.get(report.kind, ("docx", "pdf")):
        raise HTTPException(422, "The ICSWG questionnaire is an Excel file, the VOICE influence report is PDF, PowerPoint or Excel, the other reports are Word or PDF.")
    content = voice_influence(report, today(), format) if report.kind == "voice" else engagement_report(report, today())
    return released_file(prepare(content, format), format, report.title)
