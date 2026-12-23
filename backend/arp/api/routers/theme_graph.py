"""Theme knowledge graph API (spec theme-knowledge-graph, slices 2 and 3): start a graph for a taxonomy version, read
it, propose nodes, edges and entries, review them. Router auth is `authorize` (viewer reads, analyst writes); a review
also needs role `approver`; errors are `ThemeGraphError`s."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query

from arp.api.auth import Principal, current_user, require_role
from arp.api.deps import get_run_store, get_taxonomy_store, settings_dep
from arp.config import Settings
from arp.db.runs import RunStore
from arp.db.session import require_dsn
from arp.domains.rd_lab import public as rd_lab
from arp.domains.rd_lab.public import (
    CodeIn,
    CodeReviewIn,
    Direction,
    EdgeIn,
    EntryIn,
    Graph,
    GraphEdge,
    GraphEntry,
    GraphNode,
    InitResult,
    NodeCode,
    NodeIn,
    QueueItem,
    ReviewIn,
    SchemaPreview,
    Status,
    SynthesizeRequest,
    SynthesizeResult,
    TaxonomyStore,
    TraceResponse,
)
from arp.domains.rd_lab.theme_builder.approval import require_not_in_review
from arp.domains.rd_lab.theme_builder.store import BuilderStore
from arp.schemas.taxonomy import Taxonomy

router = APIRouter(prefix="/api/theme-graph/{taxonomy_id}/{version}", tags=["theme-graph"])


def taxonomy_version(taxonomy_id: str, version: int, store: TaxonomyStore = Depends(get_taxonomy_store)) -> Taxonomy:
    return rd_lab.load_taxonomy(store, taxonomy_id, version)


def open_version(taxonomy: Taxonomy = Depends(taxonomy_version), settings: Settings = Depends(settings_dep)) -> Taxonomy:
    """A version whose graph may change: not one that waits for a second person's approval in the Theme Builder."""
    require_not_in_review(BuilderStore(require_dsn(settings)), taxonomy)
    return taxonomy


@router.post("/init", status_code=201, response_model=InitResult)
def init(taxonomy: Taxonomy = Depends(open_version), user: Principal = Depends(current_user),
         run_store: RunStore = Depends(get_run_store)) -> InitResult:
    result = rd_lab.init_graph(taxonomy, user.user_id)
    rd_lab.sync_after_graph_init(run_store, taxonomy.taxonomy_id, taxonomy.version)  # runs that finished before the graph existed
    return result


@router.post("/synthesize", status_code=201, response_model=SynthesizeResult)
def synthesize(body: SynthesizeRequest, taxonomy: Taxonomy = Depends(open_version)) -> SynthesizeResult:
    return rd_lab.synthesize_graph(taxonomy, body)


@router.get("", response_model=Graph)
def read(taxonomy: Taxonomy = Depends(taxonomy_version)) -> Graph:
    """The graph of a version; one that never had a graph answers 200 with empty lists (the other routes answer 404 `no graph`)."""
    return rd_lab.read_graph_or_empty(taxonomy)


@router.get("/trace", response_model=TraceResponse)
def trace(
    node: str,
    direction: Direction = "both",
    depth: int = Query(2, ge=1, le=3),
    include_proposed: bool = True,
    taxonomy: Taxonomy = Depends(taxonomy_version),
) -> TraceResponse:
    return rd_lab.trace_graph(rd_lab.read_graph(taxonomy), node, direction, depth, include_proposed, datetime.now(UTC).date())


@router.get("/schema-preview", response_model=SchemaPreview)
def schema_preview(taxonomy: Taxonomy = Depends(taxonomy_version)) -> SchemaPreview:
    return rd_lab.preview_schema(rd_lab.read_graph(taxonomy), taxonomy.taxonomy_id, taxonomy.version, datetime.now(UTC).date())


@router.post("/nodes", status_code=201, response_model=GraphNode)
def propose_node(body: NodeIn, taxonomy: Taxonomy = Depends(open_version)) -> GraphNode:
    return rd_lab.add_node(taxonomy, body)


@router.post("/edges", status_code=201, response_model=GraphEdge)
def propose_edge(body: EdgeIn, taxonomy: Taxonomy = Depends(open_version)) -> GraphEdge:
    return rd_lab.add_edge(taxonomy, body)


@router.post("/entries", status_code=201, response_model=GraphEntry)
def propose_entry(body: EntryIn, taxonomy: Taxonomy = Depends(open_version)) -> GraphEntry:
    return rd_lab.add_entry(taxonomy, body)


@router.get("/queue", response_model=list[QueueItem])
def queue(taxonomy: Taxonomy = Depends(taxonomy_version)) -> list[QueueItem]:
    return rd_lab.review_queue(taxonomy)


@router.post("/review", response_model=GraphNode | GraphEdge | GraphEntry)
def review(
    body: ReviewIn, user: Principal = Depends(require_role("approver")), taxonomy: Taxonomy = Depends(open_version)
) -> GraphNode | GraphEdge | GraphEntry:
    return rd_lab.review_item(taxonomy, body, user.user_id)


@router.get("/codes", response_model=list[NodeCode])
def codes(node_id: str | None = None, status: Status | None = None, taxonomy: Taxonomy = Depends(taxonomy_version)) -> list[NodeCode]:
    return rd_lab.list_codes(taxonomy, node_id, status)


@router.post("/codes", status_code=201, response_model=NodeCode)
def propose_code(body: CodeIn, taxonomy: Taxonomy = Depends(taxonomy_version), user: Principal = Depends(current_user)) -> NodeCode:
    return rd_lab.propose_code(taxonomy, body, user.user_id)


@router.post("/codes/review", response_model=NodeCode)
def review_code(
    body: CodeReviewIn, user: Principal = Depends(require_role("approver")), taxonomy: Taxonomy = Depends(taxonomy_version)
) -> NodeCode:
    return rd_lab.review_code(taxonomy, body, user.user_id, user.approves_own)
