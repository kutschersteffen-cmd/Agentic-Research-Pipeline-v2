"""Reference cases and runs of a schema (spec schema-workbench, slice 5)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from arp.api.auth import Principal, require_role
from arp.api.deps import get_run_store, settings_dep
from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.extraction.reference_cases import add_case, reference_cases, run_list
from arp.storage.run_store import RunStore

router = APIRouter(prefix="/api/extraction/schemas/{schema_id}", tags=["extraction"])


class ReferenceCaseRequest(BaseModel):
    company_id: str = Field(min_length=1, description="Registry company id (`companies.id`).")
    field_id: str = Field(min_length=1)
    value: Any = None
    period_end: str | None = None
    note: str | None = None


@router.get("/reference-cases")
def get_reference_cases(schema_id: str, settings: Settings = Depends(settings_dep), run_store: RunStore = Depends(get_run_store)) -> list[dict]:
    """Values two reviewers agreed on in the schema's real runs, then the cases analysts added."""
    return reference_cases(settings, run_store, schema_id)


@router.post("/reference-cases")
def post_reference_case(schema_id: str, req: ReferenceCaseRequest, settings: Settings = Depends(settings_dep),
                        _: Principal = Depends(require_role("analyst"))) -> dict:
    try:
        latest = SchemaRegistry(settings.postgres_dsn).get(schema_id)
    except KeyError:
        raise HTTPException(404, "Schema not found.") from None
    if req.field_id not in {f.field_id for f in latest.fields}:
        raise HTTPException(400, f"Field {req.field_id} is not in schema {schema_id}.")
    return add_case(settings, schema_id, **req.model_dump())


@router.get("/runs")
def get_runs(schema_id: str, run_store: RunStore = Depends(get_run_store)) -> list[dict]:
    """The extraction runs of any version of the schema, newest first, at most 50."""
    return run_list(run_store, schema_id)
