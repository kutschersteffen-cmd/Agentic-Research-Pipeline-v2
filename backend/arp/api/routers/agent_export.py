"""Download an agent answer as Word, PowerPoint, Excel or PDF (spec answer-export).

The body is the turn's payload (`TurnExportRequest`); the file builders are in `arp.agent`."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from arp.agent import answer_export
from arp.agent.answer_files import MEDIA, FileFormat, render_answer
from arp.api.auth import Principal, current_user
from arp.api.routers.agent import TurnExportRequest

router = APIRouter(prefix="/api/agent", tags=["agent"])


@router.post("/turns/export/{fmt}")
def export_turn(fmt: FileFormat, req: TurnExportRequest, _principal: Principal = Depends(current_user)) -> Response:
    """The answer as one file; the disclosure guard answers 422 as for the Word export."""
    try:
        body = render_answer(fmt, req.model_dump(exclude={"allow_blocked"}), allow_blocked=req.allow_blocked)
    except answer_export.DisclosureBlockedError as exc:
        raise HTTPException(status_code=422, detail={"message": str(exc), "scan": exc.scan.to_dict()}) from exc
    return Response(body, media_type=MEDIA[fmt], headers={"Content-Disposition": f'attachment; filename="arp-answer.{fmt}"'})
