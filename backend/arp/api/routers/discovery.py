from __future__ import annotations

from fastapi import APIRouter, Depends

from arp.api.deps import Limit, settings_dep
from arp.api.saved_universe import check_schedule_universe
from arp.config import Settings
from arp.db.runs import RunStore
from arp.db.session import require_dsn
from arp.discovery.change_detector import ChangeDetector
from arp.discovery.scheduler import DiscoveryScheduler
from arp.runtime.schedulers import get_scheduler
from arp.schemas.discovery import DiscoveryScheduleConfig

router = APIRouter(prefix="/api/discovery", tags=["discovery"])


def _run_store(settings: Settings = Depends(settings_dep)) -> RunStore:
    return RunStore(require_dsn(settings), settings.runs_dir)


@router.get("/events")
def get_discovery_events(
    since: str | None = None, limit: Limit = 200, settings: Settings = Depends(settings_dep)
) -> dict:
    """The 'new document' hook feed: new_document / updated_document events
    from every discovery run (manual or scheduled), pollable by the UI or
    any external consumer."""
    events = ChangeDetector.read_recent_events(settings.documents_dir / "_events.jsonl", since=since, limit=limit)
    return {"events": events}


@router.get("/schedule", response_model=DiscoveryScheduleConfig)
def get_schedule(scheduler: DiscoveryScheduler = Depends(get_scheduler)) -> DiscoveryScheduleConfig:
    return scheduler.load_config()


@router.put("/schedule", response_model=DiscoveryScheduleConfig)
def update_schedule(
    config: DiscoveryScheduleConfig,
    scheduler: DiscoveryScheduler = Depends(get_scheduler),
    settings: Settings = Depends(settings_dep),
) -> DiscoveryScheduleConfig:
    """Enable/disable and configure the automatic recurring discovery run
    (interval + universe file path). Takes effect immediately."""
    check_schedule_universe(config.universe_path, lambda: scheduler.load_config().universe_path, settings)
    scheduler.save_config(config)
    return config
