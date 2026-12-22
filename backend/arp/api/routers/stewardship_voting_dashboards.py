"""Custom voting dashboards and their exports (spec voting-dashboards, slice D). The figures of a widget come from
`/votes/stats`; the browser sends the rows and the chart picture of a widget for the export."""

from __future__ import annotations

import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from arp.api.auth import current_user
from arp.api.deps import settings_dep
from arp.config import Settings
from arp.db.session import require_dsn
from arp.domains.stewardiq import vote_dashboard_files, vote_dashboards
from arp.domains.stewardiq.vote_dashboards import Dashboard, DashboardIn, DashboardItem

router = APIRouter(prefix="/api/stewardship/voting/votes/dashboards", tags=["stewardship"], dependencies=[Depends(current_user)])
_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _id(dashboard_id: str) -> str:
    if not _ID.match(dashboard_id):
        raise HTTPException(422, "A dashboard id is 1 to 64 letters, digits, - or _")
    return dashboard_id


@router.get("", response_model=list[DashboardItem])
def list_dashboards(settings: Settings = Depends(settings_dep)) -> list[dict]:
    return vote_dashboards.listing(require_dsn(settings))


@router.post("/export/{fmt}")
async def export_dashboard(fmt: Literal["xlsx", "pptx", "docx", "pdf"], request: Request) -> Response:
    """A dashboard, or one widget (a body of one widget), as a file."""
    return await export_file(fmt, request)


async def export_file(fmt: Literal["xlsx", "pptx", "docx", "pdf"], request: Request) -> Response:
    """The file of a posted `ExportBody`; the portfolio workspace exports through it too. 413 above 25 MB, 422 above
    30 widgets or the rows and columns the format takes."""
    limit = vote_dashboard_files.MAX_BODY_BYTES
    if int(request.headers.get("content-length") or 0) > limit or len(raw := await request.body()) > limit:
        raise HTTPException(413, "The export is too large; leave out widgets or rows.")
    try:
        body = vote_dashboard_files.ExportBody.model_validate_json(raw)
        content = await run_in_threadpool(vote_dashboard_files.render, body, fmt)
    except ValidationError as exc:
        raise HTTPException(422, exc.errors(include_url=False, include_context=False, include_input=False)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    name = re.sub(r"[^a-z0-9]+", "-", body.title.lower()).strip("-") or "dashboard"
    return Response(content, media_type=vote_dashboard_files.MEDIA[fmt], headers={"Content-Disposition": f'attachment; filename="{name}.{fmt}"'})


@router.get("/{dashboard_id}", response_model=Dashboard)
def get_dashboard(dashboard_id: str, settings: Settings = Depends(settings_dep)) -> dict:
    doc = vote_dashboards.repo(require_dsn(settings)).get(_id(dashboard_id))
    if doc is None:
        raise HTTPException(404, "No such dashboard")
    return {"id": dashboard_id, **doc}


@router.put("/{dashboard_id}", response_model=Dashboard)
def put_dashboard(dashboard_id: str, body: DashboardIn, settings: Settings = Depends(settings_dep)) -> dict:
    vote_dashboards.repo(require_dsn(settings)).put(_id(dashboard_id), body.model_dump(mode="json"))
    return {"id": dashboard_id, **body.model_dump(mode="json")}


@router.delete("/{dashboard_id}", status_code=204)
def delete_dashboard(dashboard_id: str, settings: Settings = Depends(settings_dep)) -> Response:
    if not vote_dashboards.repo(require_dsn(settings)).delete(_id(dashboard_id)):
        raise HTTPException(404, "No such dashboard")
    return Response(status_code=204)
