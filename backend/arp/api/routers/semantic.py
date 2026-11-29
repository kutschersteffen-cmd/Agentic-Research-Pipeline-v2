"""Read-only semantic layer: ontology and metric catalog (spec agent-semantic-layer-ontology, Slice 1)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from arp.api.deps import settings_dep
from arp.config import Settings
from arp.platform.semantic import registry
from arp.platform.semantic.metrics import MetricDef, merge_catalog, search_catalog
from arp.platform.semantic.ontology import OntologySpec, build_ontology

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
