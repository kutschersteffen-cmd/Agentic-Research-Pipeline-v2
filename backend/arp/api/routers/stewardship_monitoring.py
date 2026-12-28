from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends

from arp.api.deps import get_stream_store
from arp.config import get_settings
from arp.stewardship.config_store import StreamStore
from arp.stewardship.trigger_store import TriggerStore

router = APIRouter(prefix="/api/stewardship", tags=["stewardship"])


# --- Monitoring triggers ---


@router.get("/triggers")
def list_stored_triggers(
    status: Literal["open", "acknowledged", "resolved"] | None = None,
    streams: StreamStore = Depends(get_stream_store),
) -> dict:
    store = TriggerStore(get_settings().postgres_dsn)
    names = store.companies()
    return {"triggers": [{**t.model_dump(), "company": names.get(t.trigger_id, "")} for t in store.list_triggers(status)]}
