"""The runs of a schema (spec schema-workbench, slice 5)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from arp.api.deps import get_run_store
from arp.db.runs import RunStore
from arp.extraction.reference_cases import run_list

router = APIRouter(prefix="/api/extraction/schemas/{schema_id}", tags=["extraction"])


@router.get("/runs")
def get_runs(schema_id: str, run_store: RunStore = Depends(get_run_store)) -> list[dict]:
    """The extraction runs of any version of the schema, newest first, at most 50."""
    return run_list(run_store, schema_id)
