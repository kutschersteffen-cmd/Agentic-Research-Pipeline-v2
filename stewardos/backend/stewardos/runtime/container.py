"""Composition root (mirrors ARPv2 runtime/container.py::wire())."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from stewardos.core.auth import Principal
from stewardos.domains.engagement.public import list_engagements
from stewardos.domains.governance.public import search_context_chunks
from stewardos.domains.ontology.public import (
    get_issuer_holdings_breakdown,
    get_issuer_or_raise,
    get_issuer_value_chain_links,
)
from stewardos.domains.proxy_beacon.public import list_proxy_meetings
from stewardos.domains.semantic.public import get_issuer_kpis
from stewardos.platform.config import settings
from stewardos.platform.db import models as _models  # noqa: F401
from stewardos.platform.db.models import CompanyNewsEvent, CompanySegment
from stewardos.platform.db.session import Base, make_session_factory
from stewardos.runtime.seed_sec_data import seed_database


@dataclass
class Container:
    database_url: str
    session_factory: sessionmaker[Session]


def wire(database_url: str | None = None, auto_create_and_seed: bool = True) -> Container:
    url = database_url or settings.database_url
    factory = make_session_factory(url)
    if auto_create_and_seed:
        Base.metadata.create_all(bind=factory.kw["bind"], checkfirst=True)
        with factory() as session:
            seed_database(session)
            session.commit()
    return Container(database_url=url, session_factory=factory)


def build_company_360_dossier(
    session: Session, principal: Principal, issuer_id: str
) -> dict:
    """Unified Company 360 view combining all 5 bounded domains."""
    issuer = get_issuer_or_raise(session, issuer_id)
    holdings = get_issuer_holdings_breakdown(session, issuer_id)
    vc_links = get_issuer_value_chain_links(session, issuer_id)
    kpis = get_issuer_kpis(session, issuer_id)
    meetings = list_proxy_meetings(session, issuer_id=issuer_id)
    engagements = list_engagements(session, issuer_id=issuer_id)
    context_chunks = search_context_chunks(
        session, principal=principal, query="", issuer_id=issuer_id, limit=10
    )
    segments = session.scalars(
        select(CompanySegment).where(CompanySegment.issuer_id == issuer_id)
    ).all()
    news_events = session.scalars(
        select(CompanyNewsEvent)
        .where(CompanyNewsEvent.issuer_id == issuer_id)
        .order_by(CompanyNewsEvent.event_date.desc())
    ).all()

    # Compute YoY / multi-year ESG & sustainability performance changes
    esg_changes: list[dict] = []
    for code, pts in kpis["series"].items():
        if len(pts) >= 2:
            first, last = pts[0], pts[-1]
            delta = round(last["value"] - first["value"], 2)
            pct = round((delta / first["value"]) * 100.0, 1) if first["value"] else 0.0
            esg_changes.append(
                {
                    "kpi_code": code,
                    "label": last["kpi_label"],
                    "unit": last["unit"],
                    "from_period": first["period_end"][:4],
                    "to_period": last["period_end"][:4],
                    "from_value": first["value"],
                    "to_value": last["value"],
                    "delta": delta,
                    "pct_change": pct,
                }
            )

    upcoming_engagements = [
        {
            "engagement_id": e["engagement_id"],
            "date": e["next_scheduled_date"],
            "theme": e["theme"],
            "thematic_program": e["thematic_program"],
            "agenda": e["next_scheduled_agenda"],
        }
        for e in engagements
        if e.get("next_scheduled_date")
    ]
    upcoming_meetings = [m for m in meetings if m["status"] == "UPCOMING"]

    return {
        "issuer": {
            "id": issuer.id,
            "name": issuer.name,
            "ticker": issuer.ticker,
            "cik": issuer.cik,
            "lei": issuer.lei,
            "country": issuer.country,
            "sector": issuer.sector,
            "industry": issuer.industry,
            "market_cap_usd_m": issuer.market_cap_usd_m,
            "arp_company_id": issuer.arp_company_id,
            "consolidated_aum_usd": round(sum(h["market_value_usd"] for h in holdings), 2),
        },
        "holdings": holdings,
        "segments": [
            {
                "segment_name": s.segment_name,
                "revenue_usd_m": s.revenue_usd_m,
                "revenue_share_pct": s.revenue_share_pct,
                "operating_margin_pct": s.operating_margin_pct,
                "fiscal_year": s.fiscal_year,
            }
            for s in segments
        ],
        "news_events": [
            {
                "id": n.id,
                "event_date": n.event_date.isoformat(),
                "category": n.category,
                "sentiment": n.sentiment,
                "headline": n.headline,
                "source": n.source,
            }
            for n in news_events
        ],
        "esg_performance_changes": esg_changes,
        "upcoming_calendar": {
            "engagements": upcoming_engagements,
            "shareholder_meetings": upcoming_meetings,
        },
        "value_chain_links": vc_links,
        "kpis": kpis,
        "proxy_meetings": meetings,
        "engagements": engagements,
        "research_context": context_chunks,
    }
