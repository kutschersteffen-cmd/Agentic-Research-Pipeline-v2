"""Download an agent answer as Word, PowerPoint, Excel or PDF (spec answer-export).

The body is the turn's payload (`TurnExportRequest`); the file builders are in `arp.agent`."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from arp.agent import answer_export
from arp.agent.answer_files import render_turn_pptx, render_turn_xlsx
from arp.agent.export_docx import render_turn_docx
from arp.api.auth import Principal, current_user
from arp.api.routers.agent import TurnExportRequest
from arp.compliance.disclosure_guard import DisclosureScanResult

router = APIRouter(prefix="/api/agent", tags=["agent"])

_MEDIA = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "pdf": "application/pdf",
}


def _render_pdf(payload: dict, scan: DisclosureScanResult) -> bytes:
    from arp.reporting import browser  # reporting extra, imported when a PDF is asked for

    names = answer_export.company_names(payload.get("result"))
    return browser.print_a4_pdf(answer_export.answer_html(payload, names, scan))


@router.post("/turns/export/{fmt}")
def export_turn(fmt: Literal["docx", "xlsx", "pptx", "pdf"], req: TurnExportRequest, _principal: Principal = Depends(current_user)) -> Response:
    """The answer as one file; the disclosure guard answers 422 as for the Word export."""
    payload = req.model_dump()
    try:
        scan = answer_export.checked_scan(payload, allow_blocked=req.allow_blocked)  # before any file is built
    except answer_export.DisclosureBlockedError as exc:
        raise HTTPException(status_code=422, detail={"message": str(exc), "scan": exc.scan.to_dict()}) from exc
    payload = answer_export.with_earlier_reads(payload)
    build = {
        "docx": lambda: render_turn_docx(payload, allow_blocked=req.allow_blocked),
        "xlsx": lambda: render_turn_xlsx(payload),
        "pptx": lambda: render_turn_pptx(payload),
        "pdf": lambda: _render_pdf(payload, scan),
    }
    return Response(build[fmt](), media_type=_MEDIA[fmt], headers={"Content-Disposition": f'attachment; filename="arp-answer.{fmt}"'})
