"""Deterministic sector peer-group benchmarking for ProxyBeacon governance & climate metrics."""

from __future__ import annotations

from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from stewardos.core.errors import NotFoundError
from stewardos.platform.db.models import CompanyKPIObservation, Issuer

BENCHMARK_KPIS: list[tuple[str, str, str, bool]] = [
    # (kpi_code, label, unit, higher_is_better)
    ("board_independence_pct", "Board Independence", "%", True),
    ("ceo_pay_vs_peer_ratio", "CEO Pay vs Peer Median", "x", False),
    ("carbon_intensity_tco2e_per_musd", "Scope 1+2 Carbon Intensity", "tCO2e/$M", False),
    ("transition_plan_score", "Transition Plan Score", "0-100", True),
]


def compute_peer_benchmark(session: Session, issuer_id: str) -> dict:
    """Compare an issuer against its GICS sector peers (falling back to full universe if < 2 peers)."""
    target = session.get(Issuer, issuer_id)
    if target is None:
        raise NotFoundError(f"Issuer '{issuer_id}' not found.")

    all_issuers = session.scalars(select(Issuer)).all()
    sector_peers = [i for i in all_issuers if i.sector == target.sector]
    peer_group_label = f"{target.sector} Sector Peers"
    if len(sector_peers) < 2:
        sector_peers = all_issuers
        peer_group_label = "Full Coverage Universe"
    peer_ids = {i.id for i in sector_peers}

    # Latest observation per (issuer_id, kpi_code)
    obs = session.scalars(
        select(CompanyKPIObservation)
        .where(CompanyKPIObservation.issuer_id.in_(peer_ids))
        .order_by(CompanyKPIObservation.period_end)
    ).all()
    latest: dict[tuple[str, str], float] = {}
    for row in obs:
        latest[(row.issuer_id, row.kpi_code)] = row.value_numeric

    metrics_out: list[dict] = []
    for code, label, unit, higher_is_better in BENCHMARK_KPIS:
        peer_vals = [latest[(pid, code)] for pid in peer_ids if (pid, code) in latest]
        target_val = latest.get((target.id, code))
        if not peer_vals or target_val is None:
            continue
        med = round(float(median(peer_vals)), 2)
        delta = round(target_val - med, 2)
        if higher_is_better:
            rank_better = sum(1 for v in peer_vals if v <= target_val)
            status = "LEADING" if target_val >= med else "LAGGING"
        else:
            rank_better = sum(1 for v in peer_vals if v >= target_val)
            status = "LEADING" if target_val <= med else "LAGGING"
        pct_rank = round((rank_better / len(peer_vals)) * 100.0, 1)

        metrics_out.append(
            {
                "kpi_code": code,
                "label": label,
                "unit": unit,
                "issuer_value": round(target_val, 2),
                "peer_median": med,
                "delta_vs_median": delta,
                "percentile_rank": pct_rank,
                "status": status,
                "peer_count": len(peer_vals),
            }
        )

    return {
        "issuer_id": target.id,
        "issuer_name": target.name,
        "ticker": target.ticker,
        "peer_group": peer_group_label,
        "peer_tickers": sorted(i.ticker for i in sector_peers if i.id != target.id),
        "metrics": metrics_out,
    }
