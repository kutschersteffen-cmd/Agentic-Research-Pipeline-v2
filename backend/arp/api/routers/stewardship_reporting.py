from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends
from fastapi.responses import FileResponse

from arp.api.deps import get_engagement_store, get_stream_store
from arp.stewardship.client_report import build_pptx, client_report
from arp.stewardship.config_store import StreamStore
from arp.storage.postgres_engagement_store import PostgresEngagementStore as EngagementStore

router = APIRouter(prefix="/api/stewardship", tags=["stewardship"])


# --- Stewardship report (House Deck PPTX) ---


def _deck_response(build, data, filename: str, background: BackgroundTasks) -> FileResponse:
    """`build(data, path, pdf=False)` into a temp dir that is removed once the file is sent."""
    tmp = Path(tempfile.mkdtemp(prefix="arp_deck_"))
    try:
        path = build(data, tmp / filename, pdf=False)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    background.add_task(shutil.rmtree, tmp, ignore_errors=True)
    return FileResponse(
        path,
        filename=path.name,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )


@router.get("/report")
def get_house_report(
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> dict:
    return client_report(streams.root, "House programme", engagements.list_all())


@router.get("/report.pptx")
def get_house_report_pptx(
    background: BackgroundTasks,
    streams: StreamStore = Depends(get_stream_store),
    engagements: EngagementStore = Depends(get_engagement_store),
) -> FileResponse:
    """The house stewardship summary as a PowerPoint deck, rendered on request."""
    report = client_report(streams.root, "House programme", engagements.list_all())
    return _deck_response(build_pptx, report, "house-stewardship-report.pptx", background)
