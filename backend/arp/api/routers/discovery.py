from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from arp.api.auth import Principal, current_user
from arp.api.deps import Limit, Offset, settings_dep
from arp.api.saved_universe import check_schedule_universe, load_saved_universe
from arp.config import Settings
from arp.db.runs import RunStore
from arp.db.session import require_dsn
from arp.discovery.change_detector import ChangeDetector
from arp.discovery.pipeline import create_discovery_run
from arp.discovery.scheduler import DiscoveryScheduler
from arp.job_runtime.job_manager import JobManager
from arp.job_runtime.jobs import enqueue_new_run
from arp.runtime.schedulers import get_scheduler
from arp.schemas.common import CompanyRef, DocType
from arp.schemas.discovery import DiscoveryScheduleConfig

router = APIRouter(prefix="/api/discovery", tags=["discovery"])


def _run_store(settings: Settings = Depends(settings_dep)) -> RunStore:
    return RunStore(require_dsn(settings), settings.runs_dir)


class DiscoveryRunRequest(BaseModel):
    companies: list[CompanyRef] | None = None
    universe_path: str | None = None
    doc_types: list[DocType] | None = None


@router.post("/runs")
async def start_discovery_run(
    req: DiscoveryRunRequest,
    settings: Settings = Depends(settings_dep),
    run_store: RunStore = Depends(_run_store),
    principal: Principal = Depends(current_user),
) -> dict:
    """Manual trigger: 'search now' for new/updated investor-disclosure
    documents across the given (or referenced) company universe. Uses the
    exact same pipeline the automatic schedule uses."""
    companies = req.companies or (load_saved_universe(req.universe_path, settings) if req.universe_path else None)
    if not companies:
        raise HTTPException(400, "Provide either `companies` or `universe_path`.")

    run_id = create_discovery_run(companies, req.doc_types, "manual", run_store)
    JobManager(run_store).set_started_by(run_id, principal.user_id, principal.name)
    enqueue_new_run(run_store, run_id, settings)
    return {"run_id": run_id, "company_count": len(companies)}


@router.get("/runs/{run_id}/results")
def get_discovery_results(
    run_id: str, offset: Offset = 0, limit: Limit = 200, run_store: RunStore = Depends(_run_store)
) -> dict:
    total, rows = run_store.read_results_page(run_id, offset, limit)
    return {"total": total, "results": rows}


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
