"""Deterministic target company selection & prioritization engine."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SelectionCandidate:
    issuer_id: str
    issuer_name: str
    ticker: str
    sector: str
    consolidated_aum_usd: float
    carbon_intensity: float
    transition_plan_score: float
    contentious_resolutions_count: int
    has_active_engagement: bool


@dataclass(frozen=True)
class RankedTarget:
    issuer_id: str
    issuer_name: str
    ticker: str
    sector: str
    consolidated_aum_usd: float
    priority_score: float
    recommended_tier: str
    drivers: tuple[str, ...]
    has_active_engagement: bool


def score_engagement_targets(candidates: list[SelectionCandidate]) -> list[RankedTarget]:
    """Deterministic multi-factor prioritization (0..100 score):
    - 35% Consolidated AUM materiality (normalized vs max AUM)
    - 25% Carbon intensity materiality (capped at 600 tCO2e/$M)
    - 25% Transition plan gap (100 - transition_plan_score)
    - 15% Upcoming contentious proxy governance flags
    """
    if not candidates:
        return []
    max_aum = max((c.consolidated_aum_usd for c in candidates), default=1.0) or 1.0

    ranked: list[RankedTarget] = []
    for c in candidates:
        aum_norm = min(1.0, c.consolidated_aum_usd / max_aum)
        waci_norm = min(1.0, max(0.0, c.carbon_intensity) / 600.0)
        tp_gap_norm = min(1.0, max(0.0, 100.0 - c.transition_plan_score) / 100.0)
        gov_norm = min(1.0, c.contentious_resolutions_count / 3.0)

        score = round(
            (0.35 * aum_norm + 0.25 * waci_norm + 0.25 * tp_gap_norm + 0.15 * gov_norm) * 100.0,
            2,
        )

        drivers: list[str] = []
        if aum_norm >= 0.5:
            drivers.append(f"High consolidated AUM (${c.consolidated_aum_usd / 1e6:.1f}M)")
        if c.carbon_intensity >= 200:
            drivers.append(f"Elevated carbon intensity ({c.carbon_intensity:.0f} tCO2e/$M)")
        if c.transition_plan_score < 50:
            drivers.append(f"Transition plan gap (score {c.transition_plan_score:.0f}/100)")
        if c.contentious_resolutions_count > 0:
            drivers.append(f"{c.contentious_resolutions_count} contentious proxy item(s)")
        if not drivers:
            drivers.append("Baseline portfolio stewardship monitoring")

        tier = "TIER_1" if score >= 60 else ("TIER_2" if score >= 38 else "TIER_3")
        ranked.append(
            RankedTarget(
                issuer_id=c.issuer_id,
                issuer_name=c.issuer_name,
                ticker=c.ticker,
                sector=c.sector,
                consolidated_aum_usd=round(c.consolidated_aum_usd, 2),
                priority_score=score,
                recommended_tier=tier,
                drivers=tuple(drivers),
                has_active_engagement=c.has_active_engagement,
            )
        )

    ranked.sort(key=lambda r: (r.priority_score, r.consolidated_aum_usd), reverse=True)
    return ranked
