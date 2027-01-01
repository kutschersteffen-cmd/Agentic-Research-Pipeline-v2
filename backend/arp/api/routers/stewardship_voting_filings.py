"""Loading the filings of a meeting, the page that shows them, the memo, the log and the CSV (spec proxy-desk-rules-builder, slice 3).
Everything that changes something needs `analyst`; the reads are open to a signed-in viewer."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, model_validator

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import get_edgar_source, settings_dep
from arp.api.routers.standard_reports import MEDIA, released_file
from arp.api.routers.stewardship_voting import POLICY, _run
from arp.config import Settings
from arp.db.session import require_dsn
from arp.domains.stewardiq import vote_builder, vote_filings, vote_gaps, vote_log, vote_store, vote_views
from arp.domains.stewardiq.vote_workflow import VoteRefused
from arp.ingestion.edgar import EdgarDocumentSource
from arp.job_runtime.jobs import enqueue, settings_patch
from arp.reporting.standard.content import prepare
from arp.reporting.standard.vote_memo import memo_content
from arp.stewardship import voting_policies
from arp.stewardship.config_store import PolicyStore

router = APIRouter(prefix="/api/stewardship/voting", tags=["stewardship"])

DEFAULT_LOG = 100


class FilingsLoadIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticker: str | None = None
    meeting_id: str | None = None

    @model_validator(mode="after")
    def _one(self) -> FilingsLoadIn:
        if bool(self.ticker) == bool(self.meeting_id):
            raise ValueError("Give a ticker or a meeting id")
        return self


class FilingsLoaded(BaseModel):
    meeting_id: str
    status: Literal["queued", "running", "done", "failed", "none"]


class FilingsStep(BaseModel):
    status: Literal["pending", "running", "done", "failed"]
    message: str | None
    at: str | None


class FilingDocument(BaseModel):
    form: str
    document_id: str | None
    title: str | None
    filed_at: str | None
    url: str | None = None  # where the filing can be read, when it is known


class FilingsLog(BaseModel):
    meeting_id: str
    company: str | None
    status: Literal["queued", "running", "done", "failed", "none"]
    steps: dict[str, FilingsStep]
    documents: list[FilingDocument]
    started_by: str | None
    queued_at: str | None
    finished_at: str | None
    error: str | None


class LaterFiling(BaseModel):
    accession: str
    form: str
    filed_at: str
    items: str | None
    url: str | None
    checked: bool
    checked_by: str | None
    checked_at: str | None


class LaterFilings(BaseModel):
    filings: list[LaterFiling]


class LaterCheckIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    checked: bool


class QuarterFigures(BaseModel):
    label: str
    revenue: float | None
    revenue_change_pct: float | None


class YearFigures(BaseModel):
    year: int
    ceo_pay: float | None
    tsr_pct: float | None
    peer_tsr_pct: float | None


class MeetingFigures(BaseModel):
    fiscal_year: int | None
    revenue: float | None
    revenue_change_pct: float | None
    operating_income: float | None
    net_income: float | None
    quarter: QuarterFigures | None
    tsr_pct: float | None
    peer_tsr_pct: float | None
    series: list[YearFigures]


class CeoPayArgus(BaseModel):
    run_id: str
    item_key: str
    value: float | None


class MeetingKeyFigures(BaseModel):
    independence_pct: float | None
    women_pct: float | None
    ceo_pay: float | None
    ceo_pay_argus: CeoPayArgus | None
    ceo_pay_change_pct: float | None
    ceo_pay_ratio: float | None
    chair_ceo_combined: bool | None
    chair_ceo_fact_id: str | None
    prior_say_on_pay_support_pct: float | None
    auditor: str | None
    auditor_tenure_years: float | None
    non_audit_fee_pct: float | None


class UnplacedFinding(BaseModel):
    model_config = ConfigDict(extra="allow")
    kind: str
    meeting_id: str | None = None


class MeetingProfile(BaseModel):
    company: str
    ticker: str | None
    cik: str | None
    sector: str | None
    meeting_date: datetime | None
    record_date: date | None
    filings: list[FilingDocument]
    later_filings: list[LaterFiling]
    figures: MeetingFigures | None
    key_figures: MeetingKeyFigures
    summary: str | None
    unplaced: list[UnplacedFinding]
    kept: list[UnplacedFinding]


class MeetingMemo(BaseModel):
    text: str


class VoteLogEntry(BaseModel):
    at: str
    by: str
    action: Literal["FILINGS_LOADED", "FILING_CHECKED", "EVALUATED", "RATED", "RATING_REMOVED", "FACT_CHECKED", "VALUE_ENTERED", "COMMITTEES_ENTERED", "CRITERION", "POLICY", "FROZEN"]
    company: str | None
    detail: str


class VoteLog(BaseModel):
    entries: list[VoteLogEntry]
    next: str | None


# --- Loading -----------------------------------------------------------------------------------------------------


def _log_view(settings: Settings, meeting_id: str) -> dict:
    dsn = require_dsn(settings)
    doc = vote_filings.log_of(dsn, meeting_id) or {**vote_filings.empty(meeting_id), "status": "none"}
    return {**{k: doc.get(k) for k in ("meeting_id", "status", "steps", "documents", "started_by", "queued_at", "finished_at", "error")}, "company": _run(settings, lambda s: vote_views.company_of(s, vote_store._meeting(s, meeting_id))["company"])}


def _unfrozen(settings: Settings, meeting_id: str) -> None:
    """404 for an unknown meeting, 409 for a frozen one: its figures, facts and filing list stay as they were frozen."""
    _run(settings, lambda s: (vote_store._meeting(s, meeting_id), vote_builder.require_unfrozen(s, meeting_id)))


@router.post("/filings/load", response_model=FilingsLoaded, status_code=202)
async def post_filings_load(
    body: FilingsLoadIn, response: Response, settings: Settings = Depends(settings_dep), source: EdgarDocumentSource = Depends(get_edgar_source),
    principal: Principal = Depends(require_role("analyst")),
) -> dict:  # fmt: skip
    """Queue the loading of the filings of a meeting (job `vote_filings`); 200 when it is loaded or running already."""
    dsn = require_dsn(settings)
    meeting_id = body.meeting_id
    if body.ticker:
        try:
            meeting_id = await vote_filings.find_meeting(dsn, source, body.ticker.strip())
        except httpx.HTTPError:
            raise HTTPException(502, vote_gaps.NO_EDGAR) from None
        if meeting_id is None:
            raise HTTPException(404, f"No annual meeting found for {body.ticker.strip().upper()}. No values are filled in.")
    _run(settings, lambda s: vote_store._meeting(s, meeting_id))
    if vote_filings.is_loaded(dsn, meeting_id):
        response.status_code = 200
        return {"meeting_id": meeting_id, "status": "done"}
    _unfrozen(settings, meeting_id)
    try:
        vote_filings.queue(dsn, meeting_id, principal.user_id)
    except vote_filings.AlreadyRunning:
        response.status_code = 200
        return {"meeting_id": meeting_id, "status": vote_filings.log_of(dsn, meeting_id)["status"]}
    try:
        enqueue(dsn, "vote_filings", {"meeting_id": meeting_id, "actor": principal.user_id, "role": principal.role, "settings": settings_patch(settings)})
    except Exception:  # no job: nothing would ever end the load
        vote_filings.fail(dsn, meeting_id, "The load could not be started")
        raise
    return {"meeting_id": meeting_id, "status": "queued"}


@router.get("/filings", response_model=list[FilingsLog])
def get_filings(status: Literal["active"] = "active", settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> list[dict]:
    """The loads that run or have failed, newest first."""
    dsn = require_dsn(settings)
    docs = [d for d in vote_filings.logs(dsn) if d["status"] in (*vote_filings.ACTIVE, "failed")]
    return [_log_view(settings, d["meeting_id"]) for d in sorted(docs, key=lambda d: d["queued_at"] or "", reverse=True)]


@router.get("/meetings/{meeting_id}/filings", response_model=FilingsLog)
def get_meeting_filings(meeting_id: str, settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    _run(settings, lambda s: vote_store._meeting(s, meeting_id))
    return _log_view(settings, meeting_id)


# --- Later filings -----------------------------------------------------------------------------------------------


@router.post("/meetings/{meeting_id}/later-filings", response_model=LaterFilings)
async def post_later_filings(
    meeting_id: str, settings: Settings = Depends(settings_dep), source: EdgarDocumentSource = Depends(get_edgar_source),
    principal: Principal = Depends(require_role("analyst")),
) -> dict:  # fmt: skip
    """The filings filed after the proxy statement, fetched anew; the checks stay."""
    try:
        _unfrozen(settings, meeting_id)
        return {"filings": await vote_filings.fetch_later(require_dsn(settings), source, meeting_id, principal.user_id)}
    except vote_store.NotFound as e:
        raise HTTPException(404, str(e)) from None
    except VoteRefused as e:
        raise HTTPException(e.status, e.message) from None


@router.put("/meetings/{meeting_id}/later-filings/{accession}", response_model=LaterFilings)
def put_later_filing(meeting_id: str, accession: str, body: LaterCheckIn, settings: Settings = Depends(settings_dep), principal: Principal = Depends(require_role("analyst"))) -> dict:
    """Mark a later filing as read, or take it back; who and when are kept."""
    _unfrozen(settings, meeting_id)
    try:
        return {"filings": vote_filings.check_later(require_dsn(settings), meeting_id, accession, body.checked, principal.user_id)}
    except vote_store.NotFound as e:
        raise HTTPException(404, str(e)) from None


# --- What the page shows -----------------------------------------------------------------------------------------


@router.get("/meetings/{meeting_id}/profile", response_model=MeetingProfile)
def get_profile(meeting_id: str, settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    return _run(settings, vote_views.profile, meeting_id)


@router.get("/meetings/{meeting_id}/memo", response_model=MeetingMemo)
def get_memo(meeting_id: str, version: int | None = Query(None, ge=0), settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    """The one-page memo under a policy version (default: the active one), from stored values; no model."""
    store = PolicyStore(require_dsn(settings))
    active = store.active_version(POLICY)
    version = active if version is None else version
    if version is None:
        raise HTTPException(404, "No policy version is active")
    if version not in {v["version"] for v in store.versions(POLICY)}:
        raise HTTPException(404, f"Unknown version {version}")
    name = voting_policies.HOUSE if version == active else store.names(POLICY).get(version, voting_policies.HOUSE)
    return {"text": _run(settings, vote_views.memo, meeting_id, store.content(POLICY, version), f"{name}, version {version}", version)}


@router.get("/meetings/{meeting_id}/memo/file", response_class=Response, responses={200: {"content": {MEDIA[f]: {} for f in ("docx", "pdf")}}})
def get_memo_file(
    meeting_id: str, format: Literal["docx", "pdf"] = "docx", version: int | None = Query(None, ge=0), settings: Settings = Depends(settings_dep), user: Principal = Depends(current_user)
) -> Response:
    """The memo as a Word file or a PDF."""
    memo = get_memo(meeting_id, version, settings, user)["text"]
    company = _run(settings, vote_views.profile, meeting_id)["company"]
    return released_file(prepare(memo_content(company, memo, datetime.now(UTC).date()), format), format, f"{company} proxy research memo")


@router.get("/log", response_model=VoteLog)
def get_log(company: str | None = None, limit: int = DEFAULT_LOG, before: str | None = None, settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> dict:
    """Who did what and when, newest first, put together from what is stored."""
    try:
        return _run(settings, vote_log.entries, require_dsn(settings), company, limit, before)
    except ValueError:
        raise HTTPException(422, "Unknown cursor") from None


@router.get("/recommendations.csv", response_class=Response)
def get_csv(meeting_id: str | None = None, settings: Settings = Depends(settings_dep), _: Principal = Depends(current_user)) -> Response:
    text = _run(settings, vote_views.recommendations_csv, meeting_id)
    return Response(text.encode("utf-8"), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="recommendations.csv"'})
