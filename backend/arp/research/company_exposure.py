"""The exposure values of one stored company match (spec theme-company-exposure). No model call."""

from __future__ import annotations

BASES = ["reported", "catalogue", "extracted", "modelled"]  # strongest first
RELATION_ROLE = {"buys": "adopter", "operates": "operator", "develops": "developer"}


def _value(metric: dict | None, sources) -> float | None:
    if metric and metric.get("source") in sources:
        return metric.get("value_pct")
    return None


def _activity(m: dict, activity_tiers: dict[str, str]) -> dict:
    included = m.get("verdict") == "include"
    rev = (m.get("revenue_exposure") or {}).get("revenue") or {}
    share = _value(rev, BASES) if included and m.get("review_decision") != "edit" else None  # a reviewer's tier replaces the computed share
    modelled = share is not None and rev.get("source") == "modelled"
    relation = m.get("relation")
    role = None
    if included:
        if relation in RELATION_ROLE:
            role = RELATION_ROLE[relation]
        elif relation is None and m.get("company_role") == "innovator":
            role = "developer"
        else:
            role = "maker" if activity_tiers.get(m.get("activity_id"), "core") == "core" else "supplier"
    return {
        "activity_id": m.get("activity_id"), "activity_name": m.get("activity_name"), "verdict": m.get("verdict"),
        "share": share, "share_low": rev.get("low_pct") if modelled else None,
        "share_high": rev.get("high_pct") if modelled else None,
        "basis": (rev.get("source") if share is not None else "label") if included else None,
        "relation": relation, "role": role,
    }
