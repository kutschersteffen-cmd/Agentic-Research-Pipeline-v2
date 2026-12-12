"""Cycle-safe, deduplicated multi-hop Economic Value-Chain shock propagation."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class EdgeRecord:
    source_node_id: str
    target_node_id: str
    edge_type: str
    criticality_score: float


@dataclass(frozen=True)
class IssuerLinkRecord:
    issuer_id: str
    vc_node_id: str
    role: str
    revenue_share_est: float
    status: str


@dataclass(frozen=True)
class ShockPath:
    node_ids: tuple[str, ...]
    attenuation: float


@dataclass(frozen=True)
class IssuerShockExposure:
    issuer_id: str
    effective_exposure_factor: float
    risk_weighted_aum_usd: float
    contributing_paths: tuple[ShockPath, ...]
    matched_nodes: tuple[str, ...]


def propagate_shock(
    origin_node_id: str,
    edges: list[EdgeRecord],
    issuer_links: list[IssuerLinkRecord],
    issuer_aum_usd: dict[str, float],
    max_hops: int = 3,
    min_attenuation: float = 0.05,
    include_unverified: bool = True,
) -> list[IssuerShockExposure]:
    """Deterministic multi-hop shock propagation with formal invariants:
    - Cycle safety: a path never revisits a node (guaranteed termination).
    - Bounded depth: path length <= max_hops edges.
    - No diamond double-counting: per-node impact uses max path attenuation (not sum),
      and per-issuer total exposure is capped at 1.0 (100% of consolidated AUM).
    """
    if max_hops < 0:
        raise ValueError("max_hops must be >= 0")

    adj: dict[str, list[EdgeRecord]] = defaultdict(list)
    for e in edges:
        adj[e.source_node_id].append(e)

    # Track best attenuation and contributing paths for each reached node
    node_paths: dict[str, list[ShockPath]] = defaultdict(list)
    node_paths[origin_node_id].append(ShockPath(node_ids=(origin_node_id,), attenuation=1.0))

    frontier: list[ShockPath] = [ShockPath(node_ids=(origin_node_id,), attenuation=1.0)]

    for _hop in range(max_hops):
        next_frontier: list[ShockPath] = []
        for path in frontier:
            curr = path.node_ids[-1]
            for edge in adj.get(curr, []):
                if edge.target_node_id in path.node_ids:
                    continue  # Cycle guard
                new_att = round(path.attenuation * max(0.0, min(1.0, edge.criticality_score)), 6)
                if new_att < min_attenuation:
                    continue
                new_path = ShockPath(
                    node_ids=path.node_ids + (edge.target_node_id,),
                    attenuation=new_att,
                )
                node_paths[edge.target_node_id].append(new_path)
                next_frontier.append(new_path)
        frontier = next_frontier
        if not frontier:
            break

    # Deduplicate per node: max attenuation across paths reaching that node
    node_max_att: dict[str, float] = {
        nid: max(p.attenuation for p in paths) for nid, paths in node_paths.items()
    }

    # Aggregate to issuers without double-counting: sum(node_att * rev_share) capped at 1.0
    issuer_node_hits: dict[str, dict[str, float]] = defaultdict(dict)
    for link in issuer_links:
        if link.status == "REJECTED":
            continue
        if not include_unverified and link.status != "ANALYST_VERIFIED":
            continue
        if link.vc_node_id not in node_max_att:
            continue
        contrib = node_max_att[link.vc_node_id] * max(0.0, min(1.0, link.revenue_share_est))
        prev = issuer_node_hits[link.issuer_id].get(link.vc_node_id, 0.0)
        issuer_node_hits[link.issuer_id][link.vc_node_id] = max(prev, contrib)

    results: list[IssuerShockExposure] = []
    for issuer_id, hits in issuer_node_hits.items():
        effective = min(1.0, round(sum(hits.values()), 6))
        aum = max(0.0, issuer_aum_usd.get(issuer_id, 0.0))
        all_paths: list[ShockPath] = []
        for nid in sorted(hits.keys()):
            all_paths.extend(node_paths[nid])
        # Keep top 5 strongest paths for explainability
        top_paths = tuple(sorted(all_paths, key=lambda p: p.attenuation, reverse=True)[:5])
        results.append(
            IssuerShockExposure(
                issuer_id=issuer_id,
                effective_exposure_factor=effective,
                risk_weighted_aum_usd=round(aum * effective, 2),
                contributing_paths=top_paths,
                matched_nodes=tuple(sorted(hits.keys())),
            )
        )

    results.sort(key=lambda r: (r.risk_weighted_aum_usd, r.effective_exposure_factor), reverse=True)
    return results
