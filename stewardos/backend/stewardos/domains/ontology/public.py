"""Ontology domain public facade (only cross-domain entry point)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from stewardos.core.errors import NotFoundError
from stewardos.domains.ontology.shock_engine import (
    EdgeRecord,
    IssuerLinkRecord,
    IssuerShockExposure,
    propagate_shock,
)
from stewardos.platform.db.models import (
    CorporateGroup,
    Engagement,
    Issuer,
    IssuerValueChainLink,
    PortfolioHolding,
    ProxyMeeting,
    Security,
    ValueChainEdge,
    ValueChainNode,
)


def list_issuers(
    session: Session,
    scope: str = "all",
    portfolio_id: str | None = None,
) -> list[dict]:
    issuers = session.scalars(select(Issuer).order_by(Issuer.name)).all()
    groups = {g.id: g for g in session.scalars(select(CorporateGroup)).all()}
    aum_map = get_issuer_aum_map(session)

    # Portfolios per issuer
    port_rows = session.execute(
        select(Security.issuer_id, PortfolioHolding.portfolio_id).join(
            PortfolioHolding, PortfolioHolding.security_id == Security.id
        )
    ).all()
    ports_by_issuer: dict[str, set[str]] = {}
    for iid, pid in port_rows:
        ports_by_issuer.setdefault(iid, set()).add(pid)

    engaged_ids = set(
        session.scalars(select(Engagement.issuer_id).where(Engagement.stage != "CLOSED")).all()
    )
    voting_ids = set(
        session.scalars(select(ProxyMeeting.issuer_id).where(ProxyMeeting.status == "UPCOMING")).all()
    )

    out: list[dict] = []
    for i in issuers:
        i_ports = sorted(ports_by_issuer.get(i.id, set()))
        if portfolio_id and portfolio_id not in i_ports:
            continue
        if scope == "engagement" and i.id not in engaged_ids:
            continue
        if scope == "voting" and i.id not in voting_ids:
            continue
        out.append(
            {
                "id": i.id,
                "name": i.name,
                "ticker": i.ticker,
                "cik": i.cik,
                "lei": i.lei,
                "country": i.country,
                "sector": i.sector,
                "industry": i.industry,
                "market_cap_usd_m": i.market_cap_usd_m,
                "corporate_group": groups[i.corporate_group_id].name
                if i.corporate_group_id in groups
                else i.name,
                "portfolio_ids": i_ports,
                "has_active_engagement": i.id in engaged_ids,
                "has_upcoming_agm": i.id in voting_ids,
                "consolidated_aum_usd": round(aum_map.get(i.id, 0.0), 2),
            }
        )
    return out


def get_issuer_or_raise(session: Session, issuer_id: str) -> Issuer:
    issuer = session.get(Issuer, issuer_id)
    if issuer is None:
        raise NotFoundError(f"Issuer '{issuer_id}' not found.")
    return issuer


def get_issuer_aum_map(session: Session) -> dict[str, float]:
    """Consolidated equity + credit AUM per issuer."""
    rows = session.execute(
        select(Security.issuer_id, PortfolioHolding.market_value_usd).join(
            PortfolioHolding, PortfolioHolding.security_id == Security.id
        )
    ).all()
    totals: dict[str, float] = {}
    for issuer_id, mv in rows:
        totals[issuer_id] = totals.get(issuer_id, 0.0) + float(mv)
    return totals


def get_issuer_holdings_breakdown(session: Session, issuer_id: str) -> list[dict]:
    rows = session.execute(
        select(Security, PortfolioHolding)
        .join(PortfolioHolding, PortfolioHolding.security_id == Security.id)
        .where(Security.issuer_id == issuer_id)
    ).all()
    return [
        {
            "portfolio_id": h.portfolio_id,
            "portfolio_name": h.portfolio_name,
            "isin": s.isin,
            "asset_class": s.asset_class,
            "description": s.description,
            "market_value_usd": h.market_value_usd,
            "weight_pct": h.weight_pct,
            "as_of_date": h.as_of_date.isoformat(),
        }
        for s, h in rows
    ]


def get_issuer_value_chain_links(session: Session, issuer_id: str) -> list[dict]:
    rows = session.execute(
        select(IssuerValueChainLink, ValueChainNode)
        .join(ValueChainNode, ValueChainNode.id == IssuerValueChainLink.vc_node_id)
        .where(
            IssuerValueChainLink.issuer_id == issuer_id,
            IssuerValueChainLink.valid_to.is_(None),
        )
    ).all()
    return [
        {
            "link_id": link.id,
            "vc_node_id": node.id,
            "node_code": node.node_code,
            "node_name": node.name,
            "stage": node.stage,
            "role": link.role,
            "revenue_share_est": link.revenue_share_est,
            "confidence_score": link.confidence_score,
            "status": link.status,
            "quote_evidence": link.quote_evidence,
        }
        for link, node in rows
    ]


def list_value_chain_nodes(session: Session) -> list[dict]:
    nodes = session.scalars(select(ValueChainNode).order_by(ValueChainNode.stage, ValueChainNode.name)).all()
    return [
        {
            "id": n.id,
            "node_code": n.node_code,
            "name": n.name,
            "stage": n.stage,
            "description": n.description,
        }
        for n in nodes
    ]


def run_shock_analysis(
    session: Session,
    origin_node_code: str,
    max_hops: int = 3,
    include_unverified: bool = True,
) -> dict:
    origin = session.scalar(select(ValueChainNode).where(ValueChainNode.node_code == origin_node_code))
    if origin is None:
        raise NotFoundError(f"ValueChainNode '{origin_node_code}' not found.")

    edges = [
        EdgeRecord(e.source_node_id, e.target_node_id, e.edge_type, e.criticality_score)
        for e in session.scalars(select(ValueChainEdge)).all()
    ]
    links = [
        IssuerLinkRecord(
            lnk.issuer_id, lnk.vc_node_id, lnk.role, lnk.revenue_share_est, lnk.status
        )
        for lnk in session.scalars(
            select(IssuerValueChainLink).where(IssuerValueChainLink.valid_to.is_(None))
        ).all()
    ]
    aum_map = get_issuer_aum_map(session)
    node_code_by_id = {
        n.id: n.node_code for n in session.scalars(select(ValueChainNode)).all()
    }
    issuer_by_id = {i.id: i for i in session.scalars(select(Issuer)).all()}

    exposures: list[IssuerShockExposure] = propagate_shock(
        origin_node_id=origin.id,
        edges=edges,
        issuer_links=links,
        issuer_aum_usd=aum_map,
        max_hops=max_hops,
        include_unverified=include_unverified,
    )

    return {
        "origin_node_code": origin.node_code,
        "origin_node_name": origin.name,
        "max_hops": max_hops,
        "exposed_issuers": [
            {
                "issuer_id": exp.issuer_id,
                "issuer_name": issuer_by_id[exp.issuer_id].name,
                "ticker": issuer_by_id[exp.issuer_id].ticker,
                "sector": issuer_by_id[exp.issuer_id].sector,
                "consolidated_aum_usd": round(aum_map.get(exp.issuer_id, 0.0), 2),
                "effective_exposure_factor": exp.effective_exposure_factor,
                "risk_weighted_aum_usd": exp.risk_weighted_aum_usd,
                "matched_node_codes": [node_code_by_id[nid] for nid in exp.matched_nodes],
                "paths": [
                    {
                        "nodes": [node_code_by_id[nid] for nid in p.node_ids],
                        "attenuation": p.attenuation,
                    }
                    for p in exp.contributing_paths
                ],
            }
            for exp in exposures
            if exp.issuer_id in issuer_by_id
        ],
    }
