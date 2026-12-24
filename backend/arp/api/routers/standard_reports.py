"""Standard reports (spec fast-rfp-and-reports, slice 3): four fixed reports as PowerPoint, Word, PDF or Excel, built by code
while the user waits. Registered before the report builder's `/api/reports/{report_id}` routes."""

from __future__ import annotations

import logging
import re
from dataclasses import asdict
from datetime import date
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from arp.api import report_inputs
from arp.api.auth import Principal, current_user
from arp.api.deps import get_flow_store, get_portfolio_store, get_run_store, settings_dep
from arp.argus.flows import FlowStore
from arp.config import Settings
from arp.db.runs import RunStore
from arp.db.session import require_dsn
from arp.reporting.standard.content import ReportContent, prepare, with_closing

router = APIRouter(prefix="/api/reports/standard", tags=["reporting"])
log = logging.getLogger(__name__)
MAX_MISSES = 20
REPORTING_EXTRA = "Reports need the reporting extra: pip install 'arp[reporting]'."

Format = Literal["pptx", "docx", "pdf", "xlsx"]
MEDIA = {
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
ZIP = "application/zip"
# report id -> (title, scope fields as (name, label, required)); a report reads only the fields it lists
REPORTS = {
    "stewardship": ("Stewardship", [("year", "Year", True)]),
    "voting-season": ("Voting season", [("year", "Year", True), ("fund", "Fund", False)]),
    "company": ("Company", [("company", "Company", True)]),
    "project-results": ("Project results", [("project", "Project", True), ("addon", "Add-on", False), ("sector", "Sector", False)]),
}


class ScopeField(BaseModel):
    name: str
    label: str
    required: bool


class ReportInfo(BaseModel):
    id: str
    title: str
    formats: list[str]
    scope: list[ScopeField]


class Scope(BaseModel):
    year: int | None = Field(None, ge=1900, le=2100)
    fund: str | None = None
    company: str | None = None
    project: str | None = None
    addon: str | None = None
    sector: str | None = None


class Request(BaseModel):
    format: Format
    scope: Scope = Scope()
    one_page: bool = Field(False, description="Only for `company`: the one-page fact sheet instead of the long report.")


@router.get("")
def list_reports() -> list[ReportInfo]:
    return [ReportInfo(id=i, title=t, formats=list(MEDIA), scope=[ScopeField(name=n, label=lb, required=r) for n, lb, r in f]) for i, (t, f) in REPORTS.items()]


def _content(report: str, scope: Scope, settings: Settings, run_store: RunStore, flows: FlowStore, holdings, one_page: bool) -> ReportContent:
    today, dsn = date.today(), require_dsn(settings)
    if report == "stewardship":
        return report_inputs.stewardship_report(dsn, scope.year, today)
    if report == "voting-season":
        return report_inputs.voting_report(dsn, scope.year, scope.fund or None, today)
    if report == "company":
        return report_inputs.company_report(dsn, scope.company, today, holdings, one_page)
    return report_inputs.project_report_content(scope.project, scope.addon or None, scope.sector or None, run_store, flows, today)


def _render(fmt: str, content: ReportContent) -> bytes:
    """The file in `fmt`. The writers need the optional `reporting` extra (python-pptx), so they are imported when a file is asked for."""
    try:
        from arp.reporting.standard import deck, docx, fact_sheet_files, running_text, xlsx
    except ImportError as exc:
        raise HTTPException(503, REPORTING_EXTRA) from exc
    if content.one_page and fmt != "xlsx":  # the Excel file is one sheet either way
        return fact_sheet_files.render(fmt, content)
    if content.running_text and fmt == "pdf":
        return running_text.render_pdf(content)
    return {"pptx": deck.render_pptx, "docx": docx.render, "pdf": deck.render_pdf, "xlsx": xlsx.render}[fmt](content)


def _for_slides(content: ReportContent) -> ReportContent:
    try:
        from arp.reporting.standard.running_text import for_slides
    except ImportError as exc:  # the same extra as the writers
        raise HTTPException(503, REPORTING_EXTRA) from exc
    return for_slides(content)


def _misses(data: bytes, fmt: str, content: ReportContent) -> list:
    try:
        from arp.reporting.standard import fact_sheet_files, release_check, running_text
    except ImportError as exc:  # the same extra as the writers
        raise HTTPException(503, REPORTING_EXTRA) from exc
    if content.running_text and fmt == "pdf":
        return running_text.check_pdf(data, content)
    return (fact_sheet_files if content.one_page and fmt != "xlsx" else release_check).check(data, fmt, content)


def released_file(content: ReportContent, fmt: str, name: str) -> Response:
    """The file as a download called `<name>.<fmt>`, or 409 when it does not say what `content` says."""
    if content.running_text and fmt == "pptx":
        content = _for_slides(content)
    data = _render(fmt, content)
    if misses := _misses(data, fmt, content):  # nothing is sent that the data does not say
        log.error("report %s not released: %d misses, first %s", fmt, len(misses), [(m.where, m.reason) for m in misses[:MAX_MISSES]])  # no text: a note may be confidential
        return JSONResponse({"detail": f"The report was not released: {len(misses)} figures do not match the data.", "misses": [asdict(m) for m in misses[:MAX_MISSES]]}, 409)
    return download(data, fmt, name)


def download(data: bytes, fmt: str, name: str) -> Response:
    """`data` as a download called `<name>.<fmt>`."""
    filename = f"{name}.{fmt}"
    disposition = f'attachment; filename="{filename}"'
    if not filename.isascii() or '"' in filename or "\\" in filename:  # headers are latin-1
        fallback = re.sub(r'[^ -~]|["\\]', "_", filename)
        disposition = f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename)}"
    return Response(data, media_type=ZIP if fmt == "zip" else MEDIA[fmt], headers={"Content-Disposition": disposition})


@router.post("/{report}")
def post_report(
    report: str, body: Request, settings: Settings = Depends(settings_dep), run_store: RunStore = Depends(get_run_store),
    flows: FlowStore = Depends(get_flow_store), portfolios=Depends(get_portfolio_store), user: Principal = Depends(current_user),
) -> Response:
    if report not in REPORTS:
        raise HTTPException(404, "Unknown report.")
    for name, _, required in REPORTS[report][1]:
        if required and getattr(body.scope, name) in (None, ""):
            raise HTTPException(422, f"The scope needs `{name}`.")
    holdings = portfolios if "holdings_reader" in user.roles else None  # weights are holdings: no grant, no `Held in`
    content = with_closing(prepare(_content(report, body.scope, settings, run_store, flows, holdings, body.one_page), body.format))
    return released_file(content, body.format, report)
