"""Public facade for the R&D Lab bounded context."""

from __future__ import annotations

from arp.domains.rd_lab.semantic import RdLabRelationSource, RdLabThemeSource
from arp.domains.rd_lab.theme_graph import (
    ThemeGraphError,
    add_edge,
    add_node,
    init_graph,
    load_taxonomy,
    read_graph,
)
from arp.domains.rd_lab.theme_graph_models import EdgeIn, Graph, GraphEdge, GraphNode, InitResult, NodeIn
from arp.emerging_themes.pipeline import run_emerging_themes
from arp.research.pipeline import create_theme_run, execute_theme_run
from arp.storage.taxonomy_store import TaxonomyStore
from arp.storage.topic_store import TopicStateStore

DOMAIN_NAME = "rd_lab"

__all__ = [
    "DOMAIN_NAME",
    "EdgeIn",
    "Graph",
    "GraphEdge",
    "GraphNode",
    "InitResult",
    "NodeIn",
    "RdLabRelationSource",
    "RdLabThemeSource",
    "TaxonomyStore",
    "ThemeGraphError",
    "TopicStateStore",
    "add_edge",
    "add_node",
    "create_theme_run",
    "execute_theme_run",
    "init_graph",
    "load_taxonomy",
    "read_graph",
    "run_emerging_themes",
]
