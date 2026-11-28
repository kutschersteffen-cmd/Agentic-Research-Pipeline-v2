"""Read ports the semantic layer reaches stores through; adapters live in the owning domains (D18).

Each slice adds the protocol of the ports it builds; `PORT_NAMES` is the full list `registry` accepts."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from arp.platform.semantic.metrics import MetricDef, MetricOverlay
from arp.platform.semantic.ontology import RelationKind
from arp.platform.semantic.query_engine import (
    QueryThemesRequest,
    QueryThemesResponse,
    TraverseRelationsRequest,
    TraverseRelationsResponse,
)

PORT_NAMES: tuple[str, ...] = (
    "MetricSource", "EntityResolver", "FactSource", "HoldingsSource", "TransitionSource",
    "ThemeSource", "RelationSource", "StewardshipSource", "OperationsSource",
)


@runtime_checkable
class MetricSource(Protocol):
    """Live metric introspection: fields, field definitions, provider metric codes, presets and overlays."""

    def list_metrics(self, *, include_retired: bool = False) -> list[MetricDef]: ...

    def overlays(self) -> list[MetricOverlay]: ...


@runtime_checkable
class ThemeSource(Protocol):
    """R&D Lab: dossiers, emerging-theme candidates, ratified taxonomies, approved notes and 3-layer exposures."""

    def query_themes(self, req: QueryThemesRequest) -> QueryThemesResponse: ...


@runtime_checkable
class RelationSource(Protocol):
    """Typed edges from the stores that own them (optional Neo4j `SUPPLIES_TO`, optional EXIOBASE `FLOWS_TO`)."""

    traversable: frozenset[RelationKind]

    def traverse(self, req: TraverseRelationsRequest) -> TraverseRelationsResponse: ...
