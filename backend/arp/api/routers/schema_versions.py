"""Editing an extraction schema and its history (spec schema-workbench-a, slice 1): saving a draft in place and the list of
versions. Registering, releasing and reading a schema stay in `extraction`."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from arp.api.auth import Principal, require_role
from arp.api.deps import settings_dep
from arp.api.routers.extraction import refuse_rulebook_body
from arp.config import Settings
from arp.db.fields import SchemaRegistry, SchemaVersionConflict
from arp.schemas.datapoints import DataPointSchema

router = APIRouter(prefix="/api/extraction/schemas/{schema_id}", tags=["extraction"])


class SchemaDraftSave(BaseModel):
    base: DataPointSchema  # the latest version as the editor loaded it
    schema_: DataPointSchema = Field(alias="schema")  # `schema` is a BaseModel attribute


class SchemaVersion(BaseModel):
    version: int
    state: Literal["draft", "released"]
    current: bool  # the latest released version
    field_count: int
    added: int
    removed: int
    changed: int
    released_at: str | None
    released_by: str | None


class SchemaVersions(BaseModel):
    versions: list[SchemaVersion]


def _registry(settings: Settings = Depends(settings_dep)) -> SchemaRegistry:
    return SchemaRegistry(settings.postgres_dsn)


@router.put("/draft", response_model=DataPointSchema)
def save_draft(
    schema_id: str, body: SchemaDraftSave, registry: SchemaRegistry = Depends(_registry),
    _: Principal = Depends(require_role("analyst")),
) -> DataPointSchema:
    """Replaces a draft no run has used, else makes the next version. 409 when the stored content is not `base` any more."""
    refuse_rulebook_body(body.schema_)
    if body.schema_.schema_id != schema_id:
        raise HTTPException(422, "The draft is of another schema.")
    try:
        return registry.save_draft(body.base, body.schema_)
    except KeyError:
        raise HTTPException(404, "Schema not found") from None
    except SchemaVersionConflict as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/versions", response_model=SchemaVersions)
def list_versions(schema_id: str, registry: SchemaRegistry = Depends(_registry)) -> SchemaVersions:
    """Every version, newest first, with how many fields it added, removed and changed."""
    try:
        return SchemaVersions.model_validate({"versions": registry.versions(schema_id)})
    except KeyError:
        raise HTTPException(404, "Schema not found") from None
