"""Public facade for the R&D Lab bounded context."""

from __future__ import annotations

from arp.domains.rd_lab.semantic import RdLabRelationSource, RdLabThemeSource
from arp.domains.rd_lab.theme_catalog import sector_gaps
from arp.domains.rd_lab.theme_graph import (
    ThemeGraphError,
    add_edge,
    add_node,
    init_graph,
    load_taxonomy,
    read_graph,
)
from arp.domains.rd_lab.theme_graph_check import check_graph
from arp.domains.rd_lab.theme_graph_io import export_json, import_json
from arp.domains.rd_lab.theme_graph_models import (
    EdgeIn,
    EntryIn,
    Graph,
    GraphEdge,
    GraphEntry,
    GraphNode,
    InitResult,
    NodeIn,
    QueryThemeGraphResponse,
    QueueItem,
    ReviewIn,
)
from arp.domains.rd_lab.theme_graph_review import add_entry, review_item, review_queue
from arp.domains.rd_lab.theme_graph_turtle import export_turtle
from arp.emerging_themes.pipeline import run_emerging_themes
from arp.research.pipeline import create_theme_run, execute_theme_run
from arp.storage.taxonomy_store import TaxonomyStore
from arp.storage.topic_store import TopicStateStore

DOMAIN_NAME = "rd_lab"

__all__ = [
    "DOMAIN_NAME",
    "EdgeIn",
    "EntryIn",
    "Graph",
    "GraphEdge",
    "GraphEntry",
    "GraphNode",
    "InitResult",
    "NodeIn",
    "QueryThemeGraphResponse",
    "QueueItem",
    "RdLabRelationSource",
    "RdLabThemeSource",
    "ReviewIn",
    "TaxonomyStore",
    "ThemeGraphError",
    "TopicStateStore",
    "add_edge",
    "add_entry",
    "add_node",
    "check_graph",
    "create_theme_run",
    "execute_theme_run",
    "export_json",
    "export_turtle",
    "import_json",
    "init_graph",
    "load_taxonomy",
    "read_graph",
    "review_item",
    "review_queue",
    "run_emerging_themes",
    "sector_gaps",
]
