"""Deterministic EUR Cross-Portfolio Risk Monitor & Chart Query Engine (M2 Features F18, F20; Rules R2, R5, R8)."""

from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import text

from arp.db.session import transaction
from arp.schemas.chart_spec import VALID_CHART_TYPES, ChartSpec

SUPPORTED_CHART_METRICS: tuple[str, ...] = (
    "exposure_eur",
    "financed_emissions",
    "waci",
    "norm_severity",
    "gap_climate",
    "gap_nature",
    "gap_governance",
    "gap_ai",
    "gap_supply_chain",
)

_METRIC_ALIASES: dict[str, str] = {
    "climate_gap": "gap_climate",
    "nature_gap": "gap_nature",
    "governance_gap": "gap_governance",
    "ai_gap": "gap_ai",
    "supply_chain_gap": "gap_supply_chain",
    "norm_violations": "norm_severity",
    "gap_norm_violations": "norm_severity",
}

SUPPORTED_GROUP_BY: tuple[str, ...] = (
    "issuer",
    "company",
    "company_name",
    "issuer_name",
    "sector",
    "region",
    "country",
    "portfolio",
    "programme",
    "asset_class",
)

_METRIC_META: dict[str, tuple[str, str]] = {
    "exposure_eur": ("Portfolio Exposure (EUR)", "EUR"),
    "financed_emissions": ("Financed Emissions (ktCO2e)", "ktCO2e"),
    "waci": ("WACI (tCO2e / EUR M)", "tCO2e/EUR M"),
    "gap_climate": ("Climate Transition Expectation Gap", "score"),
    "gap_nature": ("Nature & Biodiversity Expectation Gap", "score"),
    "gap_governance": ("Corporate Governance Expectation Gap", "score"),
    "gap_ai": ("AI & Digital Ethics Expectation Gap", "score"),
    "gap_supply_chain": ("Supply Chain Human Rights Gap", "score"),
    "norm_severity": ("Norm Violation Severity", "score"),
}

_STATUS_GAP_SCORE: dict[str, float] = {
    "Broken": 95.0,
    "Gap": 75.0,
    "Partial": 40.0,
    "Met": 5.0,
    "No Data": 50.0,
}

_SAFE_FILTER_KEYS: frozenset[str] = frozenset(
    {
        "sector",
        "region",
        "country",
        "portfolio_id",
        "portfolio",
        "asset_class",
        "tier",
        "coverage_tier",
        "hotspots_only",
        "risk",
        "composite_risk",
        "composite_risk_score",
        "exposure_eur",
        "waci",
        "walk_talk_gap",
        "financed_emissions",
    }
)
_NUMERIC_FILTER_KEYS: frozenset[str] = frozenset(
    {"risk", "composite_risk", "composite_risk_score", "exposure_eur", "waci", "walk_talk_gap", "financed_emissions"}
)
_SQLI_RE = re.compile(r"(;|--|\bDROP\b|\bDELETE\b|\bUNION\b|\bSELECT\b|\bINSERT\b|\bUPDATE\b|['\"\\])", re.IGNORECASE)
_FILTER_EXPR_RE = re.compile(r"^([a-zA-Z_][a-zA-Z0-9_]*)\s*(>=|<=|>|<|=)\s*(.+)$")

_PROGRAMME_IDS: tuple[str, ...] = ("climate", "nature", "governance", "ai", "supply_chain", "norm_violations")


def _to_float(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    if isinstance(value, Decimal):
        return float(value)
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _to_iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (datetime, date)):
        return value.isoformat()[:10]
    return str(value)[:10]


def parse_safe_filters(filters: list[str] | None) -> dict[str, str]:
    """Parse safe ``key=value`` or numeric ``key>=value`` filter expressions while rejecting SQL-injection payloads."""
    parsed: dict[str, str] = {}
    for raw in filters or []:
        item = raw.strip()
        if not item:
            continue
        if _SQLI_RE.search(item):
            raise ValueError(f"Unsafe filter expression rejected: {item!r}")
        m = _FILTER_EXPR_RE.match(item)
        if not m:
            raise ValueError(f"Filter must be in key=value or key>=value format: {item!r}")
        key = m.group(1).strip().lower()
        op = m.group(2)
        val = m.group(3).strip()
        if key not in _SAFE_FILTER_KEYS:
            raise ValueError(f"Unsupported filter key {key!r}. Allowed: {sorted(_SAFE_FILTER_KEYS)}")
        if not val or _SQLI_RE.search(val):
            raise ValueError(f"Unsafe or empty filter value for {key!r}")
        if op != "=":
            if key not in _NUMERIC_FILTER_KEYS:
                raise ValueError(f"Comparison operator {op!r} is only valid for numeric keys")
            try:
                float(val)
            except ValueError as exc:
                raise ValueError(f"Filter {key}{op}{val} requires a numeric value") from exc
            parsed[f"{key}:{op}"] = val
        else:
            parsed[key] = val
    return parsed


def _load_programme_gaps(session) -> dict[str, dict[str, float]]:
    """Aggregate latest programme expectation gap scores (0-100) per canonical company UUID."""
    sql = text(
        """
        WITH ranked AS (
            SELECT
                a.company_uuid::text AS company_id,
                e.programme_id,
                a.status,
                ROW_NUMBER() OVER (
                    PARTITION BY a.company_uuid, a.expectation_id
                    ORDER BY a.assessed_at DESC, a.assessment_id DESC
                ) AS rn
            FROM stw_programme_assessments a
            JOIN stw_programme_expectations e ON e.expectation_id = a.expectation_id
        )
        SELECT company_id, programme_id, status
        FROM ranked
        WHERE rn = 1
        """
    )
    buckets: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in session.execute(sql).fetchall():
        cid, prog, status = str(row[0]), str(row[1]), str(row[2])
        buckets[(cid, prog)].append(_STATUS_GAP_SCORE.get(status, 50.0))

    gaps: dict[str, dict[str, float]] = defaultdict(dict)
    for (cid, prog), scores in buckets.items():
        gaps[cid][prog] = round(sum(scores) / len(scores), 2)
    return gaps


def _load_region_barriers(session) -> list[dict[str, Any]]:
    """Read live Transition Intel barrier facts preserving Rule R8 polarity (H=High feasibility, L=Low feasibility)."""
    sql = text(
        """
        SELECT code, region, fact, value, unit, entered_at
        FROM barrier_facts
        ORDER BY code, region
        """
    )
    rows: list[dict[str, Any]] = []
    try:
        with session.begin_nested():
            raw = session.execute(sql).fetchall()
    except Exception:
        return []
    for code_val, region_val, fact_val, value_val, _unit, entered_at in raw:
        rating_code = str(value_val or "").strip().upper()
        if rating_code not in ("H", "M", "L"):
            rating_code = "M"
        polarity_label = {
            "H": "High feasibility (low structural barrier)",
            "M": "Moderate feasibility",
            "L": "Low feasibility (high structural barrier)",
        }[rating_code]
        parts = str(code_val or "").split(".")
        sector = parts[0] if parts else str(code_val or "General")
        category = parts[1] if len(parts) > 1 else str(fact_val or "Technology")
        rows.append(
            {
                "sector": sector,
                "jurisdiction": str(region_val or "EU"),
                "category": category,
                "rating": rating_code,
                "feasibility_label": polarity_label,
                "confidence": "High",
                "updated_at": _to_iso(entered_at),
            }
        )
    return rows


def _query_hotspot_rows(
    session,
    *,
    portfolio_id: str | None = None,
    asset_class: str | None = None,
    as_of: str | None = None,
) -> tuple[list[dict[str, Any]], str | None]:
    """Query issuer exposure & risk metrics using ``v_portfolio_issuer_risk_hotspots`` (or filtered holdings rollup)."""
    if not portfolio_id and not asset_class and not as_of:
        rows = session.execute(
            text("SELECT * FROM v_portfolio_issuer_risk_hotspots ORDER BY aggregated_eur DESC, issuer_name ASC")
        ).mappings().all()
        out = [dict(r) for r in rows]
        resolved_as_of = _to_iso(out[0].get("as_of")) if out else None
        return out, resolved_as_of

    # Parameterized filtered query preserving exact view semantics for single-fund / asset_class / as_of slicing
    params: dict[str, Any] = {}
    where_clauses = ["h.kind = 'portfolio'"]
    if portfolio_id:
        where_clauses.append("h.portfolio_id = :portfolio_id")
        params["portfolio_id"] = portfolio_id
    if asset_class:
        ac = asset_class.strip().lower()
        if ac == "fixed_income":
            where_clauses.append("lower(s.asset_class) IN ('corporate_bond', 'government_bond', 'fixed_income', 'fixed income', 'bond')")
        else:
            where_clauses.append("lower(s.asset_class) = :asset_class")
            params["asset_class"] = ac
    if as_of:
        where_clauses.append("h.as_of_date <= :as_of")
        params["as_of"] = as_of

    where_sql = " AND ".join(where_clauses)
    sql = text(
        f"""
        WITH latest_snap AS (
            SELECT h.portfolio_id, MAX(h.as_of_date) AS as_of_date
            FROM holdings h
            JOIN securities s ON s.security_id = h.security_id
            WHERE {where_sql}
            GROUP BY h.portfolio_id
        ),
        holding_rollup AS (
            SELECT
                COALESCE(h.company_id, s.company_uuid) AS company_id,
                MAX(h.as_of_date) AS as_of,
                SUM(COALESCE(h.market_value_eur, 0)) AS aggregated_eur,
                SUM(CASE WHEN lower(s.asset_class) = 'equity' THEN COALESCE(h.market_value_eur, 0) ELSE 0 END) AS equity_eur,
                SUM(CASE WHEN lower(s.asset_class) IN ('corporate_bond', 'government_bond', 'fixed_income', 'fixed income', 'bond')
                    THEN COALESCE(h.market_value_eur, 0) ELSE 0 END) AS fixed_income_eur,
                COUNT(DISTINCT h.portfolio_id)::int AS portfolios_holding,
                ARRAY_AGG(DISTINCT h.portfolio_id ORDER BY h.portfolio_id) AS portfolio_ids
            FROM holdings h
            JOIN latest_snap ls ON ls.portfolio_id = h.portfolio_id AND ls.as_of_date = h.as_of_date
            JOIN securities s ON s.security_id = h.security_id
            WHERE {where_sql} AND COALESCE(h.company_id, s.company_uuid) IS NOT NULL
            GROUP BY COALESCE(h.company_id, s.company_uuid)
        )
        SELECT
            hr.as_of,
            hr.company_id,
            co.name AS issuer_name,
            co.sector,
            co.country AS region,
            ROUND(COALESCE(hr.aggregated_eur, 0)::numeric, 2) AS aggregated_eur,
            ROUND(COALESCE(hr.equity_eur, 0)::numeric, 2) AS equity_eur,
            ROUND(COALESCE(hr.fixed_income_eur, 0)::numeric, 2) AS fixed_income_eur,
            hr.portfolios_holding,
            hr.portfolio_ids,
            v.waci_tco2e_per_eur_m,
            CASE
                WHEN COALESCE(v.aggregated_eur, 0) > 0 AND v.financed_emissions_ktco2e IS NOT NULL
                THEN ROUND((v.financed_emissions_ktco2e * (hr.aggregated_eur / v.aggregated_eur))::numeric, 2)
                ELSE 0
            END AS financed_emissions_ktco2e,
            COALESCE(v.walk_talk_gap, 0) AS walk_talk_gap,
            v.composite_risk_score,
            v.coverage_tier,
            v.current_escalation_step,
            (COALESCE(v.composite_risk_score, 0) >= 72 AND ROUND(COALESCE(hr.aggregated_eur, 0)::numeric, 2) >= 105000000)
                AS is_critical_hotspot
        FROM holding_rollup hr
        JOIN companies co ON co.id = hr.company_id
        LEFT JOIN v_portfolio_issuer_risk_hotspots v ON v.company_id = hr.company_id
        ORDER BY aggregated_eur DESC, co.name ASC
        """
    )
    rows = session.execute(sql, params).mappings().all()
    out = [dict(r) for r in rows]
    resolved_as_of = _to_iso(out[0].get("as_of")) if out else as_of
    return out, resolved_as_of


def _normalize_issuer_row(
    raw: dict[str, Any],
    prog_gaps: dict[str, float],
    *,
    single_fund: bool = False,
) -> dict[str, Any]:
    comp_score = _to_float(raw.get("composite_risk_score"), 0.0)
    walk_talk = max(0.0, _to_float(raw.get("walk_talk_gap"), 0.0))
    climate_gap = prog_gaps.get("climate", round(min(100.0, comp_score if comp_score > 0 else walk_talk), 2))
    nature_gap = prog_gaps.get("nature", 0.0)
    governance_gap = prog_gaps.get("governance", 0.0)
    ai_gap = prog_gaps.get("ai", 0.0)
    supply_chain_gap = prog_gaps.get("supply_chain", 0.0)
    norm_severity = prog_gaps.get("norm_violations", 0.0)

    agg_eur = round(_to_float(raw.get("aggregated_eur"), 0.0), 2)
    eq_eur = round(_to_float(raw.get("equity_eur"), 0.0), 2)
    fi_eur = round(_to_float(raw.get("fixed_income_eur"), 0.0), 2)
    eur_threshold = 28_000_000.0 if single_fund else 105_000_000.0
    is_hotspot = comp_score >= 72.0 and agg_eur >= eur_threshold

    return {
        "company_id": str(raw.get("company_id")),
        "issuer_name": str(raw.get("issuer_name") or "Unknown Issuer"),
        "lei": raw.get("lei"),
        "isin": raw.get("isin"),
        "sector": str(raw.get("sector") or "Unclassified"),
        "region": str(raw.get("region") or "Unclassified"),
        "as_of": _to_iso(raw.get("as_of")),
        "aggregated_eur": agg_eur,
        "equity_eur": eq_eur,
        "fixed_income_eur": fi_eur,
        "portfolios_holding": int(raw.get("portfolios_holding") or 0),
        "portfolio_ids": list(raw.get("portfolio_ids") or []),
        "waci_tco2e_per_eur_m": (
            round(_to_float(raw.get("waci_tco2e_per_eur_m")), 2)
            if raw.get("waci_tco2e_per_eur_m") is not None
            else None
        ),
        "financed_emissions_ktco2e": round(_to_float(raw.get("financed_emissions_ktco2e"), 0.0), 2),
        "walk_talk_gap": round(walk_talk, 2),
        "composite_risk_score": round(comp_score, 2) if raw.get("composite_risk_score") is not None else None,
        "coverage_tier": raw.get("coverage_tier"),
        "current_escalation_step": raw.get("current_escalation_step"),
        "is_critical_hotspot": is_hotspot,
        "climate_gap": climate_gap,
        "nature_gap": nature_gap,
        "governance_gap": governance_gap,
        "ai_gap": ai_gap,
        "supply_chain_gap": supply_chain_gap,
        "norm_severity": norm_severity,
        "programme_gaps": {
            "climate": climate_gap,
            "nature": nature_gap,
            "governance": governance_gap,
            "ai": ai_gap,
            "supply_chain": supply_chain_gap,
            "norm_violations": norm_severity,
        },
    }


def _aggregate_breakdown(issuers: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    totals: dict[str, dict[str, float | int]] = {}
    grand_eur = sum(i["aggregated_eur"] for i in issuers)
    grand_em = sum(i["financed_emissions_ktco2e"] for i in issuers)
    for row in issuers:
        label = str(row.get(key) or "Unclassified")
        bucket = totals.setdefault(label, {"aggregated_eur": 0.0, "financed_emissions_ktco2e": 0.0, "issuer_count": 0})
        bucket["aggregated_eur"] = float(bucket["aggregated_eur"]) + row["aggregated_eur"]
        bucket["financed_emissions_ktco2e"] = float(bucket["financed_emissions_ktco2e"]) + row["financed_emissions_ktco2e"]
        bucket["issuer_count"] = int(bucket["issuer_count"]) + 1
    ordered = sorted(totals.items(), key=lambda kv: float(kv[1]["aggregated_eur"]), reverse=True)
    return [
        {
            "label": label,
            "aggregated_eur": round(float(b["aggregated_eur"]), 2),
            "weight_pct": round((float(b["aggregated_eur"]) / grand_eur) * 100.0, 2) if grand_eur > 0 else 0.0,
            "financed_emissions_ktco2e": round(float(b["financed_emissions_ktco2e"]), 2),
            "emissions_share_pct": (
                round((float(b["financed_emissions_ktco2e"]) / grand_em) * 100.0, 2) if grand_em > 0 else 0.0
            ),
            "issuer_count": int(b["issuer_count"]),
        }
        for label, b in ordered
    ]


def _build_programme_radar(issuers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    metric_key_map = {
        "climate": "climate_gap",
        "nature": "nature_gap",
        "governance": "governance_gap",
        "ai": "ai_gap",
        "supply_chain": "supply_chain_gap",
        "norm_violations": "norm_severity",
    }
    for pid in _PROGRAMME_IDS:
        mkey = metric_key_map[pid]
        scored = [i for i in issuers if float(i.get(mkey) or 0.0) > 0]
        avg_gap = round(sum(float(i[mkey]) for i in scored) / len(scored), 2) if scored else 0.0
        top_issuers = sorted(issuers, key=lambda i: float(i.get(mkey) or 0.0), reverse=True)[:5]
        out.append(
            {
                "programme_id": pid,
                "avg_gap_score": avg_gap,
                "flagged_issuers": sum(1 for i in issuers if float(i.get(mkey) or 0.0) >= 60.0),
                "top_issuers": [
                    {
                        "company_id": i["company_id"],
                        "issuer_name": i["issuer_name"],
                        "score": float(i.get(mkey) or 0.0),
                        "aggregated_eur": i["aggregated_eur"],
                    }
                    for i in top_issuers
                ],
            }
        )
    return out


def _build_monitor_heatmaps(
    issuers: list[dict[str, Any]],
    region_barriers: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build all 4 canonical Portfolio Monitor heatmap modes (preserving R8 barrier polarity)."""
    # 1. issuerPortfolio
    portfolios = sorted({pid for i in issuers for pid in (i.get("portfolio_ids") or [])})
    issuer_portfolio_cells = [
        {"row": i["issuer_name"], "col": pid, "value": i["aggregated_eur"], "currency": "EUR"}
        for i in issuers
        for pid in (i.get("portfolio_ids") or [])
    ]

    # 2. portfolioRisk
    portfolio_risk_cells = []
    for pid in portfolios:
        members = [i for i in issuers if pid in (i.get("portfolio_ids") or [])]
        if not members:
            continue
        avg_comp = round(sum(float(m.get("composite_risk_score") or 0.0) for m in members) / len(members), 2)
        avg_gap = round(sum(float(m.get("walk_talk_gap") or 0.0) for m in members) / len(members), 2)
        portfolio_risk_cells.append({"row": pid, "col": "composite_risk", "value": avg_comp})
        portfolio_risk_cells.append({"row": pid, "col": "walk_talk_gap", "value": avg_gap})

    # 3. sectorProgramme
    sectors = sorted({i["sector"] for i in issuers})
    sector_prog_cells = []
    for sec in sectors:
        members = [i for i in issuers if i["sector"] == sec]
        for pid in _PROGRAMME_IDS:
            vals = [float((m.get("programme_gaps") or {}).get(pid) or 0.0) for m in members]
            avg = round(sum(vals) / len(vals), 2) if vals else 0.0
            sector_prog_cells.append({"row": sec, "col": pid, "value": avg})

    # 4. regionBarrier (Rule R8: H = High feasibility / low barrier, L = Low feasibility / high barrier)
    rb_cells = list(region_barriers)
    if not rb_cells:
        try:
            from arp.transition_barrier.dataset import filter_scores

            for sc in filter_scores()[:18]:
                code = str(getattr(sc, "rating", "M")).strip().upper()
                if code not in ("H", "M", "L"):
                    code = "M"
                rb_cells.append(
                    {
                        "sector": str(getattr(sc, "sector", "Utilities")),
                        "jurisdiction": str(getattr(sc, "region", "European Union")),
                        "category": str(getattr(sc, "category", "Technology")),
                        "rating": code,
                        "feasibility_label": {
                            "H": "High feasibility (low structural barrier)",
                            "M": "Moderate feasibility",
                            "L": "Low feasibility (high structural barrier)",
                        }[code],
                        "confidence": str(getattr(sc, "confidence", "Medium")),
                    }
                )
        except Exception:
            pass
    # Enrich with canonical H/M/L legend preserving R8 polarity
    region_barrier_matrix = {
        "rows": sorted({c["sector"] for c in rb_cells}),
        "cols": sorted({c["jurisdiction"] for c in rb_cells}),
        "cells": rb_cells,
        "polarity_legend": {
            "H": "High feasibility (low structural barrier)",
            "M": "Moderate feasibility",
            "L": "Low feasibility (high structural barrier)",
        },
    }

    return {
        "issuerPortfolio": {
            "rows": [i["issuer_name"] for i in issuers],
            "cols": portfolios,
            "cells": issuer_portfolio_cells,
        },
        "portfolioRisk": {
            "rows": portfolios,
            "cols": ["composite_risk", "walk_talk_gap"],
            "cells": portfolio_risk_cells,
        },
        "sectorProgramme": {
            "rows": sectors,
            "cols": list(_PROGRAMME_IDS),
            "cells": sector_prog_cells,
        },
        "regionBarrier": region_barrier_matrix,
    }


def compute_portfolio_monitor(
    dsn: str,
    *,
    portfolio_id: str | None = None,
    asset_class: str | None = None,
    sector: str | None = None,
    region: str | None = None,
    hotspots_only: bool = False,
    top_n: int = 10,
    as_of: str | None = None,
    sort_by: str | None = None,
) -> dict[str, Any]:
    """Build the full deterministic EUR Portfolio Monitor payload backed by ``v_portfolio_issuer_risk_hotspots``."""
    single_fund = bool(portfolio_id and portfolio_id.strip().lower() != "all")
    effective_pid = portfolio_id if single_fund else None
    effective_ac = None if (not asset_class or asset_class.strip().lower() == "all") else asset_class.strip().lower()

    with transaction(dsn) as session:
        raw_rows, resolved_as_of = _query_hotspot_rows(
            session, portfolio_id=effective_pid, asset_class=effective_ac, as_of=as_of
        )
        prog_gaps = _load_programme_gaps(session)
        region_barriers = _load_region_barriers(session)
        portfolios = [
            {"portfolio_id": str(r[0]), "name": str(r[1])}
            for r in session.execute(text("SELECT portfolio_id, name FROM portfolios ORDER BY portfolio_id")).fetchall()
        ]

    issuers = [
        _normalize_issuer_row(r, prog_gaps.get(str(r.get("company_id")), {}), single_fund=single_fund)
        for r in raw_rows
    ]
    if sector:
        issuers = [i for i in issuers if i["sector"].lower() == sector.strip().lower()]
    if region:
        issuers = [i for i in issuers if i["region"].lower() == region.strip().lower()]
    if hotspots_only:
        issuers = [i for i in issuers if i["is_critical_hotspot"]]

    if sort_by:
        sb = sort_by.strip().lower()
        key_fn_map = {
            "composite": lambda i: float(i.get("composite_risk_score") or 0.0),
            "composite_risk": lambda i: float(i.get("composite_risk_score") or 0.0),
            "exposure": lambda i: float(i.get("aggregated_eur") or 0.0),
            "exposure_eur": lambda i: float(i.get("aggregated_eur") or 0.0),
            "financed_emissions": lambda i: float(i.get("financed_emissions_ktco2e") or 0.0),
            "financedemissions": lambda i: float(i.get("financed_emissions_ktco2e") or 0.0),
            "walk_talk_gap": lambda i: float(i.get("walk_talk_gap") or 0.0),
            "walktalkgap": lambda i: float(i.get("walk_talk_gap") or 0.0),
            "waci": lambda i: float(i.get("waci_tco2e_per_eur_m") or 0.0),
        }
        if sb in key_fn_map:
            issuers.sort(key=key_fn_map[sb], reverse=True)

    total_aum = round(sum(i["aggregated_eur"] for i in issuers), 2)
    total_eq = round(sum(i["equity_eur"] for i in issuers), 2)
    total_fi = round(sum(i["fixed_income_eur"] for i in issuers), 2)
    total_emissions = round(sum(i["financed_emissions_ktco2e"] for i in issuers), 2)
    waci_covered = [i for i in issuers if i["waci_tco2e_per_eur_m"] is not None and i["aggregated_eur"] > 0]
    waci_cov_eur = sum(i["aggregated_eur"] for i in waci_covered)
    weighted_waci = (
        round(sum(i["aggregated_eur"] * float(i["waci_tco2e_per_eur_m"]) for i in waci_covered) / waci_cov_eur, 2)
        if waci_cov_eur > 0
        else 0.0
    )
    coverage_pct = round((waci_cov_eur / total_aum) * 100.0, 2) if total_aum > 0 else 0.0
    avg_walk_talk = round(sum(i["walk_talk_gap"] for i in issuers) / len(issuers), 2) if issuers else 0.0
    hotspot_cnt = sum(1 for i in issuers if i["is_critical_hotspot"])

    steward_covered_eur = sum(
        i["aggregated_eur"]
        for i in issuers
        if i.get("coverage_tier") and str(i.get("coverage_tier")).lower() not in ("monitor", "none", "")
    )
    stewardship_cov_pct = round((steward_covered_eur / total_aum) * 100.0, 2) if total_aum > 0 else 0.0

    sector_breakdown = _aggregate_breakdown(issuers, "sector")
    region_breakdown = _aggregate_breakdown(issuers, "region")
    top_positions = issuers[: max(1, top_n)]
    top_emitters = sorted(issuers, key=lambda i: i["financed_emissions_ktco2e"], reverse=True)[: max(1, top_n)]
    heatmaps = _build_monitor_heatmaps(issuers, region_barriers)

    return {
        "currency": "EUR",
        "as_of_date": resolved_as_of,
        "filters": {
            "portfolio_id": effective_pid,
            "asset_class": effective_ac,
            "sector": sector,
            "region": region,
            "hotspots_only": hotspots_only,
        },
        "portfolios": portfolios,
        "kpis": {
            "aggregated_exposure_eur": total_aum,
            "total_aum_eur": total_aum,
            "equity_eur": total_eq,
            "fixed_income_eur": total_fi,
            "financed_emissions_ktco2e": total_emissions,
            "total_financed_emissions_ktco2e": total_emissions,
            "weighted_avg_waci": weighted_waci,
            "weighted_waci_tco2e_per_eur_m": weighted_waci,
            "coverage_pct": coverage_pct,
            "stewardship_coverage_pct": stewardship_cov_pct,
            "critical_hotspots": hotspot_cnt,
            "critical_hotspots_count": hotspot_cnt,
            "hotspot_count": hotspot_cnt,
            "issuer_count": len(issuers),
            "avg_walk_talk_gap": avg_walk_talk,
            "mean_walk_talk_gap": avg_walk_talk,
        },
        "exposure_anatomy": {
            "top_positions": top_positions,
            "by_sector": sector_breakdown,
            "by_region": region_breakdown,
            "asset_class_split": [
                {"asset_class": "equity", "eur": total_eq},
                {"asset_class": "fixed_income", "eur": total_fi},
            ],
        },
        "financed_emissions": {
            "total_ktco2e": total_emissions,
            "by_sector": sorted(sector_breakdown, key=lambda s: s["financed_emissions_ktco2e"], reverse=True),
            "largest_emitters": top_emitters,
        },
        "programme_gaps": _build_programme_radar(issuers),
        "region_barriers": region_barriers,
        "heatmaps": heatmaps,
        "hotspots": [i for i in issuers if i["is_critical_hotspot"]],
        "ledger": issuers,
        "issuers": issuers,
    }


def export_ledger_csv(issuers: list[dict[str, Any]]) -> str:
    """RFC-4180 EUR-only CSV export of the Portfolio Monitor issuer ledger."""
    fieldnames = [
        "company_id",
        "issuer_name",
        "lei",
        "isin",
        "sector",
        "region",
        "aggregated_eur",
        "equity_eur",
        "fixed_income_eur",
        "portfolios_holding",
        "waci_tco2e_per_eur_m",
        "financed_emissions_ktco2e",
        "walk_talk_gap",
        "composite_risk_score",
        "climate_gap",
        "nature_gap",
        "governance_gap",
        "ai_gap",
        "supply_chain_gap",
        "norm_severity",
        "coverage_tier",
        "current_escalation_step",
        "is_critical_hotspot",
    ]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore", quoting=csv.QUOTE_MINIMAL)
    writer.writeheader()
    for row in issuers:
        writer.writerow(row)
    return buf.getvalue()


def _metric_value_for_issuer(issuer: dict[str, Any], metric: str) -> float:
    canonical = _METRIC_ALIASES.get(metric, metric)
    mapping = {
        "exposure_eur": "aggregated_eur",
        "financed_emissions": "financed_emissions_ktco2e",
        "waci": "waci_tco2e_per_eur_m",
        "gap_climate": "climate_gap",
        "gap_nature": "nature_gap",
        "gap_governance": "governance_gap",
        "gap_ai": "ai_gap",
        "gap_supply_chain": "supply_chain_gap",
        "norm_severity": "norm_severity",
    }
    return round(_to_float(issuer.get(mapping[canonical]), 0.0), 2)


def _apply_numeric_filters(issuers: list[dict[str, Any]], parsed_filters: dict[str, str]) -> list[dict[str, Any]]:
    field_map = {
        "risk": "composite_risk_score",
        "composite_risk": "composite_risk_score",
        "composite_risk_score": "composite_risk_score",
        "exposure_eur": "aggregated_eur",
        "waci": "waci_tco2e_per_eur_m",
        "walk_talk_gap": "walk_talk_gap",
        "financed_emissions": "financed_emissions_ktco2e",
    }
    out = issuers
    for fk, raw_val in parsed_filters.items():
        if ":" in fk:
            key, op = fk.split(":", 1)
        elif fk in _NUMERIC_FILTER_KEYS:
            key, op = fk, "="
        else:
            continue
        target = float(raw_val)
        col = field_map[key]
        filtered = []
        for row in out:
            v = _to_float(row.get(col), 0.0)
            if (
                (op == ">=" and v >= target)
                or (op == "<=" and v <= target)
                or (op == ">" and v > target)
                or (op == "<" and v < target)
                or (op == "=" and v == target)
            ):
                filtered.append(row)
        out = filtered
    return out


def build_portfolio_chart_spec(
    dsn: str,
    *,
    chart_type: str = "bar",
    group_by: str = "issuer",
    metric: str = "exposure_eur",
    top: int = 10,
    filters: list[str] | None = None,
    title: str | None = None,
) -> ChartSpec:
    """Build a deterministic EUR ``ChartSpec`` from Postgres holdings & risk data (shared by CLI & Chat)."""
    if chart_type not in VALID_CHART_TYPES:
        raise ValueError(f"Unsupported chart type {chart_type!r}. Valid: {VALID_CHART_TYPES}")
    canonical_metric = _METRIC_ALIASES.get(metric, metric)
    if canonical_metric not in SUPPORTED_CHART_METRICS:
        raise ValueError(f"Unsupported metric {metric!r}. Valid: {SUPPORTED_CHART_METRICS}")
    metric = canonical_metric
    if group_by not in SUPPORTED_GROUP_BY:
        raise ValueError(f"Unsupported group_by {group_by!r}. Valid: {SUPPORTED_GROUP_BY}")
    if top <= 0:
        raise ValueError("--top must be a positive integer")

    parsed_filters = parse_safe_filters(filters)
    monitor = compute_portfolio_monitor(
        dsn,
        portfolio_id=parsed_filters.get("portfolio_id") or parsed_filters.get("portfolio"),
        asset_class=parsed_filters.get("asset_class"),
        sector=parsed_filters.get("sector"),
        region=parsed_filters.get("region") or parsed_filters.get("country"),
        hotspots_only=parsed_filters.get("hotspots_only", "").lower() in ("1", "true", "yes"),
        top_n=top,
    )
    issuers = _apply_numeric_filters(monitor["issuers"], parsed_filters)
    if "tier" in parsed_filters or "coverage_tier" in parsed_filters:
        want_tier = (parsed_filters.get("tier") or parsed_filters.get("coverage_tier") or "").lower()
        issuers = [i for i in issuers if str(i.get("coverage_tier") or "").lower() == want_tier]

    metric_label, unit = _METRIC_META[metric]
    cli_parts = [f"arp portfolio chart --type {chart_type} --group-by {group_by} --metric {metric} --top {top}"]
    for raw_f in filters or []:
        if raw_f.strip():
            cli_parts.append(f"--filter {raw_f.strip()}")
    cli_command = " ".join(cli_parts)

    rows = _group_chart_rows(issuers, group_by=group_by, metric=metric, top=top)
    if chart_type == "pareto" and rows:
        total = sum(max(0.0, float(r["value"])) for r in rows)
        running = 0.0
        for idx, r in enumerate(rows):
            running += max(0.0, float(r["value"]))
            r["cumulative_pct"] = (
                100.0
                if (total > 0 and idx == len(rows) - 1)
                else (round((running / total) * 100.0, 2) if total > 0 else 0.0)
            )

    return ChartSpec(
        chart_type=chart_type,  # type: ignore[arg-type]
        title=title or f"{metric_label} by {group_by.replace('_', ' ').title()}",
        subtitle=f"Top {top} · Deterministic EUR rollup",
        currency="EUR",
        x_field="label",
        y_field="value",
        x_label=group_by.replace("_", " ").title(),
        y_label=metric_label,
        unit=unit,
        as_of_date=monitor["as_of_date"],
        coverage_pct=monitor["kpis"]["coverage_pct"],
        metric=metric,
        group_by=group_by,
        cli_command=cli_command,
        data=rows,
    )


def _group_chart_rows(
    issuers: list[dict[str, Any]], *, group_by: str, metric: str, top: int
) -> list[dict[str, Any]]:
    if group_by in ("issuer", "company", "company_name", "issuer_name"):
        rows = [
            {
                "label": i["issuer_name"],
                "company_name": i["issuer_name"],
                "company_id": i["company_id"],
                "sector": i["sector"],
                "region": i["region"],
                "value": _metric_value_for_issuer(i, metric),
                "exposure_eur": i["aggregated_eur"],
            }
            for i in issuers
        ]
        rows.sort(key=lambda r: float(r["value"]), reverse=True)
        return rows[:top]

    if group_by == "programme":
        prog_keys = [
            ("Climate", "climate_gap"),
            ("Nature", "nature_gap"),
            ("Governance", "governance_gap"),
            ("AI & Digital", "ai_gap"),
            ("Supply Chain", "supply_chain_gap"),
            ("Norm Violations", "norm_severity"),
        ]
        out = []
        for label, key in prog_keys:
            vals = [float(i.get(key) or 0.0) for i in issuers if float(i.get(key) or 0.0) > 0]
            out.append({"label": label, "value": round(sum(vals) / len(vals), 2) if vals else 0.0})
        out.sort(key=lambda r: float(r["value"]), reverse=True)
        return out[:top]

    key_field = "region" if group_by in ("region", "country") else "sector"
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    if group_by == "portfolio":
        for i in issuers:
            for pid in i.get("portfolio_ids") or ["(unassigned)"]:
                grouped[pid].append(i)
    elif group_by == "asset_class":
        eq = round(sum(i["equity_eur"] for i in issuers), 2)
        fi = round(sum(i["fixed_income_eur"] for i in issuers), 2)
        return [
            {"label": "equity", "value": eq},
            {"label": "fixed_income", "value": fi},
        ][:top]
    else:
        for i in issuers:
            grouped[str(i.get(key_field) or "Unclassified")].append(i)

    is_additive = metric in ("exposure_eur", "financed_emissions")
    rows = []
    for label, grp in grouped.items():
        if metric == "waci":
            cov = [i for i in grp if i.get("waci_tco2e_per_eur_m") is not None and i["aggregated_eur"] > 0]
            cov_eur = sum(i["aggregated_eur"] for i in cov)
            agg_val = (
                round(sum(i["aggregated_eur"] * float(i["waci_tco2e_per_eur_m"]) for i in cov) / cov_eur, 2)
                if cov_eur > 0
                else 0.0
            )
        else:
            vals = [_metric_value_for_issuer(i, metric) for i in grp]
            agg_val = round(sum(vals), 2) if is_additive else (round(sum(vals) / len(vals), 2) if vals else 0.0)
        rows.append({"label": label, "value": agg_val, "issuer_count": len(grp)})
    rows.sort(key=lambda r: float(r["value"]), reverse=True)
    return rows[:top]


_UNSUPPORTED_DIM_RE = re.compile(
    r"\b(?:by|group(?:ed)?\s+by)\s+(?:ceo\s+)?(zodiac|astrology|horoscope|weather|shoe\s+size|favorite\s+color|blood\s+type|sign)\b",
    re.IGNORECASE,
)
_EXPOSURE_TO_COMPANY_RE = re.compile(
    r"(?:exposure|position|holding|stake)\s+(?:to|in)\s+([A-Za-z0-9][A-Za-z0-9&.\-\s]{1,60}?)(?:\?|$|\s+in\s+eur)",
    re.IGNORECASE,
)
_TOP_N_RE = re.compile(r"\btop\s+(\d{1,3})\b", re.IGNORECASE)


def _infer_qa_metric_and_group(ql: str) -> tuple[str, str]:
    """Deterministically map a natural-language portfolio question to (metric, group_by)."""
    metric_rules = (
        ("norm" in ql and ("violation" in ql or "severity" in ql), "norm_severity"),
        ("climate" in ql and "gap" in ql, "gap_climate"),
        ("nature" in ql and "gap" in ql, "gap_nature"),
        ("governance" in ql and "gap" in ql, "gap_governance"),
        ("supply chain" in ql and "gap" in ql, "gap_supply_chain"),
        (("ai " in ql or " ai" in ql) and "gap" in ql, "gap_ai"),
        ("waci" in ql or "carbon intensity" in ql, "waci"),
        ("emission" in ql, "financed_emissions"),
    )
    metric = next((m for cond, m in metric_rules if cond), "exposure_eur")

    group_rules = (
        ("by sector" in ql or ("sector" in ql and "breakdown" in ql), "sector"),
        ("by region" in ql or "by country" in ql, "region"),
        ("by portfolio" in ql or "by fund" in ql, "portfolio"),
        ("by programme" in ql or "by program" in ql, "programme"),
        ("by asset class" in ql, "asset_class"),
    )
    group_by = next((g for cond, g in group_rules if cond), "company_name")
    return metric, group_by


def answer_portfolio_question_deterministic(
    dsn: str,
    question: str,
    *,
    portfolio_ids: list[str] | None = None,
    as_of: str | None = None,
) -> dict[str, Any]:
    """Zero-LLM deterministic SQL-backed portfolio QA engine returning ChartSpec + reproducible CLI command (F19)."""
    q = question.strip()
    ql = q.lower()

    if _UNSUPPORTED_DIM_RE.search(q):
        return {
            "resolvable": False,
            "answer_text": "Cannot group portfolio data by that dimension. Supported dimensions: company_name, sector, region, portfolio, programme, asset_class.",
            "clarification": "Unsupported grouping dimension requested. Please choose from company_name, sector, region, portfolio, programme, or asset_class.",
            "chart_spec": None,
            "cli_command": None,
            "currency": "EUR",
        }

    pid_filter = portfolio_ids[0] if portfolio_ids and len(portfolio_ids) == 1 else None
    monitor = compute_portfolio_monitor(dsn, portfolio_id=pid_filter, as_of=as_of)
    issuers = monitor["issuers"]

    # Specific company lookup guard: never fabricate EUR figures for unknown companies
    m_comp = _EXPOSURE_TO_COMPANY_RE.search(q)
    if m_comp:
        target = m_comp.group(1).strip().rstrip("?.!,")
        tl = target.lower()
        generic_terms = {
            "eur",
            "europe",
            "utilities",
            "energy",
            "materials",
            "industrials",
            "sector",
            "region",
            "top",
            "all",
            "our portfolio",
            "the portfolio",
        }
        if tl not in generic_terms:
            matched = [i for i in issuers if tl in i["issuer_name"].lower() or i["issuer_name"].lower() in tl]
            if not matched:
                return {
                    "resolvable": False,
                    "answer_text": f"No portfolio holdings found matching '{target}'.",
                    "clarification": f"Issuer '{target}' was not found in the current portfolio holdings snapshot.",
                    "chart_spec": None,
                    "cli_command": None,
                    "as_of_date": monitor["as_of_date"],
                    "coverage_pct": monitor["kpis"]["coverage_pct"],
                    "currency": "EUR",
                }

    metric, group_by = _infer_qa_metric_and_group(ql)

    m_top = _TOP_N_RE.search(q)
    top = max(1, min(50, int(m_top.group(1)))) if m_top else (10 if group_by == "company_name" else 20)
    chart_type = "pareto" if "pareto" in ql else "bar"

    filters = [f"portfolio_id={pid_filter}"] if pid_filter else []
    spec = build_portfolio_chart_spec(
        dsn,
        chart_type=chart_type,
        group_by=group_by,
        metric=metric,
        top=top,
        filters=filters,
    )
    kpis = monitor["kpis"]
    summary_bits = [f"{r['label']}: {r['value']}" for r in spec.data[:5]]
    if metric == "waci":
        answer_text = (
            f"Portfolio weighted average WACI is {kpis['weighted_avg_waci']} tCO2e/EUR M "
            f"(coverage: {kpis['coverage_pct']}% of EUR {kpis['aggregated_exposure_eur']:,.0f}, as of {spec.as_of_date}). "
            + ("; ".join(summary_bits) if summary_bits else "")
        )
    else:
        answer_text = (
            f"Deterministic EUR portfolio rollup ({metric} by {group_by}, as of {spec.as_of_date}, "
            f"coverage {kpis['coverage_pct']}%): " + ("; ".join(summary_bits) if summary_bits else "No matching rows.")
        )

    return {
        "resolvable": True,
        "answer_text": answer_text,
        "chart_spec": spec.model_dump(mode="json"),
        "cli_command": spec.cli_command,
        "as_of_date": spec.as_of_date,
        "coverage_pct": kpis["coverage_pct"],
        "currency": "EUR",
        "vintage": {"as_of": spec.as_of_date, "currency": "EUR"},
    }
