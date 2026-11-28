"""Read-only semantic layer: ontology, metric catalog (Slice 1), relation traversal and R&D Lab themes (Slice 3)
(spec agent-semantic-layer-ontology)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from arp.api.deps import settings_dep
from arp.config import Settings
from arp.platform.semantic import query_engine, registry
from arp.platform.semantic.metrics import MetricDef, merge_catalog, search_catalog
from arp.platform.semantic.ontology import OntologySpec, build_ontology
from arp.platform.semantic.query_engine import (
    InvalidQueryError,
    QueryThemesRequest,
    QueryThemesResponse,
    TraverseRelationsRequest,
    TraverseRelationsResponse,
    UnknownEntityError,
    UnresolvedEntityReference,
)

router = APIRouter(prefix="/api/semantic", tags=["semantic"])


@router.get("/ontology", response_model=OntologySpec)
def get_ontology(settings: Settings = Depends(settings_dep)) -> OntologySpec:
    """Entity kinds, relation kinds (optional ones with `available`) and trust tiers, highest first."""
    vc = settings.value_chain_dir
    return build_ontology(
        neo4j_configured=bool(settings.neo4j_uri),
        value_chain_built=vc is not None and (vc / "manifest.json").is_file(),
    )


@router.get("/metrics", response_model=list[MetricDef])
def list_metrics(q: str | None = None, domain: str | None = None, include_retired: bool = False) -> list[MetricDef]:
    """Built-in, live and preset metrics with overlays applied, filtered by keyword, domain and retirement."""
    source = registry.get("MetricSource")
    catalog = merge_catalog(source.list_metrics(include_retired=include_retired), source.overlays())
    return search_catalog(catalog, q=q, domain=domain, include_retired=include_retired)


@router.post("/query/traverse-relations", response_model=TraverseRelationsResponse, operation_id="traverse_relations",
             tags=["agent-semantic"])
def traverse_relations(req: TraverseRelationsRequest) -> TraverseRelationsResponse:
    """Multi-hop typed traversal (`depth <= 3`) over optional Neo4j `SUPPLIES_TO` and EXIOBASE `FLOWS_TO`; an
    unconfigured store answers `available: false` with its `unavailable_reason`."""
    try:
        return query_engine.traverse_relations(req, registry.get("RelationSource"))
    except (UnresolvedEntityReference, InvalidQueryError) as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/query/themes", response_model=QueryThemesResponse, operation_id="query_themes", tags=["agent-semantic"])
def query_themes(req: QueryThemesRequest) -> QueryThemesResponse:
    """R&D Lab: a Theme Dossier with its candidate, ratified taxonomy and activities, approved research notes and the
    3-layer company exposure (`direct`, `supply_chain`, `io_indirect`) of the newest completed theme run."""
    try:
        return query_engine.query_themes(req, registry.get("ThemeSource"))
    except (UnresolvedEntityReference, InvalidQueryError) as exc:
        raise HTTPException(422, str(exc)) from None
    except UnknownEntityError as exc:
        raise HTTPException(404, str(exc)) from None
