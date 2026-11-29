"""Read ports the semantic layer reaches stores through; adapters live in the owning domains (D18).

Each slice adds the protocol of the ports it builds; `PORT_NAMES` is the full list `registry` accepts."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from arp.platform.semantic.metrics import MetricDef, MetricOverlay

PORT_NAMES: tuple[str, ...] = (
    "MetricSource", "EntityResolver", "FactSource", "HoldingsSource", "TransitionSource",
    "ThemeSource", "RelationSource", "StewardshipSource", "OperationsSource",
)


@runtime_checkable
class MetricSource(Protocol):
    """Live metric introspection: fields, field definitions, provider metric codes, presets and overlays."""

    def list_metrics(self, *, include_retired: bool = False) -> list[MetricDef]: ...

    def overlays(self) -> list[MetricOverlay]: ...
