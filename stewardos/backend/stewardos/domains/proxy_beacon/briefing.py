"""Cited AGM Research Pack builder (ProxyBeacon-class, recommendation-only)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from stewardos.core.errors import NotFoundError
from stewardos.domains.ontology.public import get_issuer_aum_map, get_issuer_value_chain_links
from stewardos.domains.proxy_beacon.peer_benchmark import compute_peer_benchmark
from stewardos.platform.db.models import (
    CompanyFiling,
    Engagement,
    GovernanceFact,
    Issuer,
    ProxyMeeting,
    ProxyResolution,
    VoteRecommendation,
)


def build_agm_research_pack(session: Session, meeting_id: str) -> tuple[dict, list[str]]:
    """Compile a complete, source-traceable ProxyBeacon AGM Research Pack.

    Returns (pack_payload, unique_cited_chunk_ids).
    """
    meeting = session.get(ProxyMeeting, meeting_id)
    if meeting is None:
        raise NotFoundError(f"ProxyMeeting '{meeting_id}' not found.")

    issuer = session.get(Issuer, meeting.issuer_id)
    if issuer is None:
        raise NotFoundError(f"Issuer '{meeting.issuer_id}' not found.")

    aum_map = get_issuer_aum_map(session)
    vc_links = get_issuer_value_chain_links(session, issuer.id)
    peer_bench = compute_peer_benchmark(session, issuer.id)
    filing = session.get(CompanyFiling, meeting.filing_id) if meeting.filing_id else None

    resolutions = session.scalars(
        select(ProxyResolution)
        .where(ProxyResolution.meeting_id == meeting.id)
        .order_by(ProxyResolution.ballot_number)
    ).all()
    facts = session.scalars(
        select(GovernanceFact).where(GovernanceFact.meeting_id == meeting.id)
    ).all()
    recs_by_res = {
        r.resolution_id: r
        for r in session.scalars(
            select(VoteRecommendation).where(
                VoteRecommendation.resolution_id.in_([x.id for x in resolutions])
            )
        ).all()
    } if resolutions else {}

    engagements = session.scalars(
        select(Engagement).where(Engagement.issuer_id == issuer.id)
    ).all()

    cited_chunks: list[str] = []
    resolution_cards: list[dict] = []
    conflicts_count = 0

    for res in resolutions:
        rec = recs_by_res.get(res.id)
        res_facts = [f for f in facts if f.resolution_id in (res.id, None)]
        for f in res_facts:
            if f.source_chunk_id:
                cited_chunks.append(f.source_chunk_id)
        if rec:
            cited_chunks.extend(rec.cited_chunk_ids_json)

        house_dir = rec.final_direction if rec else "UNSET"
        conflicts_with_mgmt = house_dir != res.management_rec
        if conflicts_with_mgmt:
            conflicts_count += 1

        resolution_cards.append(
            {
                "ballot_number": res.ballot_number,
                "resolution_id": res.id,
                "title": res.title,
                "category": res.category,
                "proponent": res.proponent,
                "management_rec": res.management_rec,
                "house_policy_rec": house_dir,
                "conflicts_with_management": conflicts_with_mgmt,
                "recommendation_status": rec.status if rec else "PENDING",
                "triggered_rule_ids": rec.triggered_rule_ids_json if rec else [],
                "rationale": rec.rationale if rec else "",
                "escalated_from_engagement_id": res.escalated_from_engagement_id,
                "supporting_facts": [
                    {
                        "fact_code": f.fact_code,
                        "fact_label": f.fact_label,
                        "value": (
                            f.value_numeric
                            if f.value_numeric is not None
                            else (f.value_bool if f.value_bool is not None else f.value_text)
                        ),
                        "source_chunk_id": f.source_chunk_id,
                        "verbatim_quote": f.verbatim_quote,
                    }
                    for f in res_facts
                ],
            }
        )

    unique_chunks = list(dict.fromkeys(cited_chunks))
    pack = {
        "execution_mode": "RECOMMENDATION_ONLY",
        "meeting": {
            "meeting_id": meeting.id,
            "meeting_type": meeting.meeting_type,
            "meeting_date": meeting.meeting_date.isoformat(),
            "vote_deadline": meeting.vote_deadline.isoformat(),
            "fiscal_year": meeting.fiscal_year,
            "source_filing": (
                {
                    "form_type": filing.form_type,
                    "accession_number": filing.accession_number,
                    "filing_date": filing.filing_date.isoformat(),
                    "source_url": filing.source_url,
                }
                if filing
                else None
            ),
        },
        "issuer": {
            "issuer_id": issuer.id,
            "name": issuer.name,
            "ticker": issuer.ticker,
            "cik": issuer.cik,
            "sector": issuer.sector,
            "consolidated_aum_usd": round(aum_map.get(issuer.id, 0.0), 2),
            "value_chain_nodes": [vc["node_code"] for vc in vc_links],
        },
        "summary": {
            "total_resolutions": len(resolution_cards),
            "management_conflicts": conflicts_count,
            "active_engagements": [
                {
                    "engagement_id": e.id,
                    "theme": e.theme,
                    "stage": e.stage,
                    "escalation_triggered": e.escalation_triggered,
                }
                for e in engagements
            ],
        },
        "peer_benchmark": peer_bench,
        "resolutions": resolution_cards,
    }
    return pack, unique_chunks
