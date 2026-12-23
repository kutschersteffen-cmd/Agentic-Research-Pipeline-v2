"""Design Studio API (spec design-studio-redesign): theme frameworks, slice 2."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import get_taxonomy_store, settings_dep
from arp.api.routers.extraction import list_presets, schemas_overview
from arp.api.routers.schema_drafts import named_schema_id, refuse_taken_id
from arp.api.routers.semantic import list_metrics
from arp.config import Settings
from arp.db.fields import SchemaRegistry
from arp.domains.transition.framework_exports import render_framework_spec_md
from arp.domains.transition.framework_store import FrameworkStore
from arp.domains.transition.frameworks import (
    FrameworkCreate,
    FrameworkEdit,
    FrameworkList,
    FrameworkVersion,
)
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
from arp.domains.transition.screen_rule_store import ScreenRuleStore
from arp.domains.transition.screen_rules import ScreenRule, ScreenRuleCreate, ScreenRuleList
from arp.domains.transition.store import Invalid
from arp.extraction.schema_drafts import field_prefix
from arp.schemas.datapoints import DataPointSchema, DerivedRule, FieldDefinition
from arp.storage.taxonomy_store import TaxonomyStore

router = APIRouter(prefix="/api/design-studio", tags=["design-studio"])


def frameworks_dep(settings: Settings = Depends(settings_dep)) -> FrameworkStore:
    store = FrameworkStore(settings.postgres_dsn)
    store.seed()
    return store


def screen_rules_dep(settings: Settings = Depends(settings_dep)) -> ScreenRuleStore:
    return ScreenRuleStore(settings.postgres_dsn)


def _known_schemas(settings: Settings, taxonomies: TaxonomyStore) -> set[str]:
    overview = schemas_overview(SchemaRegistry(settings.postgres_dsn), taxonomies)
    return {row["schema_id"] for row in overview} | {row["preset_id"] for row in list_presets()}


@router.get("/frameworks", response_model=FrameworkList)
def list_frameworks(store: FrameworkStore = Depends(frameworks_dep)) -> dict:
    return {"frameworks": store.list_latest()}


@router.get("/frameworks/{framework_id}", response_model=FrameworkVersion)
def get_framework(framework_id: str, version: int | None = None, store: FrameworkStore = Depends(frameworks_dep)) -> dict:
    return store.get(framework_id, version)


@router.post("/frameworks", status_code=201, response_model=FrameworkVersion)
def create_framework(req: FrameworkCreate, store: FrameworkStore = Depends(frameworks_dep),
                     user: Principal = Depends(current_user), taxonomies: TaxonomyStore = Depends(get_taxonomy_store),
                     screen_rules: ScreenRuleStore = Depends(screen_rules_dep)) -> dict:
    return store.create(req.sent(), user, lambda tid, ver: taxonomies.get(tid, ver) is not None, screen_rules.known)


@router.put("/frameworks/{framework_id}/versions/{version}", response_model=FrameworkVersion)
def edit_framework(framework_id: str, version: int, req: FrameworkEdit, store: FrameworkStore = Depends(frameworks_dep),
                   user: Principal = Depends(current_user), taxonomies: TaxonomyStore = Depends(get_taxonomy_store),
                   screen_rules: ScreenRuleStore = Depends(screen_rules_dep)) -> dict:
    patch = req.sent()
    return store.edit(framework_id, version, patch, user, lambda tid, ver: taxonomies.get(tid, ver) is not None, screen_rules.known)


@router.post("/frameworks/{framework_id}/versions", status_code=201, response_model=FrameworkVersion)
def new_framework_version(framework_id: str, store: FrameworkStore = Depends(frameworks_dep),
                          user: Principal = Depends(current_user)) -> dict:
    return store.new_version(framework_id, user)


@router.post("/frameworks/{framework_id}/versions/{version}/submit", response_model=FrameworkVersion)
def submit_framework(framework_id: str, version: int, store: FrameworkStore = Depends(frameworks_dep),
                           user: Principal = Depends(current_user), settings: Settings = Depends(settings_dep),
                           taxonomies: TaxonomyStore = Depends(get_taxonomy_store)) -> dict:
    return store.submit(framework_id, version, user, _known_schemas(settings, taxonomies))


@router.post("/frameworks/{framework_id}/versions/{version}/return", response_model=FrameworkVersion)
def return_framework(framework_id: str, version: int, store: FrameworkStore = Depends(frameworks_dep),
                     user: Principal = Depends(current_user)) -> dict:
    return store.send_back(framework_id, version, user)


@router.post("/frameworks/{framework_id}/versions/{version}/ratify", response_model=FrameworkVersion)
def ratify_framework(framework_id: str, version: int, store: FrameworkStore = Depends(frameworks_dep),
                     user: Principal = Depends(current_user)) -> dict:
    return store.ratify(framework_id, version, user)


@router.delete("/frameworks/{framework_id}/versions/{version}", status_code=204)
def delete_framework_version(framework_id: str, version: int, store: FrameworkStore = Depends(frameworks_dep),
                             user: Principal = Depends(current_user)) -> Response:
    store.delete(framework_id, version, user)
    return Response(status_code=204)


@router.get("/screen-rules", response_model=ScreenRuleList)
def list_screen_rules(store: ScreenRuleStore = Depends(screen_rules_dep)) -> dict:
    return {"rules": store.list_all()}


@router.post("/screen-rules", status_code=201, response_model=ScreenRule)
def create_screen_rule(req: ScreenRuleCreate, store: ScreenRuleStore = Depends(screen_rules_dep),
                       user: Principal = Depends(current_user)) -> dict:
    if req.metric_id not in {m.field_id for m in list_metrics()}:
        raise Invalid(f"unknown field or metric: {req.metric_id}")
    return store.create(req, user)


@router.post("/screen-rules/{rule_id}/ratify", response_model=ScreenRule)
def ratify_screen_rule(rule_id: str, store: ScreenRuleStore = Depends(screen_rules_dep),
                       user: Principal = Depends(current_user)) -> dict:
    return store.ratify(rule_id, user)


@router.delete("/screen-rules/{rule_id}", status_code=204)
def delete_screen_rule(rule_id: str, store: ScreenRuleStore = Depends(screen_rules_dep)) -> Response:
    store.delete(rule_id)
    return Response(status_code=204)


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


@router.get("/frameworks/{framework_id}/spec.md")
def export_framework_spec_md(
    framework_id: str,
    version: int | None = None,
    store: FrameworkStore = Depends(frameworks_dep),
) -> Response:
    text = render_framework_spec_md(store.get(framework_id, version))
    return Response(
        content=text,
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="{framework_id}-spec.md"'},
    )


