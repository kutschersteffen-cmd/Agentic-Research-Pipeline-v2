"""Batch graph synthesis with SHACL consistency checking (Theme Lab Slice 2, AC-28).

All synthesized nodes and edges are inserted with `status="proposed"` — never auto-approved —
preserving the human-in-the-loop review gate on every graph write.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from arp.db.session import transaction
from arp.domains.rd_lab.theme_graph import (
    Conflict,
    Invalid,
    insert_edge,
    insert_node,
    require_graph,
    require_writable,
)
from arp.domains.rd_lab.theme_graph_check import check_graph
from arp.domains.rd_lab.theme_graph_models import EdgeIn, GraphEdge, GraphNode, NodeIn
from arp.domains.rd_lab.theme_graph_turtle import MissingExtra
from arp.schemas.taxonomy import Taxonomy


class SynthesizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nodes: list[NodeIn] = Field(default_factory=list)
    edges: list[EdgeIn] = Field(default_factory=list)
    run_shacl: bool = True


class SynthesizeResult(BaseModel):
    created_nodes: list[GraphNode] = Field(default_factory=list)
    created_edges: list[GraphEdge] = Field(default_factory=list)
    skipped_edges: list[str] = Field(default_factory=list)
    shacl_findings: list[str] = Field(default_factory=list)
    shacl_violations: int = 0
    shacl_skipped_reason: str | None = None


def synthesize_graph(taxonomy: Taxonomy, body: SynthesizeRequest) -> SynthesizeResult:
    """Insert proposed nodes/edges into a writable graph and run SHACL validation (AC-28)."""
    require_writable(taxonomy)
    created_nodes: list[GraphNode] = []
    created_edges: list[GraphEdge] = []
    skipped_edges: list[str] = []

    with transaction() as session:
        require_graph(session, taxonomy)
        for node in body.nodes:
            if node.kind == "Theme":
                raise Invalid("graph has a theme node")
            created_nodes.append(GraphNode.model_validate(insert_node(session, taxonomy, node)))
        for edge in body.edges:
            try:
                created_edges.append(GraphEdge.model_validate(insert_edge(session, taxonomy, edge)))
            except Conflict:
                skipped_edges.append(f"{edge.from_node_id}->{edge.relation}->{edge.to_node_id}")

    shacl_findings: list[str] = []
    shacl_violations = 0
    shacl_skipped_reason: str | None = None
    if body.run_shacl:
        try:
            checked = check_graph(taxonomy)
            shacl_findings = checked.lines
            shacl_violations = checked.violations
        except MissingExtra as exc:
            shacl_skipped_reason = str(exc)

    return SynthesizeResult(
        created_nodes=created_nodes,
        created_edges=created_edges,
        skipped_edges=skipped_edges,
        shacl_findings=shacl_findings,
        shacl_violations=shacl_violations,
        shacl_skipped_reason=shacl_skipped_reason,
    )
