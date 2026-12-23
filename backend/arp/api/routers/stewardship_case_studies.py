"""Engagement case studies (spec engagement-case-studies): one page per engagement, edited and released by two people."""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from arp.api.auth import ROLE_RANK, Principal, current_user, require_role
from arp.api.deps import get_engagement_store
from arp.domains.stewardiq.public import ApprovalRefused, CaseStudies, case_study_document, case_study_files
from arp.storage.postgres_engagement_store import PostgresEngagementStore as EngagementStore

MEDIA = {
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
}
FileFormat = Literal["pptx", "docx", "pdf"]
router = APIRouter(prefix="/api/stewardship/case-studies", tags=["stewardship"])
# The collection is a POST that only reads: it sits apart so that the router-wide "a change needs an analyst" does not hold it (viewer and up).
collection_router = APIRouter(prefix="/api/stewardship/case-studies", tags=["stewardship"])
Part = Literal["theme", "reason", "goal", "result", "next_step"]


def _service(engagements: EngagementStore = Depends(get_engagement_store)) -> CaseStudies:
    return CaseStudies(engagements.dsn, engagements)


class CaseStudyFigure(BaseModel):
    field_id: str = Field(min_length=1)
    basis: str = ""
    year_from: int
    year_to: int


class CaseStudyEdit(BaseModel):
    version: int = Field(ge=0, description="0 before the first save; the one the person edited")
    texts: dict[Part, str | None] = Field(default_factory=dict, description="A part left out stays; null goes back to the record")
    figure: CaseStudyFigure | None = Field(default=None, description="Left out: unchanged; null: no figure")


class CaseStudyRelease(BaseModel):
    content_sha256: str
    anonymous: bool = False
    identity_checked: bool = False


class CaseStudyWithdraw(BaseModel):
    anonymous: bool = False


class CollectionItem(BaseModel):
    issue_id: str
    anonymous: bool = False


class Collection(BaseModel):
    items: list[CollectionItem]
    format: FileFormat


def _file_response(make) -> Response:
    try:
        data, name = make()
    except case_study_files.FileRefused as exc:
        if exc.status == 409 and exc.misses:
            return JSONResponse({"detail": exc.detail, "misses": exc.misses}, status_code=409)
        raise HTTPException(exc.status, exc.detail) from exc
    return Response(
        data, media_type=MEDIA[name.rsplit(".", 1)[1]], headers={"Content-Disposition": f'attachment; filename="{name}"'}
    )


def _unknown(exc: LookupError) -> HTTPException:
    return HTTPException(404, "Unknown engagement")


@router.get("")
def list_case_studies(_: Principal = Depends(current_user), service: CaseStudies = Depends(_service)) -> list[dict]:
    return service.list()


@collection_router.post("/collection", response_class=Response, responses={200: {"content": {t: {} for t in MEDIA.values()}}})
def download_collection(
    body: Collection, _: Principal = Depends(current_user), service: CaseStudies = Depends(_service)
) -> Response:
    items = [(i.issue_id, i.anonymous) for i in body.items]
    return _file_response(lambda: case_study_files.collection_file(service, items, body.format, today=date.today()))


@router.get("/{company_id}/{issue_id}")
def get_case_study(company_id: str, issue_id: str, _: Principal = Depends(current_user), service: CaseStudies = Depends(_service)) -> dict:
    try:
        return service.get(company_id, issue_id)
    except LookupError as exc:
        raise _unknown(exc) from exc


@router.get(
    "/{company_id}/{issue_id}/file", response_class=Response, responses={200: {"content": {t: {} for t in MEDIA.values()}}}
)
def download_case_study(
    company_id: str, issue_id: str, format: FileFormat, anonymous: bool = False, draft: bool = False,
    principal: Principal = Depends(current_user), service: CaseStudies = Depends(_service),
) -> Response:  # fmt: skip
    if draft and ROLE_RANK[principal.role] < ROLE_RANK["analyst"]:
        raise HTTPException(403, "Requires role 'analyst' or higher for a draft")
    return _file_response(
        lambda: case_study_files.case_file(
            service, company_id, issue_id, format, anonymous=anonymous, draft=draft, today=date.today()
        )
    )


@router.put("/{company_id}/{issue_id}")
def edit_case_study(
    company_id: str,
    issue_id: str,
    body: CaseStudyEdit,
    principal: Principal = Depends(require_role("analyst")),
    service: CaseStudies = Depends(_service),
) -> dict:
    try:
        return service.edit(
            company_id, issue_id, principal.user_id, version=body.version, texts=body.texts,
            figure=body.figure.model_dump() if body.figure else None, figure_sent="figure" in body.model_fields_set,
        )  # fmt: skip
    except LookupError as exc:
        raise _unknown(exc) from exc
    except case_study_document.VersionConflict:
        return JSONResponse({"detail": "The case study was changed meanwhile", **service.get(company_id, issue_id)}, status_code=409)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/{company_id}/{issue_id}/release", responses={403: {"description": "Not an approver, or an author"}})
def release_case_study(
    company_id: str, issue_id: str, body: CaseStudyRelease, principal: Principal = Depends(current_user), service: CaseStudies = Depends(_service)
) -> dict:
    try:
        return service.release(
            company_id, issue_id, principal.user_id, principal.role, anonymous=body.anonymous, sha256=body.content_sha256,
            identity_checked=body.identity_checked, approves_own=principal.approves_own,
        )  # fmt: skip
    except LookupError as exc:
        raise _unknown(exc) from exc
    except case_study_document.StaleContent:
        return JSONResponse({"detail": "The content changed since you saw it"}, status_code=409)
    except ApprovalRefused as exc:
        raise HTTPException(403, str(exc)) from exc
    except case_study_document.HasProblems as exc:
        return JSONResponse({"detail": "The case study has problems", "problems": exc.problems}, status_code=409)
    except case_study_document.IdentityUnchecked as exc:
        raise HTTPException(422, "Nothing in the text points to the company: confirm it with identity_checked") from exc


@router.post("/{company_id}/{issue_id}/withdraw")
def withdraw_case_study(
    company_id: str, issue_id: str, body: CaseStudyWithdraw, _: Principal = Depends(require_role("approver")), service: CaseStudies = Depends(_service)
) -> dict:
    try:
        return service.withdraw(company_id, issue_id, anonymous=body.anonymous)
    except LookupError as exc:
        raise _unknown(exc) from exc
    except case_study_document.NothingReleased as exc:
        raise HTTPException(404, "Nothing released in that version") from exc
