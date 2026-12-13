"""The ontology around a company or a theme graph node (spec ontology-context, slice 3, `ontology_context`).

A company's context is its newest exposures per taxonomy, each with the node's path to the theme and the node's
approved codes. A node's context is its approved codes, neighbours, bills of materials and the companies exposed to it.
Approved knowledge only (Decision 9); exposures come from runs and carry their verdict.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from arp.db import models as m
from arp.db.postgres_models import BomLineModel, BomModel, ThemeGraphNodeModel, ThemeNodeCodeModel
from arp.db.theme_exposure_read import current_exposures, node_exposures
from arp.domains.rd_lab.theme_graph import NotFound, load_taxonomy, read_graph
from arp.domains.rd_lab.theme_graph_query import names_to_theme, select_items
from arp.platform.semantic.query_engine import (
    CompanyClassificationSummary,
    CompanyNodeExposure,
    NodeCompany,
    OntologyBom,
    OntologyCode,
    OntologyContextRequest,
    OntologyContextResponse,
    OntologyNeighbour,
    OntologyNode,
    UnknownEntityError,
)
from arp.platform.semantic.trust import DEFAULT_TRUST_FLOOR, ProvenanceEnvelope
from arp.storage.taxonomy_store import TaxonomyStore

NODE_COMPANIES = 50


def _provenance() -> ProvenanceEnvelope:
    return ProvenanceEnvelope(trust_floor=DEFAULT_TRUST_FLOOR, as_of=datetime.now(UTC).date().isoformat(),
                              coverage_by_tier={}, missing_count=0)


def _number(value) -> float | None:
    return None if value is None else float(value)


def _by_share(share: float | None, name: str) -> tuple:
    """Largest share first, no share last, then by name."""
    return (share is None, -(share or 0), name)


def _approved_codes(s: Session, taxonomy_id: str, version: int, node_ids: set[str]) -> dict[str, list[OntologyCode]]:
    link = ThemeNodeCodeModel
    rows = s.execute(
        select(link.node_id, link.scheme, link.code, link.match, m.BackboneCode.label)
        .outerjoin(m.BackboneCode, (m.BackboneCode.scheme == link.scheme) & (m.BackboneCode.code == link.code))
        .where(link.taxonomy_id == taxonomy_id, link.taxonomy_version == version, link.status == "approved",
               link.node_id.in_(node_ids))
        .order_by(link.node_id, link.scheme, link.code))
    out: dict[str, list[OntologyCode]] = {}
    for node_id, scheme, code, match, label in rows:
        out.setdefault(node_id, []).append(OntologyCode(scheme=scheme, code=code, label=label, match=match))
    return out


def _approved_graph(store: TaxonomyStore, taxonomy_id: str, version: int):
    """The approved items of one graph version valid today; `NotFound` without a taxonomy version or graph."""
    return select_items(read_graph(load_taxonomy(store, taxonomy_id, version)), False, datetime.now(UTC).date())


def company_context(s: Session, store: TaxonomyStore, req: OntologyContextRequest) -> OntologyContextResponse:
    """Exposures are ordered by share (none last), then node name, then taxonomy id."""
    company = s.get(m.Company, req.company_id)
    if company is None:
        raise UnknownEntityError(f"unknown company {req.company_id}")
    rows = current_exposures(s, company.id)
    node = ThemeGraphNodeModel
    names = {(n.taxonomy_id, n.taxonomy_version, n.node_id): n.name for n in s.scalars(
        select(node).where(node.taxonomy_id.in_({e.taxonomy_id for e in rows}),
                           node.node_id.in_({e.node_id for e in rows})))} if rows else {}
    paths, codes = {}, {}
    for taxonomy_id, version in {(e.taxonomy_id, e.taxonomy_version) for e in rows}:
        try:
            graph = _approved_graph(store, taxonomy_id, version)
        except NotFound:
            paths[taxonomy_id, version], codes[taxonomy_id, version] = {}, {}
            continue
        paths[taxonomy_id, version] = names_to_theme(graph)
        approved = {n.node_id for n in graph.nodes}  # a rejected node's codes are not approved knowledge (Decision 9)
        codes[taxonomy_id, version] = _approved_codes(s, taxonomy_id, version, approved & {e.node_id for e in rows})
    exposures = [CompanyNodeExposure(
        taxonomy_id=e.taxonomy_id, taxonomy_version=e.taxonomy_version, node_id=e.node_id,
        node_name=names[e.taxonomy_id, e.taxonomy_version, e.node_id], verdict=e.verdict, share=_number(e.share),
        share_low=_number(e.share_low), share_high=_number(e.share_high), basis=e.basis, run_id=e.run_id,
        path=paths[e.taxonomy_id, e.taxonomy_version].get(e.node_id, []),
        codes=codes[e.taxonomy_id, e.taxonomy_version].get(e.node_id, [])) for e in rows]
    k = m.CompanyClassification
    classes = s.scalars(select(k).where(k.company_id == company.id, k.valid_to.is_(None)).order_by(k.scheme, k.code))
    return OntologyContextResponse(
        kind="company", company_id=str(company.id), name=company.name,
        exposures=sorted(exposures, key=lambda x: (*_by_share(x.share, x.node_name), x.taxonomy_id)),
        classifications=[CompanyClassificationSummary(
            scheme=c.scheme, code=c.code, share_pct=_number(c.share_pct), basis=c.basis) for c in classes],
        provenance=_provenance())


def _boms(s: Session, taxonomy_id: str, version: int, node_id: str) -> list[OntologyBom]:
    approved = func.count(BomLineModel.line_id).filter(BomLineModel.status == "approved")
    rows = s.execute(
        select(BomModel.bom_id, BomModel.label, approved).outerjoin(BomLineModel, BomLineModel.bom_id == BomModel.bom_id)
        .where(BomModel.taxonomy_id == taxonomy_id, BomModel.taxonomy_version == version, BomModel.node_id == node_id)
        .group_by(BomModel.bom_id, BomModel.label).order_by(BomModel.bom_id))
    return [OntologyBom(bom_id=bom_id, label=label, line_count=n) for bom_id, label, n in rows]


def _companies(s: Session, taxonomy_id: str, version: int, node_id: str) -> list[NodeCompany]:
    rows = node_exposures(s, taxonomy_id, version, node_id)
    names = {c.id: c.name for c in s.scalars(select(m.Company).where(m.Company.id.in_({e.company_id for e in rows})))}
    out = [NodeCompany(company_id=str(e.company_id), name=names[e.company_id], share=_number(e.share),
                       share_low=_number(e.share_low), share_high=_number(e.share_high), basis=e.basis, run_id=e.run_id)
           for e in rows]
    return sorted(out, key=lambda c: _by_share(c.share, c.name))[:NODE_COMPANIES]


def node_context(s: Session, store: TaxonomyStore, req: OntologyContextRequest) -> OntologyContextResponse:
    taxonomy_id, version, node_id = req.taxonomy_id, req.version, req.node_id
    try:
        graph = _approved_graph(store, taxonomy_id, version)
    except NotFound:
        raise UnknownEntityError(f"no theme graph for {taxonomy_id} v{version}") from None
    nodes = {n.node_id: n for n in graph.nodes}
    if node_id not in nodes:
        raise UnknownEntityError(f"unknown node {node_id}")
    node = nodes[node_id]
    neighbours = [
        OntologyNeighbour(relation=e.relation, direction="out" if e.from_node_id == node_id else "in",
                          node_id=other.node_id, name=other.name, kind=other.kind)
        for e in graph.edges if node_id in (e.from_node_id, e.to_node_id)
        for other in [nodes[e.to_node_id if e.from_node_id == node_id else e.from_node_id]]]
    return OntologyContextResponse(
        kind="node", node=OntologyNode(node_id=node.node_id, kind=node.kind, name=node.name,
                                       definition=node.definition, status=node.status),
        codes=_approved_codes(s, taxonomy_id, version, {node_id}).get(node_id, []),
        neighbours=sorted(neighbours, key=lambda n: (n.relation, n.name)),
        boms=_boms(s, taxonomy_id, version, node_id), companies=_companies(s, taxonomy_id, version, node_id),
        provenance=_provenance())
