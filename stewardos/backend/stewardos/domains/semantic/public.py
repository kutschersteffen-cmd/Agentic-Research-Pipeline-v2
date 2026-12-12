"""Semantic Layer public facade: governed KPIs, time-series, and peer benchmarks."""

from __future__ import annotations

from hashlib import sha256

from sqlalchemy import select
from sqlalchemy.orm import Session

from stewardos.platform.db.models import (
    CompanyKPIObservation,
    Engagement,
    Issuer,
    PortfolioHolding,
    Security,
)


def _query_id(prefix: str, key: str) -> str:
    return f"{prefix}_{sha256(key.encode()).hexdigest()[:12]}"


def get_issuer_kpis(session: Session, issuer_id: str) -> dict:
    """Return latest KPI snapshot + full historical time-series with a verifiable query_id."""
    obs = session.scalars(
        select(CompanyKPIObservation)
        .where(CompanyKPIObservation.issuer_id == issuer_id)
        .order_by(CompanyKPIObservation.kpi_code, CompanyKPIObservation.period_end)
    ).all()

    series: dict[str, list[dict]] = {}
    latest: dict[str, dict] = {}
    for row in obs:
        entry = {
            "kpi_code": row.kpi_code,
            "kpi_label": row.kpi_label,
            "unit": row.unit,
            "value": row.value_numeric,
            "peer_median": row.peer_median,
            "period_end": row.period_end.isoformat(),
            "source_filing_ref": row.source_filing_ref,
        }
        series.setdefault(row.kpi_code, []).append(entry)
        latest[row.kpi_code] = entry

    return {
        "query_id": _query_id("sem_kpi", f"{issuer_id}:{len(obs)}"),
        "issuer_id": issuer_id,
        "latest": latest,
        "series": series,
    }


def get_portfolio_stewardship_summary(session: Session) -> dict:
    """Firm-wide governed KPIs: Total AUM, % AUM Engaged, Equity vs Credit split, WACI."""
    rows = session.execute(
        select(Security.issuer_id, Security.asset_class, PortfolioHolding.market_value_usd).join(
            PortfolioHolding, PortfolioHolding.security_id == Security.id
        )
    ).all()

    total_aum = 0.0
    equity_aum = 0.0
    credit_aum = 0.0
    aum_by_issuer: dict[str, float] = {}
    for issuer_id, asset_class, mv in rows:
        mv_f = float(mv)
        total_aum += mv_f
        aum_by_issuer[issuer_id] = aum_by_issuer.get(issuer_id, 0.0) + mv_f
        if asset_class == "EQUITY":
            equity_aum += mv_f
        else:
            credit_aum += mv_f

    active_eng_issuers = set(
        session.scalars(
            select(Engagement.issuer_id).where(Engagement.stage != "CLOSED")
        ).all()
    )
    engaged_aum = sum(aum for iid, aum in aum_by_issuer.items() if iid in active_eng_issuers)
    pct_aum_engaged = round((engaged_aum / total_aum * 100.0), 2) if total_aum > 0 else 0.0

    # Portfolio WACI (weighted average carbon intensity, tCO2e/$M rev)
    waci_obs = session.scalars(
        select(CompanyKPIObservation)
        .where(CompanyKPIObservation.kpi_code == "carbon_intensity_tco2e_per_musd")
        .order_by(CompanyKPIObservation.period_end)
    ).all()
    latest_waci_by_issuer: dict[str, float] = {}
    for o in waci_obs:
        latest_waci_by_issuer[o.issuer_id] = o.value_numeric

    waci = 0.0
    waci_covered_aum = 0.0
    for iid, aum in aum_by_issuer.items():
        if iid in latest_waci_by_issuer and total_aum > 0:
            waci += (aum / total_aum) * latest_waci_by_issuer[iid]
            waci_covered_aum += aum

    issuer_count = len(session.scalars(select(Issuer.id)).all())
    return {
        "query_id": _query_id("sem_port", f"{issuer_count}:{round(total_aum)}"),
        "issuer_count": issuer_count,
        "total_aum_usd": round(total_aum, 2),
        "equity_aum_usd": round(equity_aum, 2),
        "credit_aum_usd": round(credit_aum, 2),
        "engaged_aum_usd": round(engaged_aum, 2),
        "pct_aum_engaged": pct_aum_engaged,
        "portfolio_waci_tco2e_per_musd": round(waci, 2),
        "waci_coverage_pct": round((waci_covered_aum / total_aum * 100.0), 2)
        if total_aum > 0
        else 0.0,
    }
