"""`ontology_context` (spec ontology-context, slice 3): what the ontology knows about one company or one theme graph
node, as approved knowledge plus the company's exposures. Reads only; `RdLabThemeSource` calls it."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session

from arp.db import models as m
from arp.db.postgres_models import BomLineModel, BomModel, ThemeGraphNodeModel, ThemeNodeCodeModel
from arp.db.theme_exposure_read import current_exposures, node_exposures
from arp.domains.rd_lab.theme_graph import NotFound
from arp.domains.rd_lab.theme_graph_models import QueryThemeGraphResponse
from arp.domains.rd_lab.theme_graph_query import query_graph
from arp.platform.semantic import query_engine as qe
from arp.platform.semantic.trust import DEFAULT_TRUST_FLOOR, ProvenanceEnvelope
from arp.storage.taxonomy_store import TaxonomyStore

NodeKey = tuple[str, int, str]  # taxonomy_id, taxonomy_version, node_id


def _number(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def _envelope(today: date) -> ProvenanceEnvelope:
    return ProvenanceEnvelope(trust_floor=DEFAULT_TRUST_FLOOR, as_of=today.isoformat(), coverage_by_tier={},
                              missing_count=0)


def _approved_codes(s: Session, keys: set[NodeKey]) -> dict[NodeKey, list[qe.OntologyCodeLink]]:
    """The approved code links of the nodes, with the backbone label, sorted by scheme and code."""
    if not keys:
        return {}
    link = ThemeNodeCodeModel
    rows = s.execute(
        select(link, m.BackboneCode.label)
        .outerjoin(m.BackboneCode, (m.BackboneCode.scheme == link.scheme) & (m.BackboneCode.code == link.code))
        .where(tuple_(link.taxonomy_id, link.taxonomy_version, link.node_id).in_(keys), link.status == "approved")
        .order_by(link.scheme, link.code))
    out: dict[NodeKey, list[qe.OntologyCodeLink]] = defaultdict(list)
    for row, label in rows:
        out[row.taxonomy_id, row.taxonomy_version, row.node_id].append(
            qe.OntologyCodeLink(scheme=row.scheme, code=row.code, label=label, match=row.match))
    return out


def _path_names(graph: QueryThemeGraphResponse, node_id: str) -> list[str]:
    """Names from the theme node down to `node_id`, following the node's `path_to_theme`; empty without a path."""
    nodes = {n.node_id: n for n in graph.nodes}
    node = nodes.get(node_id)
    if node is None or node.distance is None:
        return []
    edges = {e.edge_id: e for e in graph.edges}
    names, here = [node.name], node_id
    for edge_id in node.path_to_theme:
        edge = edges[edge_id]
        here = edge.to_node_id if edge.from_node_id == here else edge.from_node_id
        names.append(nodes[here].name)
    return names[::-1]


def company_context(s: Session, store: TaxonomyStore, company_id: uuid.UUID, today: date) -> qe.OntologyContextResponse:
    company = s.get(m.Company, company_id)
    if company is None:
        raise qe.UnknownEntityError(f"unknown company {company_id}")
    rows = current_exposures(s, company_id)
    keys = {(e.taxonomy_id, e.taxonomy_version, e.node_id) for e in rows}
    names = {(n.taxonomy_id, n.taxonomy_version, n.node_id): n.name for n in s.scalars(
        select(ThemeGraphNodeModel).where(tuple_(ThemeGraphNodeModel.taxonomy_id, ThemeGraphNodeModel.taxonomy_version,
                                                 ThemeGraphNodeModel.node_id).in_(keys)))} if keys else {}
    graphs: dict[tuple[str, int], QueryThemeGraphResponse | None] = {}
    for taxonomy_id, version in sorted({k[:2] for k in keys}):
        try:
            graphs[taxonomy_id, version] = query_graph(store, qe.QueryThemeGraphRequest(taxonomy_id=taxonomy_id, version=version), today)
        except NotFound:
            graphs[taxonomy_id, version] = None
    codes = _approved_codes(s, keys)
    exposures = []
    for e in rows:
        key, graph = (e.taxonomy_id, e.taxonomy_version, e.node_id), graphs[e.taxonomy_id, e.taxonomy_version]
        exposures.append(qe.OntologyExposure(
            taxonomy_id=e.taxonomy_id, taxonomy_version=e.taxonomy_version, node_id=e.node_id, node_name=names[key],
            verdict=e.verdict, share=_number(e.share), share_low=_number(e.share_low), share_high=_number(e.share_high),
            basis=e.basis, run_id=e.run_id, path=_path_names(graph, e.node_id) if graph else [],
            codes=codes.get(key, [])))
    exposures.sort(key=lambda x: (x.taxonomy_id, x.taxonomy_version, x.node_name, x.node_id))
    k = m.CompanyClassification
    classes = s.scalars(select(k).where(k.company_id == company_id, k.valid_to.is_(None)).order_by(k.scheme, k.code))
    return qe.OntologyContextResponse(
        kind="company", company_id=str(company_id), name=company.name, exposures=exposures,
        classifications=[qe.OntologyClassification(scheme=c.scheme, code=c.code, share_pct=_number(c.share_pct), basis=c.basis)
                         for c in classes],
        provenance=_envelope(today))


def node_context(s: Session, store: TaxonomyStore, req: qe.OntologyContextRequest, today: date) -> qe.OntologyContextResponse:
    taxonomy_id, version, node_id = req.taxonomy_id, req.version, req.node_id
    try:
        graph = query_graph(store, qe.QueryThemeGraphRequest(taxonomy_id=taxonomy_id, version=version), today)
    except NotFound:
        raise qe.UnknownEntityError(f"no theme graph for {taxonomy_id} v{version}") from None
    nodes = {n.node_id: n for n in graph.nodes}
    node = nodes.get(node_id)
    if node is None:
        raise qe.UnknownEntityError(f"unknown node {node_id}")
    neighbours = [
        qe.OntologyNeighbour(relation=e.relation, direction="out" if e.from_node_id == node_id else "in",
                             node_id=other.node_id, name=other.name, kind=other.kind)
        for e in graph.edges if node_id in (e.from_node_id, e.to_node_id)
        for other in [nodes[e.to_node_id if e.from_node_id == node_id else e.from_node_id]]]
    neighbours.sort(key=lambda x: (x.relation, x.name, x.node_id))
    approved_lines = func.count(BomLineModel.line_id).filter(BomLineModel.status == "approved")
    boms = s.execute(
        select(BomModel.bom_id, BomModel.label, approved_lines)
        .outerjoin(BomLineModel, BomLineModel.bom_id == BomModel.bom_id)
        .where(BomModel.taxonomy_id == taxonomy_id, BomModel.taxonomy_version == version, BomModel.node_id == node_id)
        .group_by(BomModel.bom_id, BomModel.label).order_by(BomModel.label, BomModel.bom_id))
    return qe.OntologyContextResponse(
        kind="node",
        node=qe.OntologyNode(node_id=node.node_id, kind=node.kind, name=node.name, definition=node.definition,
                             status=node.status),
        codes=_approved_codes(s, {(taxonomy_id, version, node_id)}).get((taxonomy_id, version, node_id), []),
        neighbours=neighbours,
        boms=[qe.OntologyBom(bom_id=b, label=label, line_count=n) for b, label, n in boms],
        companies=[qe.OntologyNodeCompany(
            company_id=str(e.company_id), name=name, share=_number(e.share), share_low=_number(e.share_low),
            share_high=_number(e.share_high), basis=e.basis, run_id=e.run_id)
            for e, name in node_exposures(s, taxonomy_id, version, node_id, qe.ONTOLOGY_CONTEXT_COMPANIES)],
        provenance=_envelope(today))
