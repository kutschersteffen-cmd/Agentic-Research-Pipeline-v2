"""Custom Voting Dashboard & Chart Studio persistence (spec stewardiq-voting-studio).

Stores user-built dashboards and widget definitions in Postgres `app_documents` JSONB via
`JsonDocumentRepo(dsn, "stewardiq_voting_dashboards")`, alongside institutional built-in presets.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from arp.db.json_document_repo import JsonDocumentRepo

NAMESPACE = "stewardiq_voting_dashboards"

BUILTIN_DASHBOARDS: tuple[dict[str, Any], ...] = (
    {
        "dashboard_id": "preset-executive-overview",
        "name": "Executive Stewardship Overview",
        "description": "Multi-year DWS Investment GmbH voting footprint, seasonality, top markets, and 2026 dissent drivers.",
        "builtin": True,
        "default_filters": {},
        "widgets": [
            {
                "widget_id": "w-annual",
                "title": "Annual Voting Volume (2023–2026)",
                "subtitle": "Unique meetings & fund×meeting ballots by calendar year",
                "chart_type": "bar",
                "dimension": "year",
                "metric": "unique_meetings",
                "metrics": ["unique_meetings", "fund_meetings"],
                "limit": 10,
                "span": 1,
            },
            {
                "widget_id": "w-season",
                "title": "Proxy Season Seasonality (Jan–Dec)",
                "subtitle": "Monthly distribution of shareholder meetings",
                "chart_type": "line",
                "dimension": "month",
                "metric": "unique_meetings",
                "metrics": ["unique_meetings"],
                "limit": 12,
                "span": 1,
            },
            {
                "widget_id": "w-markets",
                "title": "Top 12 Markets (Multi-Column)",
                "subtitle": "Unique meetings, fund×meetings & share by country",
                "chart_type": "hbar",
                "dimension": "country",
                "metric": "unique_meetings",
                "metrics": ["unique_meetings", "fund_meetings", "share_pct"],
                "limit": 12,
                "span": 1,
            },
            {
                "widget_id": "w-votes",
                "title": "Proposal Vote Breakdown",
                "subtitle": "Distribution of DWS vote decisions across proposals",
                "chart_type": "donut",
                "dimension": "dws_vote",
                "metric": "proposals",
                "metrics": ["proposals", "share_pct"],
                "limit": 8,
                "span": 1,
            },
            {
                "widget_id": "w-esg-exec",
                "title": "E / S / G Resolution Mix",
                "subtitle": "Environmental, Social & Governance proposals and dissent rate",
                "chart_type": "donut",
                "dimension": "esg_pillar",
                "metric": "proposals",
                "metrics": ["proposals", "for_rate", "dissent_rate", "share_pct"],
                "limit": 6,
                "span": 1,
            },
            {
                "widget_id": "w-entity-compare",
                "title": "DWS Legal Entity Comparison",
                "subtitle": "Side-by-side comparison of selected DWS legal entities",
                "chart_type": "bar",
                "dimension": "fund_family",
                "metric": "fund_meetings",
                "metrics": ["unique_meetings", "fund_meetings", "dissent_rate"],
                "limit": 10,
                "span": 1,
            },
            {
                "widget_id": "w-sponsor-exec",
                "title": "Management vs. Shareholder Proposals",
                "subtitle": "Proposal volume, FOR support & dissent rate by sponsor",
                "chart_type": "bar",
                "dimension": "sponsor",
                "metric": "proposals",
                "metrics": ["proposals", "for_rate", "dissent_rate"],
                "limit": 4,
                "span": 1,
            },
            {
                "widget_id": "w-cat-exec",
                "title": "Proposal Categories — Climate, Say on Pay & Shareholder",
                "subtitle": "Management vs Shareholder resolutions, Say on Pay & Climate Plans",
                "chart_type": "hbar",
                "dimension": "proposal_category",
                "metric": "proposals",
                "metrics": ["proposals", "for_rate", "dissent_count", "dissent_rate"],
                "limit": 12,
                "span": 2,
            },
            {
                "widget_id": "w-fund-compare",
                "title": "Fund-by-Fund Voting Comparison",
                "subtitle": "Meetings, proposals, dissents & dissent rate per selected fund",
                "chart_type": "hbar",
                "dimension": "fund_name",
                "metric": "unique_meetings",
                "metrics": ["unique_meetings", "proposals", "dissent_count", "dissent_rate"],
                "limit": 12,
                "span": 2,
            },
            {
                "widget_id": "w-clauses",
                "title": "Top Cited DWS Policy Guidelines",
                "subtitle": "Most frequent policy guidelines driving votes against management",
                "chart_type": "hbar",
                "dimension": "policy_clause",
                "metric": "dissent_count",
                "metrics": ["dissent_count", "with_rationale", "share_pct"],
                "limit": 10,
                "span": 2,
            },
        ],
    },
    {
        "dashboard_id": "preset-dissent-deep-dive",
        "name": "Governance Dissent Deep-Dive",
        "description": "Focus on votes against management across markets, issuers, and DWS policy guidelines.",
        "builtin": True,
        "default_filters": {"against_only": True},
        "widgets": [
            {
                "widget_id": "w-dissent-rate-country",
                "title": "Dissent Rate by Market (%)",
                "subtitle": "Dissent rate, dissent count & votable items (min 5 votable)",
                "chart_type": "hbar",
                "dimension": "country",
                "metric": "dissent_rate",
                "metrics": ["dissent_rate", "dissent_count", "votable_proposals"],
                "limit": 12,
                "span": 1,
            },
            {
                "widget_id": "w-dissent-companies",
                "title": "Most Dissented Issuers",
                "subtitle": "Companies with the highest count of votes against management",
                "chart_type": "hbar",
                "dimension": "company_name",
                "metric": "dissent_count",
                "metrics": ["dissent_count", "dissent_rate"],
                "limit": 12,
                "span": 1,
            },
            {
                "widget_id": "w-dissent-clauses",
                "title": "Policy Guideline Breakdown (Multi-Column)",
                "subtitle": "DWS Corporate Governance & Proxy Voting Policy guidelines",
                "chart_type": "hbar",
                "dimension": "policy_clause",
                "metric": "dissent_count",
                "metrics": ["dissent_count", "proposals", "with_rationale", "share_pct"],
                "limit": 15,
                "span": 2,
            },
        ],
    },
    {
        "dashboard_id": "preset-fund-footprint",
        "name": "Fund & Market Footprint",
        "description": "Legal entity participation across DWS Investment S.A. and DWS Investment GmbH funds.",
        "builtin": True,
        "default_filters": {},
        "widgets": [
            {
                "widget_id": "w-fund-families",
                "title": "Fund Family Participation",
                "subtitle": "Fund × meeting ballots cast by DWS legal entity",
                "chart_type": "donut",
                "dimension": "fund_family",
                "metric": "fund_meetings",
                "limit": 6,
                "span": 1,
            },
            {
                "widget_id": "w-mtypes",
                "title": "Meeting Types",
                "subtitle": "Annual, Special, Extraordinary, and Court meetings",
                "chart_type": "hbar",
                "dimension": "meeting_type",
                "metric": "unique_meetings",
                "limit": 8,
                "span": 1,
            },
            {
                "widget_id": "w-fund-mtg-year",
                "title": "Fund × Meeting Growth by Year",
                "subtitle": "Total fund-level ballots executed annually",
                "chart_type": "bar",
                "dimension": "year",
                "metric": "fund_meetings",
                "metrics": ["fund_meetings", "unique_meetings"],
                "limit": 10,
                "span": 2,
            },
        ],
    },
    {
        "dashboard_id": "preset-company-analytics",
        "name": "Company Analysis",
        "description": "Consolidated single-company view: most recent meeting agenda, vote decisions, rationales & DWS guidelines, multi-year agenda timeline, and sector/region peer benchmark.",
        "builtin": True,
        "default_filters": {},
        "widgets": [
            {
                "widget_id": "w-co-yearly",
                "title": "Multi-Year Support vs. Dissent Trend",
                "subtitle": "Annual FOR support (%) and dissent rate (%) across shareholder meetings",
                "chart_type": "bar",
                "dimension": "year",
                "metric": "for_rate",
                "metrics": ["for_rate", "dissent_rate", "proposals"],
                "limit": 10,
                "span": 1,
            },
            {
                "widget_id": "w-co-votes",
                "title": "Vote Decision Composition",
                "subtitle": "Cumulative For / Against / Abstain / Withhold split for selected company",
                "chart_type": "donut",
                "dimension": "dws_vote",
                "metric": "proposals",
                "metrics": ["proposals", "share_pct"],
                "limit": 8,
                "span": 1,
            },
            {
                "widget_id": "w-co-esg",
                "title": "E / S / G Resolution Mix",
                "subtitle": "Environmental, Social & Governance proposals and dissent rate",
                "chart_type": "donut",
                "dimension": "esg_pillar",
                "metric": "proposals",
                "metrics": ["proposals", "for_rate", "dissent_rate"],
                "limit": 6,
                "span": 1,
            },
            {
                "widget_id": "w-co-clauses",
                "title": "Recurring DWS Policy Guidelines",
                "subtitle": "DWS guidelines cited against management over time",
                "chart_type": "hbar",
                "dimension": "policy_clause",
                "metric": "dissent_count",
                "metrics": ["dissent_count", "with_rationale", "share_pct"],
                "limit": 10,
                "span": 1,
            },
            {
                "widget_id": "w-co-categories",
                "title": "Proposal Categories — Climate Plans, Say on Pay & Shareholder Proposals",
                "subtitle": "Multi-year breakdown by resolution category",
                "chart_type": "hbar",
                "dimension": "proposal_category",
                "metric": "proposals",
                "metrics": ["proposals", "for_rate", "dissent_count", "dissent_rate"],
                "limit": 12,
                "span": 2,
            },
        ],
    },
    {
        "dashboard_id": "preset-regional-sector-analytics",
        "name": "Region, Market & Sector Benchmarks",
        "description": "Compare one region or market against peers across sectors, multi-year divergence trends, governance commonalities, and emerging stewardship topics.",
        "builtin": True,
        "default_filters": {},
        "widgets": [
            {
                "widget_id": "w-reg-markets",
                "title": "Market-by-Market Dissent Comparison",
                "subtitle": "Dissent rate, dissent count & meetings across global markets",
                "chart_type": "hbar",
                "dimension": "country",
                "metric": "dissent_rate",
                "metrics": ["dissent_rate", "unique_meetings", "dissent_count"],
                "limit": 12,
                "span": 1,
            },
            {
                "widget_id": "w-reg-clauses",
                "title": "Regional Policy Guideline Drivers",
                "subtitle": "Most cited DWS governance policy guidelines in active scope",
                "chart_type": "hbar",
                "dimension": "policy_clause",
                "metric": "dissent_count",
                "metrics": ["dissent_count", "share_pct"],
                "limit": 10,
                "span": 1,
            },
        ],
    },
    {
        "dashboard_id": "preset-proposal-categories",
        "name": "Proposal Categories",
        "description": "Sortable line-item detail view for every proposal category with vote decisions, rationales, triggered DWS guidelines, and category-level analytics.",
        "builtin": True,
        "default_filters": {},
        "widgets": [],
    },
)

FUND_GROUPS_NAMESPACE = "stewardiq_voting_fund_groups"


def _builtin_map() -> dict[str, dict[str, Any]]:
    return {d["dashboard_id"]: dict(d) for d in BUILTIN_DASHBOARDS}


def _repo(dsn: str) -> JsonDocumentRepo:
    return JsonDocumentRepo(dsn, NAMESPACE)


def _group_repo(dsn: str) -> JsonDocumentRepo:
    return JsonDocumentRepo(dsn, FUND_GROUPS_NAMESPACE)


def list_dashboards(dsn: str) -> list[dict[str, Any]]:
    """Return built-in institutional presets followed by user-created custom dashboards."""
    custom = _repo(dsn).list_all()
    custom_sorted = sorted(custom, key=lambda d: str(d.get("updated_at") or ""), reverse=True)
    return [dict(d) for d in BUILTIN_DASHBOARDS] + custom_sorted


def get_dashboard(dsn: str, dashboard_id: str) -> dict[str, Any] | None:
    builtins = _builtin_map()
    if dashboard_id in builtins:
        return builtins[dashboard_id]
    return _repo(dsn).get(dashboard_id)


def save_dashboard(dsn: str, payload: dict[str, Any], *, actor: str) -> dict[str, Any]:
    """Create or update a custom dashboard in Postgres JSONB."""
    builtins = _builtin_map()
    dash_id = str(payload.get("dashboard_id") or "").strip()
    if not dash_id or dash_id in builtins:
        dash_id = f"custom-{uuid.uuid4().hex[:10]}"

    now = datetime.now(UTC).isoformat()
    existing = _repo(dsn).get(dash_id)
    doc = {
        "dashboard_id": dash_id,
        "name": str(payload.get("name") or "Untitled Voting Dashboard").strip(),
        "description": str(payload.get("description") or "").strip(),
        "builtin": False,
        "default_filters": dict(payload.get("default_filters") or {}),
        "widgets": list(payload.get("widgets") or []),
        "created_by": existing.get("created_by", actor) if existing else actor,
        "updated_by": actor,
        "created_at": existing.get("created_at", now) if existing else now,
        "updated_at": now,
    }
    _repo(dsn).put(dash_id, doc)
    return doc


def duplicate_dashboard(dsn: str, source_id: str, *, name: str | None, actor: str) -> dict[str, Any] | None:
    src = get_dashboard(dsn, source_id)
    if src is None:
        return None
    copy_payload = {
        "name": (name or f"{src['name']} (Copy)").strip(),
        "description": src.get("description", ""),
        "default_filters": dict(src.get("default_filters") or {}),
        "widgets": [dict(w) for w in src.get("widgets") or []],
    }
    return save_dashboard(dsn, copy_payload, actor=actor)


def delete_dashboard(dsn: str, dashboard_id: str) -> bool:
    if dashboard_id in _builtin_map():
        return False
    return _repo(dsn).delete(dashboard_id)


def list_fund_groups(dsn: str) -> list[dict[str, Any]]:
    """Return user-defined fund groups saved in Postgres JSONB."""
    items = _group_repo(dsn).list_all()
    return sorted(items, key=lambda g: str(g.get("name") or "").lower())


def get_fund_group(dsn: str, group_id: str) -> dict[str, Any] | None:
    return _group_repo(dsn).get(group_id)


def save_fund_group(dsn: str, payload: dict[str, Any], *, actor: str) -> dict[str, Any]:
    """Create or update a user-defined fund group (named basket of DWS fund_ids)."""
    gid = str(payload.get("group_id") or "").strip() or f"grp-{uuid.uuid4().hex[:10]}"
    now = datetime.now(UTC).isoformat()
    existing = _group_repo(dsn).get(gid)
    fund_ids = sorted({int(f) for f in (payload.get("fund_ids") or [])})
    doc = {
        "group_id": gid,
        "name": str(payload.get("name") or "Untitled Fund Group").strip(),
        "description": str(payload.get("description") or "").strip(),
        "fund_ids": fund_ids,
        "created_by": existing.get("created_by", actor) if existing else actor,
        "updated_by": actor,
        "created_at": existing.get("created_at", now) if existing else now,
        "updated_at": now,
    }
    _group_repo(dsn).put(gid, doc)
    return doc


def delete_fund_group(dsn: str, group_id: str) -> bool:
    return _group_repo(dsn).delete(group_id)
