"""Design Studio API (spec design-studio-redesign): theme frameworks, slice 2."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response

from arp.api.auth import Principal, current_user
from arp.api.deps import get_taxonomy_store, settings_dep
from arp.api.routers.extraction import list_presets, schemas_overview
from arp.api.routers.semantic import list_metrics
from arp.config import Settings
from arp.db.fields import SchemaRegistry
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
    get_crosswalk,
    get_reference_library,
    list_eu_taxonomy_activities,
)
from arp.domains.transition.scoring_architectures import (
    CANVAS_TEMPLATES,
    ArchitectureValidationResponse,
    CanvasEvaluateRequest,
    CanvasEvaluateResponse,
    CanvasTemplateList,
    CanvasValidateRequest,
    CanvasValidateResponse,
    CustomIndicatorCreate,
    CustomIndicatorList,
    CustomIndicatorStore,
    ImportIndicatorsRequest,
    ParadigmCompareRequest,
    ParadigmCompareResponse,
    PayloadValidateRequest,
    PayloadValidateResponse,
    build_framework_json_schema,
    compare_paradigms,
    evaluate_canvas_graph,
    reference_indicator_to_framework_indicator,
    render_framework_spec_md,
    validate_architecture,
    validate_canvas_graph,
    validate_framework_payload,
)
from arp.domains.transition.screen_rule_store import ScreenRuleStore
from arp.domains.transition.screen_rules import ScreenRule, ScreenRuleCreate, ScreenRuleList
from arp.domains.transition.store import Invalid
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


@router.get("/frameworks", response_model=FrameworkList, response_model_exclude_none=True)
def list_frameworks(store: FrameworkStore = Depends(frameworks_dep)) -> dict:
    return {"frameworks": store.list_latest()}


@router.get("/frameworks/{framework_id}", response_model=FrameworkVersion, response_model_exclude_none=True)
def get_framework(framework_id: str, version: int | None = None, store: FrameworkStore = Depends(frameworks_dep)) -> dict:
    return store.get(framework_id, version)


@router.post("/frameworks", status_code=201, response_model=FrameworkVersion, response_model_exclude_none=True)
def create_framework(req: FrameworkCreate, store: FrameworkStore = Depends(frameworks_dep),
                     user: Principal = Depends(current_user), taxonomies: TaxonomyStore = Depends(get_taxonomy_store),
                     screen_rules: ScreenRuleStore = Depends(screen_rules_dep)) -> dict:
    return store.create(req.sent(), user, lambda tid, ver: taxonomies.get(tid, ver) is not None, screen_rules.known)


@router.put("/frameworks/{framework_id}/versions/{version}", response_model=FrameworkVersion, response_model_exclude_none=True)
def edit_framework(framework_id: str, version: int, req: FrameworkEdit, store: FrameworkStore = Depends(frameworks_dep),
                   user: Principal = Depends(current_user), taxonomies: TaxonomyStore = Depends(get_taxonomy_store),
                   screen_rules: ScreenRuleStore = Depends(screen_rules_dep)) -> dict:
    patch = req.sent()
    return store.edit(framework_id, version, patch, user, lambda tid, ver: taxonomies.get(tid, ver) is not None, screen_rules.known)


@router.post("/frameworks/{framework_id}/versions", status_code=201, response_model=FrameworkVersion, response_model_exclude_none=True)
def new_framework_version(framework_id: str, store: FrameworkStore = Depends(frameworks_dep),
                          user: Principal = Depends(current_user)) -> dict:
    return store.new_version(framework_id, user)


@router.post("/frameworks/{framework_id}/versions/{version}/submit", response_model=FrameworkVersion, response_model_exclude_none=True)
def submit_framework(framework_id: str, version: int, store: FrameworkStore = Depends(frameworks_dep),
                           user: Principal = Depends(current_user), settings: Settings = Depends(settings_dep),
                           taxonomies: TaxonomyStore = Depends(get_taxonomy_store)) -> dict:
    return store.submit(framework_id, version, user, _known_schemas(settings, taxonomies))


@router.post("/frameworks/{framework_id}/versions/{version}/return", response_model=FrameworkVersion, response_model_exclude_none=True)
def return_framework(framework_id: str, version: int, store: FrameworkStore = Depends(frameworks_dep),
                     user: Principal = Depends(current_user)) -> dict:
    return store.send_back(framework_id, version, user)


@router.post("/frameworks/{framework_id}/versions/{version}/ratify", response_model=FrameworkVersion, response_model_exclude_none=True)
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


def custom_indicators_dep(settings: Settings = Depends(settings_dep)) -> CustomIndicatorStore:
    return CustomIndicatorStore(settings.postgres_dsn)


@router.post("/reference-library/custom-indicators", status_code=201, response_model=CustomIndicatorList)
def add_custom_reference_indicator(
    req: CustomIndicatorCreate,
    store: CustomIndicatorStore = Depends(custom_indicators_dep),
) -> CustomIndicatorList:
    items = store.add(req)
    return CustomIndicatorList(indicators=items, total=len(items))


@router.delete("/reference-library/custom-indicators/{key}", response_model=CustomIndicatorList)
def delete_custom_reference_indicator(
    key: str,
    store: CustomIndicatorStore = Depends(custom_indicators_dep),
) -> CustomIndicatorList:
    items = store.delete(key)
    return CustomIndicatorList(indicators=items, total=len(items))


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


@router.post("/frameworks/{framework_id}/versions/{version}/import-indicators", response_model=FrameworkVersion)
def import_framework_indicators(
    framework_id: str,
    version: int,
    req: ImportIndicatorsRequest,
    store: FrameworkStore = Depends(frameworks_dep),
    custom_store: CustomIndicatorStore = Depends(custom_indicators_dep),
    user: Principal = Depends(current_user),
    taxonomies: TaxonomyStore = Depends(get_taxonomy_store),
    screen_rules: ScreenRuleStore = Depends(screen_rules_dep),
) -> dict:
    doc = store.get(framework_id, version)
    catalog = {ind.key: ind for ind in get_reference_library().indicators}
    for c_ind in custom_store.list_all():
        catalog[c_ind.key] = c_ind
    existing = list(doc.get("indicators", []))
    seen = {item["key"] for item in existing}
    for key in req.indicator_keys:
        if key not in catalog:
            raise Invalid(f"Unknown reference indicator key: {key}")
        if key not in seen:
            existing.append(reference_indicator_to_framework_indicator(catalog[key]).model_dump())
            seen.add(key)
    return store.edit(
        framework_id,
        version,
        {"indicators": existing},
        user,
        lambda tid, ver: taxonomies.get(tid, ver) is not None,
        screen_rules.known,
    )


@router.get("/frameworks/{framework_id}/schema.json")
def export_framework_json_schema(
    framework_id: str,
    version: int | None = None,
    store: FrameworkStore = Depends(frameworks_dep),
) -> dict:
    return build_framework_json_schema(store.get(framework_id, version))


@router.post("/frameworks/{framework_id}/validate-payload", response_model=PayloadValidateResponse)
def validate_framework_payload_route(
    framework_id: str,
    req: PayloadValidateRequest,
    version: int | None = None,
    store: FrameworkStore = Depends(frameworks_dep),
) -> PayloadValidateResponse:
    return validate_framework_payload(store.get(framework_id, version), req.payload)


@router.post(
    "/frameworks/{framework_id}/versions/{version}/validate-architecture",
    response_model=ArchitectureValidationResponse,
)
def validate_framework_architecture(
    framework_id: str,
    version: int,
    store: FrameworkStore = Depends(frameworks_dep),
) -> ArchitectureValidationResponse:
    return validate_architecture(store.get(framework_id, version)["scoring"])


@router.post(
    "/frameworks/{framework_id}/versions/{version}/compare-paradigms",
    response_model=ParadigmCompareResponse,
)
def compare_framework_paradigms(
    framework_id: str,
    version: int,
    req: ParadigmCompareRequest,
    store: FrameworkStore = Depends(frameworks_dep),
) -> ParadigmCompareResponse:
    doc = store.get(framework_id, version)
    return compare_paradigms(doc["scoring"], req.component_scores, req.power_mean_p)


@router.get("/canvas-templates", response_model=CanvasTemplateList)
def list_canvas_templates() -> CanvasTemplateList:
    return CanvasTemplateList(templates=CANVAS_TEMPLATES)


@router.post(
    "/frameworks/{framework_id}/versions/{version}/canvas/validate",
    response_model=CanvasValidateResponse,
)
def validate_framework_canvas(
    framework_id: str,
    version: int,
    req: CanvasValidateRequest,
    store: FrameworkStore = Depends(frameworks_dep),
) -> CanvasValidateResponse:
    store.get(framework_id, version)
    return validate_canvas_graph(req.graph)


@router.post(
    "/frameworks/{framework_id}/versions/{version}/canvas/evaluate",
    response_model=CanvasEvaluateResponse,
)
def evaluate_framework_canvas(
    framework_id: str,
    version: int,
    req: CanvasEvaluateRequest,
    store: FrameworkStore = Depends(frameworks_dep),
) -> CanvasEvaluateResponse:
    doc = store.get(framework_id, version)
    graph = req.graph or (doc["scoring"].get("canvas_graph") and CanvasValidateRequest.model_validate({"graph": doc["scoring"]["canvas_graph"]}).graph)
    if graph is None:
        raise Invalid("No canvas graph supplied or saved on this framework version.")
    return evaluate_canvas_graph(graph, doc["scoring"], doc.get("indicators", []), req.values)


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


