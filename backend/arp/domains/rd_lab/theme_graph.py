"""The theme knowledge graph of one taxonomy version: `init`, read, propose a node, propose an edge.

Spec theme-knowledge-graph, slice 2. The vocabulary (node kinds, relations and which kind pairs they connect) is owned
by `arp.platform.semantic.ontology`; this module reads it and never lists a relation itself. Review, entries and the
ratified lock come in slice 3, the agent read tool in slice 4. Everything a caller proposes starts as `proposed`.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db.postgres_models import (
    ThemeGraphEdgeModel,
    ThemeGraphModel,
    ThemeGraphNodeModel,
    ThemeKnowledgeEntryModel,
)
from arp.db.session import transaction
from arp.domains.rd_lab.theme_graph_models import (
    EdgeIn,
    Graph,
    GraphEdge,
    GraphEntry,
    GraphNode,
    InitResult,
    NodeIn,
)
from arp.platform.semantic.ontology import THEME_GRAPH_EDGE_STORE, build_ontology
from arp.schemas.common import new_id
from arp.schemas.taxonomy import Taxonomy
from arp.schemas.thematic import ActivityDefinition
from arp.storage.taxonomy_store import TaxonomyStore

_SYSTEM = {"kind": "user", "id": "system"}  # who proposes what `init` copies from the taxonomy


class ThemeGraphError(Exception):
    """An error the API returns as `status_code` with `str(self)` as the detail."""

    status_code = 400


class NotFound(ThemeGraphError):
    status_code = 404


class Conflict(ThemeGraphError):
    status_code = 409


class Invalid(ThemeGraphError):
    status_code = 422


def _open_pairs() -> dict[str, set[tuple[str, str]]]:
    """Every theme graph relation, with the (from kind, to kind) pairs open in V1 (none: the relation is not in V1)."""
    pairs: dict[str, set[tuple[str, str]]] = {}
    for r in build_ontology(neo4j_configured=False, value_chain_built=False).relation_kinds:
        if r.store == THEME_GRAPH_EDGE_STORE:
            pairs.setdefault(r.kind.value, set())
            if r.available:
                pairs[r.kind.value].add((r.from_kind.value, r.to_kind.value))
    return pairs


_OPEN_PAIRS = _open_pairs()


def _check_relation(relation: str) -> None:
    if relation not in _OPEN_PAIRS:
        raise Invalid("unknown relation")
    if not _OPEN_PAIRS[relation]:
        raise Invalid(f"relation {relation} is not in V1")


def _check_kinds(relation: str, from_kind: str, to_kind: str) -> None:
    if (from_kind, to_kind) not in _OPEN_PAIRS[relation]:
        raise Invalid(f"{relation} does not allow {from_kind} -> {to_kind}")


def load_taxonomy(store: TaxonomyStore, taxonomy_id: str, version: int) -> Taxonomy:
    taxonomy = store.get(taxonomy_id, version)
    if taxonomy is None:
        raise NotFound("unknown taxonomy version")
    return taxonomy


def _taxonomy_title(taxonomy: Taxonomy) -> str:
    return f"Taxonomy {taxonomy.taxonomy_id} v{taxonomy.version}"


def _seed_item(taxonomy: Taxonomy, now: datetime, quote_source: dict | None) -> dict:
    """The provenance columns of something `init` copies from the taxonomy; approved only with a source quote."""
    return {
        "taxonomy_id": taxonomy.taxonomy_id, "taxonomy_version": taxonomy.version,
        "sources": [quote_source] if quote_source else [], "status": "approved" if quote_source else "proposed",
        "proposer": _SYSTEM, "proposed_at": now, "methodology_version": "taxonomy",
    }


def _activity_source(taxonomy: Taxonomy, activity: ActivityDefinition) -> dict | None:
    """The quote that lets `init` approve an activity; the taxonomy requires one for every human-approved activity."""
    c = activity.source_citation
    if not (activity.human_approved and c):
        return None
    return {"title": _taxonomy_title(taxonomy), "url": None, "doc_id": c.doc_id, "page": c.page, "quote": c.quote}


def _seed_rows(taxonomy: Taxonomy, now: datetime) -> tuple[list[ThemeGraphNodeModel], list[ThemeGraphEdgeModel]]:
    """The theme node and, per activity, a BusinessActivity node with its INCLUDES_ACTIVITY edge from the theme."""
    theme = taxonomy.theme
    theme_source = {"title": _taxonomy_title(taxonomy), "url": None, "doc_id": None, "page": None, "quote": theme.description}
    theme_node = ThemeGraphNodeModel(
        node_id=new_id("tgn"), kind="Theme", name=taxonomy.name, definition=theme.description,
        **_seed_item(taxonomy, now, theme_source))
    nodes, edges = [theme_node], []
    for activity in theme.activities:
        item = _seed_item(taxonomy, now, _activity_source(taxonomy, activity))
        node = ThemeGraphNodeModel(
            node_id=new_id("tgn"), kind="BusinessActivity", name=activity.name, definition=activity.in_scope_description,
            activity_id=activity.activity_id,
            industry_codes=[{"scheme": c.system, "code": c.code} for c in activity.sector_codes], **item)
        nodes.append(node)
        edges.append(ThemeGraphEdgeModel(
            edge_id=new_id("tge"), relation="INCLUDES_ACTIVITY", from_node_id=theme_node.node_id, to_node_id=node.node_id, **item))
    return nodes, edges


def _require_graph(session: Session, taxonomy: Taxonomy) -> None:
    if session.get(ThemeGraphModel, (taxonomy.taxonomy_id, taxonomy.version)) is None:
        raise NotFound("no graph")


def _in_graph(model, taxonomy: Taxonomy):
    return (model.taxonomy_id == taxonomy.taxonomy_id) & (model.taxonomy_version == taxonomy.version)


def init_graph(taxonomy: Taxonomy, created_by: str) -> InitResult:
    # shortcut: no copy-forward of an earlier version's graph and no removal of dropped activities yet (slice 3).
    with transaction() as session:
        if session.get(ThemeGraphModel, (taxonomy.taxonomy_id, taxonomy.version)):
            raise Conflict("graph exists")
        nodes, edges = _seed_rows(taxonomy, datetime.now(UTC))
        session.add(ThemeGraphModel(taxonomy_id=taxonomy.taxonomy_id, taxonomy_version=taxonomy.version, created_by=created_by))
        session.flush()
        session.add_all(nodes)
        session.flush()
        session.add_all(edges)
        return InitResult(created_nodes=[n.node_id for n in nodes], removed_nodes=[], copied_from_version=None)


def _rows(session: Session, model, taxonomy: Taxonomy, order) -> list:
    return list(session.scalars(select(model).where(_in_graph(model, taxonomy)).order_by(order)))


def read_graph(taxonomy: Taxonomy) -> Graph:
    with transaction() as session:
        _require_graph(session, taxonomy)
        return Graph(
            taxonomy_id=taxonomy.taxonomy_id, version=taxonomy.version, taxonomy_status=taxonomy.status.value,
            nodes=[GraphNode.model_validate(n) for n in _rows(session, ThemeGraphNodeModel, taxonomy, ThemeGraphNodeModel.node_id)],
            edges=[GraphEdge.model_validate(e) for e in _rows(session, ThemeGraphEdgeModel, taxonomy, ThemeGraphEdgeModel.edge_id)],
            entries=[GraphEntry.model_validate(e) for e in _rows(session, ThemeKnowledgeEntryModel, taxonomy, ThemeKnowledgeEntryModel.entry_id)])


def _proposal_columns(taxonomy: Taxonomy) -> dict:
    """What the server adds to a proposal: the graph key, status `proposed` and the time."""
    return {"taxonomy_id": taxonomy.taxonomy_id, "taxonomy_version": taxonomy.version, "status": "proposed",
            "proposed_at": datetime.now(UTC)}


def _check_activity_id(session: Session, taxonomy: Taxonomy, activity_id: str) -> None:
    if activity_id not in {a.activity_id for a in taxonomy.theme.activities}:
        raise Invalid(f"unknown activity_id {activity_id}")
    taken = session.scalar(select(ThemeGraphNodeModel.node_id).where(
        _in_graph(ThemeGraphNodeModel, taxonomy), ThemeGraphNodeModel.activity_id == activity_id,
        ThemeGraphNodeModel.status != "rejected"))
    if taken:
        raise Invalid("activity node exists")


def _check_external_ids(body: NodeIn) -> None:
    pairs = [(e.scheme, e.id) for e in body.external_ids]
    if len(set(pairs)) != len(pairs):
        raise Invalid("duplicate external id")


def add_node(taxonomy: Taxonomy, body: NodeIn) -> GraphNode:
    with transaction() as session:
        _require_graph(session, taxonomy)
        if body.kind == "Theme":
            raise Invalid("graph has a theme node")
        _check_external_ids(body)
        if body.activity_id is not None:
            _check_activity_id(session, taxonomy, body.activity_id)
        node = ThemeGraphNodeModel(node_id=new_id("tgn"), **_proposal_columns(taxonomy), **body.model_dump())
        session.add(node)
        session.flush()
        return GraphNode.model_validate(node)


def _end_node(session: Session, taxonomy: Taxonomy, node_id: str) -> ThemeGraphNodeModel:
    node = session.get(ThemeGraphNodeModel, (taxonomy.taxonomy_id, taxonomy.version, node_id))
    if node is None:
        raise Invalid("unknown node")
    return node


def add_edge(taxonomy: Taxonomy, body: EdgeIn) -> GraphEdge:
    with transaction() as session:
        _require_graph(session, taxonomy)
        _check_relation(body.relation)
        start, end = _end_node(session, taxonomy, body.from_node_id), _end_node(session, taxonomy, body.to_node_id)
        if start.node_id == end.node_id:
            raise Invalid("self loop")
        _check_kinds(body.relation, start.kind, end.kind)
        twin = session.scalar(select(ThemeGraphEdgeModel.edge_id).where(
            _in_graph(ThemeGraphEdgeModel, taxonomy), ThemeGraphEdgeModel.relation == body.relation,
            ThemeGraphEdgeModel.from_node_id == start.node_id, ThemeGraphEdgeModel.to_node_id == end.node_id))
        if twin:
            raise Conflict("edge exists")
        edge = ThemeGraphEdgeModel(edge_id=new_id("tge"), **_proposal_columns(taxonomy), **body.model_dump())
        session.add(edge)
        session.flush()
        return GraphEdge.model_validate(edge)
