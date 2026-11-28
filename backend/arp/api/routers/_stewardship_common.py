"""Shared helpers across the 6 decomposed StewardIQ domain routers (Feature F16)."""

from __future__ import annotations

import shutil
import tempfile
import uuid
from pathlib import Path

from fastapi import BackgroundTasks, HTTPException
from fastapi.responses import FileResponse

from arp.config import Settings
from arp.stewardship.policies import PolicyStore
from arp.stewardship.process import StreamStore, escalation_contexts, load_sample
from arp.storage.postgres_engagement_store import PostgresEngagementStore as EngagementStore

COALITION_ROLE_ALIASES: dict[str, str] = {
    "n/a (individual)": "N/A (Individual)",
    "solo": "N/A (Individual)",
    "individual": "N/A (Individual)",
    "lead engager": "Lead Engager",
    "lead": "Lead Engager",
    "co-lead": "Co-Lead",
    "colead": "Co-Lead",
    "active participant": "Active Participant",
    "supporting": "Active Participant",
    "participant": "Active Participant",
    "passive signatory": "Passive Signatory",
    "passive": "Passive Signatory",
    "signatory": "Passive Signatory",
}


def normalize_coalition_role(raw: str | None) -> str:
    """Normalize API coalition role aliases (e.g. Solo/Lead/Supporting) to canonical 5-value SQL enum."""
    key = (raw or "N/A (Individual)").strip().lower()
    mapped = COALITION_ROLE_ALIASES.get(key)
    if mapped is None:
        raise HTTPException(
            422,
            f"Invalid coalition_role {raw!r}; expected one of: N/A (Individual), Lead Engager, Co-Lead, Active Participant, Passive Signatory",
        )
    return mapped


def parse_company_uuid(raw: str) -> uuid.UUID:
    """Parse a canonical ``companies.id`` UUID path parameter or raise HTTP 422."""
    try:
        return uuid.UUID(raw)
    except ValueError as exc:
        raise HTTPException(422, f"Malformed company UUID: {raw!r}") from exc


def stream_or_404(streams: StreamStore, stream_id: str) -> dict:
    try:
        stream = streams.get(stream_id)
    except ValueError as exc:
        raise HTTPException(404, "Stream not found") from exc
    if stream is None:
        raise HTTPException(404, "Stream not found")
    return stream


def get_escalation_contexts(settings: Settings, streams: StreamStore, engagements: EngagementStore) -> list[dict]:
    return escalation_contexts(streams.root, load_sample(), engagements.list_all(), settings.engagement_sla_days)


def get_blocklist(streams: StreamStore) -> dict:
    return PolicyStore(streams.root).active("phrase_blocklist")


def deck_response(build, data, filename: str, background: BackgroundTasks) -> FileResponse:
    """``build(data, path, pdf=False)`` into a temp dir that is removed once the file is sent."""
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
