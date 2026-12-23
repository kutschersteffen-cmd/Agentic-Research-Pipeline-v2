"""Preview of the extraction fields and search words the approved theme graph would give (spec theme-graph-view,
slice 2). It only reads: the schema register and the taxonomy are not touched; the Schema Workbench saves and releases."""

from __future__ import annotations

from datetime import UTC, date, datetime

from arp.domains.rd_lab.theme_graph import read_graph_or_empty
from arp.domains.rd_lab.theme_graph_models import (
    Graph,
    GraphNode,
    LeftOut,
    PreviewActivity,
    PreviewField,
    SchemaPreview,
)
from arp.domains.rd_lab.theme_graph_query import select_items
from arp.research.taxonomy_schema import activity_field_set
from arp.schemas.taxonomy import Taxonomy
from arp.schemas.thematic import ActivityDefinition

MAX_WORDS = 40
# Relations that run from an activity to what it makes or uses, and the relations that feed those nodes from upstream.
_OWN = {"PRODUCES", "PROVIDES_SERVICE", "USES_TECHNOLOGY"}
_FEEDS = {"INPUT_TO", "COMPONENT_OF", "PROCESSED_INTO"}


def _terms(node: GraphNode) -> list[str]:
    return [node.name, *node.synonyms, *node.abbreviations, *(node.translations[k] for k in sorted(node.translations))]


def _by_name(nodes: list[GraphNode]) -> list[GraphNode]:
    return sorted(nodes, key=lambda n: (n.name.casefold(), n.node_id))


def _words(activity: GraphNode, graph: Graph, nodes: dict[str, GraphNode]) -> list[str]:
    own = {e.to_node_id for e in graph.edges if e.relation in _OWN and e.from_node_id == activity.node_id}
    fed = {e.from_node_id for e in graph.edges if e.relation in _FEEDS and e.to_node_id in own}
    groups = [[activity], _by_name([nodes[i] for i in own]), _by_name([nodes[i] for i in fed - own - {activity.node_id}])]
    first_spelling: dict[str, str] = {}  # casefolded term -> the spelling met first
    for node in (n for group in groups for n in group):
        for term in _terms(node):
            first_spelling.setdefault(term.casefold(), term)
    return list(first_spelling.values())[:MAX_WORDS]


def preview_schema(graph: Graph, taxonomy_id: str, version: int, today: date) -> SchemaPreview:
    approved = select_items(graph, include_proposed=False, as_of=today)
    nodes = {n.node_id: n for n in approved.nodes}
    activities = []
    for node in _by_name([n for n in approved.nodes if n.kind == "BusinessActivity"]):
        words = _words(node, approved, nodes)
        definition = ActivityDefinition(
            activity_id=node.activity_id or node.node_id, name=node.name, in_scope_description=node.definition,
            out_of_scope_description="", seed_keywords=words,
        )
        fields = [PreviewField(field_id=f.field_id, name=f.name, data_type=f.data_type.value)
                  for f in activity_field_set(definition, taxonomy_id, version)]
        activities.append(PreviewActivity(node_id=node.node_id, name=node.name, field_count=len(fields), words=words, fields=fields))
    left_out = [LeftOut(node_id=n.node_id, name=n.name) for n in _by_name(
        [n for n in graph.nodes if n.kind == "BusinessActivity" and n.status == "proposed"])]
    return SchemaPreview(taxonomy_id=taxonomy_id, version=version, activities=activities, left_out=left_out)


def activity_words(graph: Graph, taxonomy_id: str, version: int, today: date) -> dict[str, list[str]]:
    """The preview's search words per activity id: an approved activity node's `activity_id`, else its `node_id`."""
    activity_of = {n.node_id: n.activity_id or n.node_id for n in graph.nodes}
    words: dict[str, list[str]] = {}
    for activity in preview_schema(graph, taxonomy_id, version, today).activities:
        words.setdefault(activity_of[activity.node_id], activity.words)
    return words


def graph_words(taxonomy: Taxonomy) -> dict[str, list[str]]:
    """`activity_words` of the version's graph as of today; none when the version has no graph."""
    return activity_words(read_graph_or_empty(taxonomy), taxonomy.taxonomy_id, taxonomy.version, datetime.now(UTC).date())
