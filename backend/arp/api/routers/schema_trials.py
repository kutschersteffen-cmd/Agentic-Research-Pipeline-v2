"""Trial runs of a schema version and their check report (spec schema-workbench, slice 4)."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from arp.api.auth import Principal, require_role
from arp.api.deps import get_registry, get_run_store, get_xbrl_source, settings_dep
from arp.api.routers.extraction import start_extraction
from arp.argus.start_request import StartRequest
from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.extraction.reference_cases import reference_cases
from arp.extraction.schema_trials import (
    baseline_version,
    company_refs,
    latest_trial,
    report_of,
    store_trial,
    trial_sample,
)
from arp.ingestion.registry import DocumentSourceRegistry
from arp.schemas.datapoints import DataPointSchema, SchemaRef
from arp.storage.run_store import RunStore

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/extraction/schemas/{schema_id}/versions/{version}", tags=["extraction"])


def _registry(settings: Settings = Depends(settings_dep)) -> SchemaRegistry:
    return SchemaRegistry(settings.postgres_dsn)


def _version(schema_id: str, version: int, registry: SchemaRegistry) -> DataPointSchema:
    try:
        return registry.get(schema_id, version)
    except KeyError:
        raise HTTPException(404, "Schema version not found.") from None


@router.get("/trial-sample")
def get_trial_sample(schema_id: str, version: int, q: Annotated[str | None, Query(max_length=100)] = None,
                     settings: Settings = Depends(settings_dep), registry: SchemaRegistry = Depends(_registry)) -> dict:
    """Up to 10 indexed companies to try the version on; with `q` the ones whose name contains it."""
    return {"companies": trial_sample(_version(schema_id, version, registry), settings.postgres_dsn, q)}


class TrialRequest(BaseModel):
    companies: list[str] = Field(min_length=1, max_length=25, description="Registry company ids (`companies.id`).")


@router.post("/trials")
async def start_trial(
    schema_id: str, version: int, req: TrialRequest,
    settings: Settings = Depends(settings_dep),
    run_store: RunStore = Depends(get_run_store),
    sources: DocumentSourceRegistry = Depends(get_registry),
    xbrl_source=Depends(get_xbrl_source),
    principal: Principal = Depends(require_role("analyst")),
    registry: SchemaRegistry = Depends(_registry),
) -> dict:
    """A trial run of the version on these companies and, when an older version is released, of that baseline too."""
    _version(schema_id, version, registry)
    companies = company_refs(req.companies, settings.postgres_dsn, settings.documents_dir)
    base = baseline_version(registry, schema_id, version)
    stores = {"settings": settings, "run_store": run_store, "registry": sources, "principal": principal, "xbrl_source": xbrl_source}

    async def start(v: int) -> str:
        run = StartRequest(profile="custom", schema_ref=SchemaRef(schema_id=schema_id, version=v), trial=True, companies=companies)
        return (await start_extraction(run, **stores))["run_id"]

    run_id = await start(version)
    baseline_run_id = None
    if base:
        try:
            baseline_run_id = await start(base)
        except Exception:  # the trial of the version stands without its baseline; no run is left unrecorded
            log.warning("Baseline run of %s v%s did not start", schema_id, base, exc_info=True)
    return store_trial(settings, {
        "schema_id": schema_id, "version": version, "run_id": run_id,
        "baseline_version": base if baseline_run_id else None, "baseline_run_id": baseline_run_id,
        "companies": req.companies, "started_by": principal.user_id,
    })


@router.get("/check-report")
def get_check_report(schema_id: str, version: int, settings: Settings = Depends(settings_dep),
                     run_store: RunStore = Depends(get_run_store), registry: SchemaRegistry = Depends(_registry)) -> dict:
    """The latest trial of the version: its state, and once it is done the counts per field next to the baseline's."""
    _version(schema_id, version, registry)
    trial = latest_trial(settings, schema_id, version)
    if trial is None:
        raise HTTPException(404, "No trial run for this version yet.")
    return report_of(trial, run_store, registry, lambda: reference_cases(settings, run_store, schema_id))
