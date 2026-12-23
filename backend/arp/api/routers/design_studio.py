"""Design Studio API (spec design-studio-redesign): the Reference Library."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from arp.api.auth import Principal, require_role
from arp.api.deps import settings_dep
from arp.api.routers.schema_drafts import named_schema_id, refuse_taken_id
from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.domains.transition.reference_library import (
    CrosswalkResponse,
    EuTaxonomyListResponse,
    EuTaxonomySchemaDraftResponse,
    ReferenceLibraryResponse,
    build_eu_taxonomy_schema_draft,
    build_indicator_schema,
    get_crosswalk,
    get_reference_library,
    list_eu_taxonomy_activities,
)
from arp.extraction.schema_drafts import field_prefix
from arp.schemas.datapoints import DataPointSchema, DerivedRule, FieldDefinition

router = APIRouter(prefix="/api/design-studio", tags=["design-studio"])


@router.get("/reference-library", response_model=ReferenceLibraryResponse)
def design_studio_reference_library(
    framework: str | None = None,
    domain: str | None = None,
    q: str | None = None,
) -> ReferenceLibraryResponse:
    return get_reference_library(framework=framework, domain=domain, q=q)


class IndicatorSchemaDraft(BaseModel):
    name: str
    indicator_keys: list[str] = Field(min_length=1, max_length=100)


@router.post("/reference-library/schema-draft", response_model=DataPointSchema)
def reference_library_schema_draft(
    body: IndicatorSchemaDraft, settings: Settings = Depends(settings_dep), _user: Principal = Depends(require_role("analyst")),
) -> DataPointSchema:
    """A schema with one field per picked indicator. It is not registered: the page saves it as v1."""
    schema_id = named_schema_id(body.name)
    schema = build_indicator_schema(schema_id, body.name.strip(), field_prefix(schema_id), body.indicator_keys)
    refuse_taken_id(settings, schema_id)
    return schema


@router.get("/reference-library/crosswalk", response_model=CrosswalkResponse)
def design_studio_reference_crosswalk(framework: str | None = None) -> CrosswalkResponse:
    return get_crosswalk(framework=framework)


@router.get("/reference-library/eu-taxonomy", response_model=EuTaxonomyListResponse)
def design_studio_eu_taxonomy(
    objective: str | None = None,
    sector: str | None = None,
    nace: str | None = None,
    q: str | None = None,
) -> EuTaxonomyListResponse:
    return list_eu_taxonomy_activities(objective=objective, sector=sector, nace=nace, q=q)


@router.post(
    "/reference-library/eu-taxonomy/{activity_id}/schema-draft",
    response_model=EuTaxonomySchemaDraftResponse,
)
def design_studio_eu_taxonomy_schema_draft(activity_id: int) -> EuTaxonomySchemaDraftResponse:
    return build_eu_taxonomy_schema_draft(activity_id)


@router.post(
    "/reference-library/eu-taxonomy/{activity_id}/install-schema",
    status_code=201,
    response_model=DataPointSchema,
)
def install_eu_taxonomy_schema(
    activity_id: int,
    settings: Settings = Depends(settings_dep),
) -> DataPointSchema:
    draft = build_eu_taxonomy_schema_draft(activity_id)
    fields = [
        FieldDefinition(
            field_id=f.field_id,
            name=f.name,
            description=f.description,
            data_type=f.data_type,  # type: ignore[arg-type]
            unit=f.unit,
            extraction_instructions=f.extraction_instructions,
            seed_keywords=f.seed_keywords,
            esrs_refs=f.esrs_refs,
            derived_rule=DerivedRule.model_validate(f.derived_rule) if f.derived_rule else None,
        )
        for f in draft.fields
    ]
    schema = DataPointSchema(schema_id=draft.schema_id, name=draft.name, description=draft.description, fields=fields)
    return SchemaRegistry(settings.postgres_dsn).save(schema)
