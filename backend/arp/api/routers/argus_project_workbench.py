"""A project's workbench: dry run of a changed setup, its rows, adopt (spec argus-projects, slice 5)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import get_run_store, settings_dep
from arp.api.routers.extraction import start_extraction
from arp.argus.start_request import StartRequest
from arp.config import Settings
from arp.db.runs import RunStore
from arp.domains.argus.projects import workbench
from arp.domains.argus.projects.model import Project
from arp.domains.argus.projects.store import ProjectError
from arp.domains.argus.projects.workbench import AdoptRequest, DryRun, DryRunRequest, Started
from arp.extraction.schema_trials import UnknownCompany

router = APIRouter(prefix="/api/argus/projects/{project_id}/workbench", tags=["argus"])


@contextmanager
def _answers() -> Iterator[None]:
    """The project errors as HTTP errors: their `status_code` and message."""
    try:
        yield
    except ProjectError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    except UnknownCompany as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("", status_code=202, response_model=Started)
async def start_dry_run(
    project_id: str, req: DryRunRequest,
    settings: Settings = Depends(settings_dep), run_store: RunStore = Depends(get_run_store),
    principal: Principal = Depends(require_role("analyst")),
) -> Started:
    """Two trial runs, the project as it is (A) and with the candidate's changes (B), on 3 to 5 of its companies."""

    async def start(run: StartRequest) -> str:
        return (await start_extraction(run, settings=settings, run_store=run_store, principal=principal))["run_id"]

    with _answers():
        return await workbench.start_dry_run(project_id, req, principal.user_id, settings, run_store, start)


@router.get("/{workbench_id}")
def get_dry_run(
    project_id: str, workbench_id: str,
    settings: Settings = Depends(settings_dep), run_store: RunStore = Depends(get_run_store),
    _: Principal = Depends(current_user),
) -> DryRun:
    with _answers():
        return workbench.get_dry_run(project_id, workbench_id, settings, run_store)


@router.post("/{workbench_id}/adopt")
def adopt(
    project_id: str, workbench_id: str, req: AdoptRequest,
    settings: Settings = Depends(settings_dep), run_store: RunStore = Depends(get_run_store),
    principal: Principal = Depends(require_role("analyst")),
) -> Project:
    """Variant B becomes the project's settings, review rules and rules version."""
    with _answers():
        return workbench.adopt(project_id, workbench_id, principal.user_id, settings, run_store)
