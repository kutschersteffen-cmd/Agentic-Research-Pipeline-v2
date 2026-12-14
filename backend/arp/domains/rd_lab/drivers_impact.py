"""What a driver reaches: nodes along the flow edges, and the companies exposed to them (spec theme-drivers, slice 2).

Only approved links, approved nodes and approved edges count (Decisions 5 to 8). The read lists and does not score:
a hit carries the node's band and the company's share side by side.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db import models as m
from arp.db.postgres_models import (
    DriverLinkModel,
    DriverModel,
    ThemeGraphEdgeModel,
    ThemeGraphModel,
    ThemeGraphNodeModel,
    ThemeNodeCodeModel,
)
from arp.db.session import transaction
from arp.db.theme_exposure_read import node_exposures
from arp.domains.rd_lab.drivers import BANDS
from arp.domains.rd_lab.theme_graph import NotFound
from arp.domains.rd_lab.theme_graph_models import Graph, GraphEdge, GraphNode
from arp.domains.rd_lab.theme_graph_query import select_items
from arp.domains.rd_lab.theme_graph_trace import flow_edges, signed_steps
from arp.platform.semantic.query_engine import (
    CompanyDriver,
    CompanyDrivers,
    DriverHit,
    DriverImpact,
    DriverImpactCompany,
    DriverImpactNode,
    UnknownEntityError,
)

MAX_COMPANIES = 200
SKIPPED_KINDS = frozenset({"Theme", "SubTheme"})  # a driver acts on something concrete; the walk stops short of them
UPSTREAM = frozenset({"demand", "subsidy", "ban"})  # cost and supply walk downstream, competition does not walk

Graphs = dict[tuple[str, int], Graph | None]
_Key = tuple[str, int, str, str]  # taxonomy id, version, node id, direction


def _graph(s: Session, graphs: Graphs, taxonomy_id: str, version: int) -> Graph | None:
    """The approved nodes and edges of one graph version valid today, `None` when it has no graph; read once per call.
    Read from the tables, so a version needs no entry in the taxonomy store."""
    if (taxonomy_id, version) not in graphs:
        graphs[taxonomy_id, version] = None
        if s.get(ThemeGraphModel, (taxonomy_id, version)) is not None:
            node, edge = ThemeGraphNodeModel, ThemeGraphEdgeModel
            in_version = (node.taxonomy_id == taxonomy_id) & (node.taxonomy_version == version)
            graph = Graph(
                taxonomy_id=taxonomy_id, version=version, taxonomy_status="", entries=[],
                nodes=[GraphNode.model_validate(n) for n in s.scalars(select(node).where(in_version))],
                edges=[GraphEdge.model_validate(e) for e in s.scalars(select(edge).where(
                    (edge.taxonomy_id == taxonomy_id) & (edge.taxonomy_version == version)))])
            graphs[taxonomy_id, version] = select_items(graph, False, datetime.now(UTC).date())
    return graphs[taxonomy_id, version]


def _starts(s: Session, link: DriverLinkModel) -> list[tuple[str, int, str, str]]:
    """Where a link starts: its node, or every node with an approved row of the same code on any version."""
    if link.target == "node":
        return [(link.taxonomy_id, link.taxonomy_version, link.node_id, "node")]
    row = ThemeNodeCodeModel
    return [(*key, "code") for key in s.execute(
        select(row.taxonomy_id, row.taxonomy_version, row.node_id)
        .where(row.scheme == link.scheme, row.code == link.code, row.status == "approved"))]


def _reached(graph: Graph, node_id: str, link: DriverLinkModel) -> dict[str, int]:
    """Step per node reached from `node_id` by the link's mechanism and band (Decision 5)."""
    kinds = {n.node_id: n.kind for n in graph.nodes}
    if kinds.get(node_id, "Theme") in SKIPPED_KINDS:
        return {}
    flow = [(up, down, e) for up, down, e in flow_edges(graph.edges)
            if kinds[up] not in SKIPPED_KINDS and kinds[down] not in SKIPPED_KINDS]
    depth = 0 if link.mechanism == "competition" else BANDS.index(link.band)
    steps = signed_steps(flow, node_id, "up" if link.mechanism in UPSTREAM else "down", depth)
    return {n: abs(step) for n, step in steps.items()}


def _nodes(s: Session, graphs: Graphs, links: list[DriverLinkModel]) -> list[DriverImpactNode]:
    """One entry per node and direction; the stronger band wins, then the smaller step, then the smaller link id."""
    best: dict[_Key, tuple[tuple, DriverImpactNode]] = {}
    for link in links:
        for taxonomy_id, version, start, via in _starts(s, link):
            graph = _graph(s, graphs, taxonomy_id, version)
            if graph is None:
                continue
            by_id = {n.node_id: n for n in graph.nodes}
            for node_id, step in _reached(graph, start, link).items():
                band = BANDS[BANDS.index(link.band) - step]
                entry = DriverImpactNode(
                    taxonomy_id=taxonomy_id, taxonomy_version=version, node_id=node_id, node_name=by_id[node_id].name,
                    node_kind=by_id[node_id].kind, step=step, via=via if step == 0 else "flow", link_id=link.link_id,
                    direction=link.direction, mechanism=link.mechanism, band=band)
                rank = (-BANDS.index(band), step, link.link_id)
                key = (taxonomy_id, version, node_id, link.direction)
                if key not in best or rank < best[key][0]:
                    best[key] = (rank, entry)
    return sorted((e for _, e in best.values()),
                  key=lambda e: (-BANDS.index(e.band), e.step, e.taxonomy_id, e.taxonomy_version, e.node_name))


def _share(value: Any) -> float | None:
    return None if value is None else float(value)


def _hits(s: Session, nodes: list[DriverImpactNode], links: list[DriverLinkModel],
          only: UUID | None = None) -> dict[UUID, list[DriverHit]]:
    """Per company its hits: include exposures on the reached nodes (Decision 8), current classifications on the
    code links (Decision 6b). Best band first, then largest share (none last), then step. `only` reads one company."""
    out: dict[UUID, list[DriverHit]] = {}
    for n in nodes:
        for e in node_exposures(s, n.taxonomy_id, n.taxonomy_version, n.node_id, only):
            out.setdefault(e.company_id, []).append(DriverHit(
                source="exposure", taxonomy_id=n.taxonomy_id, taxonomy_version=n.taxonomy_version, node_id=n.node_id,
                node_name=n.node_name, scheme=None, code=None, step=n.step, direction=n.direction,
                mechanism=n.mechanism, band=n.band, share=_share(e.share), share_low=_share(e.share_low),
                share_high=_share(e.share_high), basis=e.basis, run_id=e.run_id))
    k = m.CompanyClassification
    for link in (x for x in links if x.target == "code"):
        query = select(k).where(k.scheme == link.scheme, k.code == link.code, k.valid_to.is_(None))
        for c in s.scalars(query.where(k.company_id == only) if only else query):
            share = None if c.share_pct is None else float(c.share_pct) / 100
            out.setdefault(c.company_id, []).append(DriverHit(
                source="classification", taxonomy_id=None, taxonomy_version=None, node_id=None, node_name=None,
                scheme=link.scheme, code=link.code, step=0, direction=link.direction, mechanism=link.mechanism,
                band=link.band, share=share, share_low=None, share_high=None, basis=c.basis, run_id=None))
    for hits in out.values():
        hits.sort(key=lambda h: (-BANDS.index(h.band), h.share is None, -(h.share or 0), h.step,
                                 h.node_name or "", h.code or ""))
    return out


def _first(hits: list[DriverHit]) -> tuple:
    return (-BANDS.index(hits[0].band), hits[0].share is None, -(hits[0].share or 0))


def _approved_links(s: Session, driver_id: str | None = None) -> dict[str, list[DriverLinkModel]]:
    """Approved links per driver (one driver, or all), by link id."""
    query = select(DriverLinkModel).where(DriverLinkModel.status == "approved").order_by(DriverLinkModel.link_id)
    out: dict[str, list[DriverLinkModel]] = {}
    for link in s.scalars(query.where(DriverLinkModel.driver_id == driver_id) if driver_id else query):
        out.setdefault(link.driver_id, []).append(link)
    return out


def driver_impact(driver_id: str) -> DriverImpact:
    """Nodes (best band first) and companies (at most 200, `companies_more` counts the rest)."""
    with transaction() as s:
        if s.get(DriverModel, driver_id) is None:
            raise NotFound("unknown driver")
        links = _approved_links(s, driver_id).get(driver_id, [])
        nodes = _nodes(s, {}, links)
        hits = _hits(s, nodes, links)
        names = {c.id: c.name for c in s.scalars(select(m.Company).where(m.Company.id.in_(list(hits))))}
        companies = [DriverImpactCompany(company_id=str(c), name=names[c], hits=h) for c, h in sorted(
            hits.items(), key=lambda item: (*_first(item[1]), names[item[0]]))]
    return DriverImpact(driver_id=driver_id, nodes=nodes, companies=companies[:MAX_COMPANIES],
                        companies_more=max(0, len(companies) - MAX_COMPANIES))


def company_drivers(company_id: UUID) -> CompanyDrivers:
    """The drivers with at least one hit on this company, best first hit first, then driver title."""
    graphs: Graphs = {}
    found: list[tuple[tuple, CompanyDriver]] = []
    with transaction() as s:
        links = _approved_links(s)
        for driver in s.scalars(select(DriverModel).where(DriverModel.driver_id.in_(list(links)))):
            mine = _hits(s, _nodes(s, graphs, links[driver.driver_id]), links[driver.driver_id], company_id).get(company_id)
            if mine:
                found.append(((*_first(mine), driver.title.casefold(), driver.driver_id), CompanyDriver(
                    driver_id=driver.driver_id, title=driver.title, kind=driver.kind, stage=driver.stage, hits=mine)))
    return CompanyDrivers(company_id=str(company_id), drivers=[d for _, d in sorted(found, key=lambda f: f[0])])


def read_driver_impact(driver_id: str | None, company_id: UUID | None) -> DriverImpact | CompanyDrivers:
    """The agent read: by driver or by company, with the errors the semantic routes answer as 404."""
    if driver_id is not None:
        try:
            return driver_impact(driver_id)
        except NotFound:
            raise UnknownEntityError("unknown driver") from None
    with transaction() as s:
        if s.get(m.Company, company_id) is None:
            raise UnknownEntityError(f"unknown company {company_id}")
    return company_drivers(company_id)
