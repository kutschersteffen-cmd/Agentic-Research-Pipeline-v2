"""Download an agent answer as Word, PowerPoint, Excel or PDF (spec answer-export).

The body is the turn's payload (`TurnExportRequest`); the file builders are in `arp.agent`."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from arp.agent import answer_export
from arp.agent.answer_files import MEDIA, FileFormat, render_answer
from arp.api.auth import Principal, current_user
from arp.api.routers.agent import TurnExportRequest

router = APIRouter(prefix="/api/agent", tags=["agent"])
LegacyFileFormat = Literal["docx", "xlsx", "pptx", "pdf"]


def _export_response(fmt: FileFormat, req: TurnExportRequest) -> Response:
    try:
        body = render_answer(fmt, req.model_dump(exclude={"allow_blocked"}), allow_blocked=req.allow_blocked)
    except answer_export.DisclosureBlockedError as exc:
        raise HTTPException(status_code=422, detail={"message": str(exc), "scan": exc.scan.to_dict()}) from exc
    headers = {
        "Content-Disposition": f'attachment; filename="arp-answer.{fmt}"',
        "X-Content-Type-Options": "nosniff",
    }
    if fmt == "html":
        headers["Content-Security-Policy"] = "sandbox"
    return Response(body, media_type=MEDIA[fmt], headers=headers)


@router.post("/turns/export/{fmt}")
def export_turn(fmt: LegacyFileFormat, req: TurnExportRequest, _principal: Principal = Depends(current_user)) -> Response:
    """The answer as Word, PowerPoint, Excel, or PDF; the disclosure guard answers 422 as for the Word export."""
    return _export_response(fmt, req)


@router.post("/turns/deliverable/{fmt}")
def export_turn_deliverable(fmt: FileFormat, req: TurnExportRequest, _principal: Principal = Depends(current_user)) -> Response:
    """Universal 8-format deliverable export (docx, xlsx, pptx, pdf, md, html, csv, json) with disclosure guard."""
    return _export_response(fmt, req)


@router.get("/output-formats")
def list_output_formats(_principal: Principal = Depends(current_user)) -> dict:
    """Canonical ARP Agent output formats, section templates, deck presets, and ARP dashboard chart catalog."""
    from arp.agent import output_formats

    return output_formats.catalog_payload()
