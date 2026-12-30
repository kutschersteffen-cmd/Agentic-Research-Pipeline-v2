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
from arp.research.taxonomy_schema import ActivityFacts, activity_field_set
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


def activity_facts(graph: Graph, today: date) -> dict[str, ActivityFacts]:
    """What the approved graph says about each activity (keyed as `activity_words`): the parts and the materials that lead to
    its products, and the technologies it uses. A product is a box the activity leads to with PRODUCES, PROVIDES_SERVICE or USES_TECHNOLOGY."""
    approved = select_items(graph, include_proposed=False, as_of=today)
    nodes = {n.node_id: n for n in approved.nodes}
    facts: dict[str, ActivityFacts] = {}
    for activity in _by_name([n for n in approved.nodes if n.kind == "BusinessActivity"]):
        products = {e.to_node_id for e in approved.edges if e.relation in _OWN and e.from_node_id == activity.node_id}
        feeding = [(e.relation, nodes[e.from_node_id]) for e in approved.edges if e.to_node_id in products and e.from_node_id in nodes]
        parts = _by_name([n for r, n in feeding if r == "COMPONENT_OF" and n.kind == "ProductTechnology" and n.node_id not in products])
        materials = _by_name([n for r, n in feeding if r in _FEEDS and n.kind == "InputMaterial"])
        technologies = _by_name([nodes[e.to_node_id] for e in approved.edges if e.relation == "USES_TECHNOLOGY" and e.from_node_id == activity.node_id])
        facts.setdefault(activity.activity_id or activity.node_id, ActivityFacts(
            parts=tuple(dict.fromkeys(n.name for n in parts)), materials=tuple(dict.fromkeys(n.name for n in materials)),
            technologies=tuple(dict.fromkeys(n.name for n in technologies))))
    return facts


def graph_facts(taxonomy: Taxonomy) -> dict[str, ActivityFacts]:
    """`activity_facts` of the version's graph as of today; none when the version has no graph."""
    return activity_facts(read_graph_or_empty(taxonomy), datetime.now(UTC).date())
