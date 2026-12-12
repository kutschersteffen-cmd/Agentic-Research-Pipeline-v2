"""Thematic Universe Builder, Set Merge (Union/Intersection), and Financed Emissions Coverage.

Designed for large institutional universes (13,000+ issuers scale pattern via deterministic
indicator/threshold filters, saved thematic sets, and greedy financed-emissions coverage).
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from stewardos.core.auth import Principal
from stewardos.core.errors import NotFoundError
from stewardos.platform.db.models import (
    CompanyKPIObservation,
    Issuer,
    PortfolioHolding,
    ProxyMeeting,
    ProxyResolution,
    Security,
    ThematicUniverse,
)


def _issuer_metrics_snapshot(
    session: Session, portfolio_ids: list[str] | None = None
) -> tuple[list[dict], float, float]:
    """Compute per-issuer AUM, financed emissions (tCO2e), KPIs, and contentious proxy counts."""
    issuers = session.scalars(select(Issuer).order_by(Issuer.name)).all()

    hold_stmt = select(
        Security.issuer_id, PortfolioHolding.portfolio_id, PortfolioHolding.market_value_usd
    ).join(PortfolioHolding, PortfolioHolding.security_id == Security.id)
    if portfolio_ids:
        hold_stmt = hold_stmt.where(PortfolioHolding.portfolio_id.in_(portfolio_ids))

    aum_by_issuer: dict[str, float] = {}
    for iid, _pid, mv in session.execute(hold_stmt).all():
        aum_by_issuer[iid] = aum_by_issuer.get(iid, 0.0) + float(mv)

    kpi_rows = session.scalars(
        select(CompanyKPIObservation).order_by(CompanyKPIObservation.period_end)
    ).all()
    latest_kpis: dict[tuple[str, str], float] = {}
    for row in kpi_rows:
        latest_kpis[(row.issuer_id, row.kpi_code)] = row.value_numeric

    res_rows = session.execute(
        select(ProxyMeeting.issuer_id, ProxyResolution.id)
        .join(ProxyResolution, ProxyResolution.meeting_id == ProxyMeeting.id)
        .where(ProxyResolution.is_contentious.is_(True), ProxyMeeting.fiscal_year == 2026)
    ).all()
    contentious: dict[str, int] = {}
    for iid, _rid in res_rows:
        contentious[iid] = contentious.get(iid, 0) + 1

    rows: list[dict] = []
    total_aum = 0.0
    total_fe = 0.0
    for iss in issuers:
        aum = aum_by_issuer.get(iss.id, 0.0)
        if portfolio_ids and aum <= 0:
            continue
        waci = latest_kpis.get((iss.id, "carbon_intensity_tco2e_per_musd"), 50.0)
        tp = latest_kpis.get((iss.id, "transition_plan_score"), 50.0)
        # Scale financed emissions proportionally to selected portfolio AUM
        fe = round((aum / 1_000_000.0) * waci * 0.85, 1)
        total_aum += aum
        total_fe += fe
        rows.append(
            {
                "issuer_id": iss.id,
                "name": iss.name,
                "ticker": iss.ticker,
                "sector": iss.sector,
                "consolidated_aum_usd": round(aum, 2),
                "carbon_intensity": waci,
                "transition_plan_score": tp,
                "financed_emissions_tco2e": fe,
                "contentious_resolutions": contentious.get(iss.id, 0),
            }
        )
    return rows, round(total_aum, 2), round(total_fe, 1)


def evaluate_universe_rules(session: Session, rules: dict) -> dict:
    """Apply indicator/threshold rules + optional financed-emissions coverage target %."""
    portfolios = rules.get("portfolios") or None
    rows, total_aum, total_fe = _issuer_metrics_snapshot(session, portfolio_ids=portfolios)

    sector = rules.get("sector")
    min_aum_m = float(rules.get("min_aum_m", 0) or 0)
    min_waci = float(rules.get("min_carbon_intensity", 0) or 0)
    max_tp = float(rules.get("max_transition_score", 100) or 100)
    min_contentious = int(rules.get("min_contentious_resolutions", 0) or 0)
    target_fe_pct = rules.get("target_financed_emissions_pct")

    filtered = [
        r
        for r in rows
        if (not sector or r["sector"] == sector)
        and (r["consolidated_aum_usd"] / 1_000_000.0 >= min_aum_m)
        and (r["carbon_intensity"] >= min_waci)
        and (r["transition_plan_score"] <= max_tp)
        and (r["contentious_resolutions"] >= min_contentious)
    ]

    # Sort descending by financed emissions for emissions-coverage selection
    filtered.sort(key=lambda r: (r["financed_emissions_tco2e"], r["consolidated_aum_usd"]), reverse=True)

    if target_fe_pct is not None and float(target_fe_pct) > 0 and total_fe > 0:
        goal_fe = total_fe * (min(100.0, float(target_fe_pct)) / 100.0)
        selected: list[dict] = []
        cum_fe = 0.0
        for r in filtered:
            selected.append(r)
            cum_fe += r["financed_emissions_tco2e"]
            if cum_fe >= goal_fe:
                break
        filtered = selected

    sel_aum = round(sum(r["consolidated_aum_usd"] for r in filtered), 2)
    sel_fe = round(sum(r["financed_emissions_tco2e"] for r in filtered), 1)
    return {
        "rules": rules,
        "matched_count": len(filtered),
        "universe_total_count": len(rows),
        "selected_aum_usd": sel_aum,
        "portfolio_total_aum_usd": total_aum,
        "aum_coverage_pct": round((sel_aum / total_aum) * 100.0, 2) if total_aum > 0 else 0.0,
        "selected_financed_emissions_tco2e": sel_fe,
        "portfolio_total_financed_emissions_tco2e": total_fe,
        "financed_emissions_coverage_pct": round((sel_fe / total_fe) * 100.0, 2) if total_fe > 0 else 0.0,
        "issuers": filtered,
    }


def save_thematic_universe(
    session: Session, principal: Principal, name: str, description: str, rules: dict
) -> dict:
    evaluated = evaluate_universe_rules(session, rules)
    issuer_ids = [r["issuer_id"] for r in evaluated["issuers"]]

    existing = session.scalar(select(ThematicUniverse).where(ThematicUniverse.name == name.strip()))
    if existing is not None:
        existing.description = description.strip()
        existing.rules_json = rules
        existing.issuer_ids_json = issuer_ids
        uni = existing
    else:
        uni = ThematicUniverse(
            name=name.strip(),
            description=description.strip(),
            rules_json=rules,
            issuer_ids_json=issuer_ids,
            created_by=principal.actor_id,
        )
        session.add(uni)
    session.flush()
    return {
        "id": uni.id,
        "name": uni.name,
        "description": uni.description,
        "rules": uni.rules_json,
        "issuer_ids": uni.issuer_ids_json,
        "issuer_count": len(uni.issuer_ids_json),
        "created_by": uni.created_by,
        "evaluation": evaluated,
    }


def list_saved_universes(session: Session) -> list[dict]:
    universes = session.scalars(select(ThematicUniverse).order_by(ThematicUniverse.created_at.desc())).all()
    return [
        {
            "id": u.id,
            "name": u.name,
            "description": u.description,
            "rules": u.rules_json,
            "issuer_ids": u.issuer_ids_json,
            "issuer_count": len(u.issuer_ids_json),
            "created_by": u.created_by,
        }
        for u in universes
    ]


def merge_saved_universes(
    session: Session,
    universe_ids: list[str],
    mode: str = "UNION",
    portfolios: list[str] | None = None,
) -> dict:
    """Merge multiple saved Thematic Universes (UNION or INTERSECTION) with aggregate exposures."""
    if not universe_ids:
        return {
            "mode": mode,
            "universe_names": [],
            "merged_count": 0,
            "selected_aum_usd": 0.0,
            "aum_coverage_pct": 0.0,
            "selected_financed_emissions_tco2e": 0.0,
            "financed_emissions_coverage_pct": 0.0,
            "issuers": [],
        }

    unis = session.scalars(
        select(ThematicUniverse).where(ThematicUniverse.id.in_(universe_ids))
    ).all()
    if not unis:
        raise NotFoundError("None of the requested thematic universe IDs exist.")

    id_sets = [set(u.issuer_ids_json) for u in unis]
    merged_ids = set.union(*id_sets) if mode.upper() == "UNION" else set.intersection(*id_sets)

    rows, total_aum, total_fe = _issuer_metrics_snapshot(session, portfolio_ids=portfolios)
    membership_by_issuer: dict[str, list[str]] = {}
    for u in unis:
        for iid in u.issuer_ids_json:
            membership_by_issuer.setdefault(iid, []).append(u.name)

    merged_rows = [
        {**r, "member_of_universes": membership_by_issuer.get(r["issuer_id"], [])}
        for r in rows
        if r["issuer_id"] in merged_ids
    ]
    merged_rows.sort(key=lambda r: (r["financed_emissions_tco2e"], r["consolidated_aum_usd"]), reverse=True)

    sel_aum = round(sum(r["consolidated_aum_usd"] for r in merged_rows), 2)
    sel_fe = round(sum(r["financed_emissions_tco2e"] for r in merged_rows), 1)
    return {
        "mode": mode.upper(),
        "universe_names": [u.name for u in unis],
        "merged_count": len(merged_rows),
        "selected_aum_usd": sel_aum,
        "portfolio_total_aum_usd": total_aum,
        "aum_coverage_pct": round((sel_aum / total_aum) * 100.0, 2) if total_aum > 0 else 0.0,
        "selected_financed_emissions_tco2e": sel_fe,
        "portfolio_total_financed_emissions_tco2e": total_fe,
        "financed_emissions_coverage_pct": round((sel_fe / total_fe) * 100.0, 2) if total_fe > 0 else 0.0,
        "issuers": merged_rows,
    }
