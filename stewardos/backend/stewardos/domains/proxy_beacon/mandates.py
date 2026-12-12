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


DEFAULT_CLIENT_MANDATES: tuple[ClientMandate, ...] = (
    ClientMandate(
        mandate_id="GLOBAL_CORE_EQ",
        name="Global Core Equity Fund",
        policy_name="House Stewardship 2026 (Standard)",
        aum_share_pct=45,
        thresholds=PolicyThresholds(),
    ),
    ClientMandate(
        mandate_id="US_500_INDEX",
        name="US Equity 500 Index",
        policy_name="US Americas 2026 (Form N-PX Baseline)",
        aum_share_pct=30,
        thresholds=PolicyThresholds(
            max_director_boards=5,
            max_ceo_pay_ratio=3.5,
            min_transition_plan_score=30.0,
        ),
    ),
    ClientMandate(
        mandate_id="NORDIC_CLIMATE",
        name="Nordic Pension Climate Alpha",
        policy_name="Climate & Net-Zero Stewardship (Strict)",
        aum_share_pct=15,
        thresholds=PolicyThresholds(
            max_director_boards=3,
            min_board_independence_pct=65.0,
            max_ceo_pay_ratio=2.0,
            min_transition_plan_score=65.0,
        ),
    ),
    ClientMandate(
        mandate_id="INST_BETA_MGMT",
        name="Institutional Mandate Beta",
        policy_name="Management-Aligned Baseline",
        aum_share_pct=10,
        thresholds=PolicyThresholds(
            max_director_boards=6,
            min_board_independence_pct=33.0,
            max_ceo_pay_ratio=5.0,
            min_transition_plan_score=0.0,
        ),
    ),
)


def compute_split_voting(
    pin: PolicyInput,
    management_rec: str,
    mandates: tuple[ClientMandate, ...] = DEFAULT_CLIENT_MANDATES,
) -> dict:
    """Evaluate a resolution across all client mandates to detect SPLIT and SRD II SIG markers."""
    allocations: list[dict] = []
    for_pct = 0
    against_pct = 0
    refer_pct = 0
    directions_seen: set[str] = set()

    for m in mandates:
        m_in = PolicyInput(
            category=pin.category,
            proponent=pin.proponent,
            facts=pin.facts,
            stalled_engagement_days=pin.stalled_engagement_days,
            engagement_escalation_triggered=pin.engagement_escalation_triggered,
            thresholds=m.thresholds,
        )
        dec = evaluate_house_policy(m_in)
        d = dec.recommended_direction.value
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
