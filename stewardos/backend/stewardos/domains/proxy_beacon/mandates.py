"""Multi-policy Client Mandates, Split Voting allocation, SRD II markers & Regulatory Exports."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass

from stewardos.domains.proxy_beacon.policy_engine import (
    PolicyInput,
    PolicyThresholds,
    evaluate_house_policy,
)


@dataclass(frozen=True)
class ClientMandate:
    mandate_id: str
    name: str
    policy_name: str
    aum_share_pct: int
    thresholds: PolicyThresholds


POLICY_PRESETS: dict[str, PolicyThresholds] = {
    "House Stewardship 2026 (Standard)": PolicyThresholds(),
    "US Americas 2026 (Form N-PX Baseline)": PolicyThresholds(
        max_director_boards=5,
        max_ceo_pay_ratio=3.5,
        min_transition_plan_score=30.0,
    ),
    "Climate & Net-Zero Stewardship (Strict)": PolicyThresholds(
        max_director_boards=3,
        min_board_independence_pct=65.0,
        max_ceo_pay_ratio=2.0,
        min_transition_plan_score=65.0,
    ),
    "Management-Aligned Baseline": PolicyThresholds(
        max_director_boards=6,
        min_board_independence_pct=33.0,
        max_ceo_pay_ratio=5.0,
        min_transition_plan_score=0.0,
    ),
}

DEFAULT_CLIENT_MANDATES: tuple[ClientMandate, ...] = (
    ClientMandate(
        mandate_id="GLOBAL_CORE_EQ",
        name="Global Core Equity Fund",
        policy_name="House Stewardship 2026 (Standard)",
        aum_share_pct=45,
        thresholds=POLICY_PRESETS["House Stewardship 2026 (Standard)"],
    ),
    ClientMandate(
        mandate_id="US_500_INDEX",
        name="US Equity 500 Index",
        policy_name="US Americas 2026 (Form N-PX Baseline)",
        aum_share_pct=30,
        thresholds=POLICY_PRESETS["US Americas 2026 (Form N-PX Baseline)"],
    ),
    ClientMandate(
        mandate_id="NORDIC_CLIMATE",
        name="Nordic Pension Climate Alpha",
        policy_name="Climate & Net-Zero Stewardship (Strict)",
        aum_share_pct=15,
        thresholds=POLICY_PRESETS["Climate & Net-Zero Stewardship (Strict)"],
    ),
    ClientMandate(
        mandate_id="INST_BETA_MGMT",
        name="Institutional Mandate Beta",
        policy_name="Management-Aligned Baseline",
        aum_share_pct=10,
        thresholds=POLICY_PRESETS["Management-Aligned Baseline"],
    ),
)

# Runtime state for mandate policy assignments & per-resolution mandate overrides
_ACTIVE_MANDATE_POLICIES: dict[str, str] = {
    m.mandate_id: m.policy_name for m in DEFAULT_CLIENT_MANDATES
}
_MANDATE_VOTE_OVERRIDES: dict[tuple[str, str], str] = {}
_ACTIVE_POLICY_VERSION: str = "house-2026.1"


def get_active_policy_version() -> str:
    return _ACTIVE_POLICY_VERSION


def set_active_policy_version(version_tag: str, thresholds: PolicyThresholds | None = None) -> str:
    global _ACTIVE_POLICY_VERSION
    _ACTIVE_POLICY_VERSION = version_tag.strip() or _ACTIVE_POLICY_VERSION
    if thresholds is not None:
        POLICY_PRESETS[f"Published ({_ACTIVE_POLICY_VERSION})"] = thresholds
    return _ACTIVE_POLICY_VERSION


def list_policy_preset_names() -> list[str]:
    return list(POLICY_PRESETS.keys())


def register_custom_policy(policy_name: str, thresholds: PolicyThresholds) -> str:
    clean = policy_name.strip() or "Custom Institutional Policy 2026"
    POLICY_PRESETS[clean] = thresholds
    return clean


def get_active_mandates() -> tuple[ClientMandate, ...]:
    result: list[ClientMandate] = []
    for m in DEFAULT_CLIENT_MANDATES:
        assigned = _ACTIVE_MANDATE_POLICIES.get(m.mandate_id, m.policy_name)
        thresholds = POLICY_PRESETS.get(assigned, m.thresholds)
        result.append(
            ClientMandate(
                mandate_id=m.mandate_id,
                name=m.name,
                policy_name=assigned,
                aum_share_pct=m.aum_share_pct,
                thresholds=thresholds,
            )
        )
    return tuple(result)


def assign_mandate_policy(mandate_id: str, policy_name: str) -> dict:
    if policy_name not in POLICY_PRESETS:
        raise ValueError(f"Unknown policy preset '{policy_name}'.")
    _ACTIVE_MANDATE_POLICIES[mandate_id] = policy_name
    for m in get_active_mandates():
        if m.mandate_id == mandate_id:
            return {
                "mandate_id": m.mandate_id,
                "name": m.name,
                "policy_name": m.policy_name,
                "aum_share_pct": m.aum_share_pct,
            }
    raise ValueError(f"Unknown mandate_id '{mandate_id}'.")


def set_mandate_vote_override(resolution_id: str, mandate_id: str, direction: str) -> dict:
    clean = direction.upper()
    if clean not in {"FOR", "AGAINST", "ABSTAIN", "REFER"}:
        raise ValueError(f"Invalid vote direction '{direction}'.")
    _MANDATE_VOTE_OVERRIDES[(resolution_id, mandate_id)] = clean
    return {"resolution_id": resolution_id, "mandate_id": mandate_id, "direction": clean}


def compute_split_voting(
    pin: PolicyInput,
    management_rec: str,
    mandates: tuple[ClientMandate, ...] | None = None,
    resolution_id: str | None = None,
) -> dict:
    """Evaluate a resolution across all client mandates to detect SPLIT and SRD II SIG markers."""
    active_mandates = mandates if mandates is not None else get_active_mandates()
    allocations: list[dict] = []
    for_pct = 0
    against_pct = 0
    refer_pct = 0
    directions_seen: set[str] = set()

    for m in active_mandates:
        m_in = PolicyInput(
            category=pin.category,
            proponent=pin.proponent,
            facts=pin.facts,
            stalled_engagement_days=pin.stalled_engagement_days,
            engagement_escalation_triggered=pin.engagement_escalation_triggered,
            thresholds=m.thresholds,
        )
        dec = evaluate_house_policy(m_in)
        override_dir = (
            _MANDATE_VOTE_OVERRIDES.get((resolution_id, m.mandate_id))
            if resolution_id
            else None
        )
        d = override_dir or dec.recommended_direction.value
        directions_seen.add(d)
        if d == "FOR":
            for_pct += m.aum_share_pct
        elif d == "AGAINST":
            against_pct += m.aum_share_pct
        else:
            refer_pct += m.aum_share_pct
        allocations.append(
            {
                "mandate_id": m.mandate_id,
                "mandate_name": m.name,
                "policy_name": m.policy_name,
                "aum_share_pct": m.aum_share_pct,
                "direction": d,
                "is_overridden": override_dir is not None,
                "triggered_rules": list(dec.triggered_rule_ids),
            }
        )

    is_split = len(directions_seen) > 1
    primary_dir = allocations[0]["direction"] if allocations else "FOR"
    against_mgmt = primary_dir != management_rec
    srd2_markers: list[str] = []
    if against_mgmt:
        srd2_markers.append("Against Management")
    if is_split:
        srd2_markers.append("Split Across Mandates")
    if pin.engagement_escalation_triggered:
        srd2_markers.append("Engagement Escalation")

    return {
        "is_split": is_split,
        "is_significant_srd2": bool(srd2_markers),
        "srd2_markers": srd2_markers,
        "for_pct": for_pct,
        "against_pct": against_pct,
        "refer_pct": refer_pct,
        "mandate_allocations": allocations,
    }


def export_decisions_csv(meetings: list[dict], split_mode: bool = False) -> str:
    """Export Form N-PX / ProxyEdge / Split Vote Recommendations as CSV (recommendation-only)."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    if split_mode:
        writer.writerow([
            "FiscalYear", "MeetingDate", "Ticker", "Issuer", "BallotNumber", "Proposal",
            "Mandate", "Policy", "SharePct", "RecommendedVote", "SRD2_Significant",
        ])
        for m in meetings:
            for r in m["resolutions"]:
                sv = r.get("split_voting") or {}
                for alloc in sv.get("mandate_allocations", []):
                    writer.writerow([
                        m["fiscal_year"], m["meeting_date"], m["ticker"], m["issuer_name"],
                        r["ballot_number"], r["title"], alloc["mandate_name"], alloc["policy_name"],
                        alloc["aum_share_pct"], alloc["direction"], sv.get("is_significant_srd2", False),
                    ])
    else:
        writer.writerow([
            "FiscalYear", "MeetingDate", "Ticker", "Issuer", "BallotNumber", "Proposal",
            "Proponent", "MgmtRec", "HousePolicyRec", "Status", "TriggeredRules", "SRD2_Markers",
        ])
        for m in meetings:
            for r in m["resolutions"]:
                rec = r.get("recommendation") or {}
                sv = r.get("split_voting") or {}
                writer.writerow([
                    m["fiscal_year"], m["meeting_date"], m["ticker"], m["issuer_name"],
                    r["ballot_number"], r["title"], r["proponent"], r["management_rec"],
                    rec.get("final_direction", ""), rec.get("status", ""),
                    ";".join(rec.get("triggered_rule_ids", [])),
                    ";".join(sv.get("srd2_markers", [])),
                ])
    return buf.getvalue()


def export_srd2_json(meetings: list[dict]) -> str:
    """Export EU SRD II significant vote disclosure JSON."""
    sig_votes = []
    for m in meetings:
        for r in m["resolutions"]:
            sv = r.get("split_voting") or {}
            if not sv.get("is_significant_srd2"):
                continue
            rec = r.get("recommendation") or {}
            sig_votes.append({
                "issuer": m["issuer_name"],
                "ticker": m["ticker"],
                "meeting_date": m["meeting_date"],
                "ballot_number": r["ballot_number"],
                "proposal": r["title"],
                "management_rec": r["management_rec"],
                "recommended_vote": rec.get("final_direction"),
                "srd2_markers": sv.get("srd2_markers", []),
                "rationale": rec.get("rationale", ""),
                "execution_mode": "RECOMMENDATION_ONLY",
            })
    return json.dumps({"framework": "EU_SRD_II", "significant_votes": sig_votes}, indent=2)


def export_stewardship_markdown(meetings: list[dict]) -> str:
    """Export UK Stewardship Code / client stewardship markdown summary."""
    lines = [
        "# StewardOS ProxyBeacon — Stewardship Voting Recommendations Report",
        "",
        "> Mode: **Recommendation Only** (no external vote execution).",
        "",
        "| FY | Issuer | Ballot | Proposal | Mgmt | House Rec | SRD II |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for m in meetings:
        for r in m["resolutions"]:
            rec = r.get("recommendation") or {}
            sv = r.get("split_voting") or {}
            markers = ", ".join(sv.get("srd2_markers", [])) or "—"
            lines.append(
                f"| FY{m['fiscal_year']} | {m['ticker']} | #{r['ballot_number']} | "
                f"{r['title'][:55]} | {r['management_rec']} | "
                f"**{rec.get('final_direction', '')}** | {markers} |"
            )
    return "\n".join(lines) + "\n"
