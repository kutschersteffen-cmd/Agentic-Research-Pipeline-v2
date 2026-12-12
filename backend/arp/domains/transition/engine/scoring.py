"""Deterministic Barrier Overlay Cap, Flag Penalty, Walk/Talk fallback, and Rating Band mapping.

Implements the exact spec formulas in §4A of `2026-12-12-transition-pipeline-v2.md`.
"""

from __future__ import annotations

from typing import Any, Literal

from arp.domains.transition.engine.models import (
    IntegratedAssessmentResult,
    OverallScoreSummary,
    ScoringConfig,
)
from arp.domains.transition.scorecard.definition import SCALES, CustomScale


def walk_talk_binary_score(
    indicator_values: dict[str, Any],
    indicator_kinds: dict[str, str],
    *,
    walk_pct: float | None = None,
    talk_pct: float | None = None,
) -> tuple[float, float | None, float | None]:
    """Compute the 64-indicator Walk/Talk binary fallback score (walk weight 2.0, talk weight 1.0, Yes=1, No=0).

    Returns `(score_0_100, walk_pct, talk_pct)`.
    """
    walk_yes = walk_total = talk_yes = talk_total = 0
    for ind_id, kind in indicator_kinds.items():
        val = indicator_values.get(ind_id)
        if not isinstance(val, bool):
            continue
        if kind == "walk":
            walk_total += 1
            if val:
                walk_yes += 1
        elif kind == "talk":
            talk_total += 1
            if val:
                talk_yes += 1

    if walk_total + talk_total > 0:
        weighted_num = 2.0 * walk_yes + 1.0 * talk_yes
        weighted_den = 2.0 * walk_total + 1.0 * talk_total
        score = round((weighted_num / weighted_den) * 100.0, 1)
        w_pct = round((walk_yes / walk_total) * 100.0, 1) if walk_total else walk_pct
        t_pct = round((talk_yes / talk_total) * 100.0, 1) if talk_total else talk_pct
        return score, w_pct, t_pct

    if walk_pct is not None or talk_pct is not None:
        num = (2.0 * walk_pct if walk_pct is not None else 0.0) + (1.0 * talk_pct if talk_pct is not None else 0.0)
        den = (2.0 if walk_pct is not None else 0.0) + (1.0 if talk_pct is not None else 0.0)
        return round(max(0.0, min(100.0, num / den)), 1), walk_pct, talk_pct

    return 0.0, walk_pct, talk_pct


def map_score_to_band(score: float, scale: CustomScale | None = None) -> tuple[str, str]:
    """Map a 0-100 score onto `(letter_rating, stewardiq_grade)` using `scale` or default `7_band`."""
    active_scale = scale or SCALES["7_band"]
    ordered = sorted(
        active_scale.bands,
        key=lambda b: (b.min is None, -(b.min if b.min is not None else -1.0)),
    )
    for band in ordered:
        if band.min is None or score >= band.min:
            return band.letter, band.stewardiq_grade
    last = ordered[-1]
    return last.letter, last.stewardiq_grade


def count_distinct_mapped_barriers(result: IntegratedAssessmentResult) -> tuple[int, int, int]:
    """Count distinct `(indicator_code, region)` cells rated `L`, `M`, `H` across mapped levers."""
    distinct: dict[tuple[str, str], str] = {}
    for lever in result.lever_assessments:
        for link in lever.matched_barriers:
            distinct[(link.indicator_code, link.region)] = link.rating
    l_count = sum(1 for r in distinct.values() if r == "L")
    m_count = sum(1 for r in distinct.values() if r == "M")
    h_count = sum(1 for r in distinct.values() if r == "H")
    return l_count, m_count, h_count


def compute_overall_score(
    result: IntegratedAssessmentResult,
    config: ScoringConfig,
    *,
    raw_score_override: float | None = None,
    scoring_mode: Literal["plan_credibility", "walk_talk_fallback"] = "plan_credibility",
    extra_critical_count: int = 0,
    extra_warning_count: int = 0,
    scale: CustomScale | None = None,
    provisional: bool = False,
) -> OverallScoreSummary:
    """Apply deterministic flag penalties and Barrier Overlay Cap to produce OverallScoreSummary."""
    raw_score = round(
        max(0.0, min(100.0, raw_score_override if raw_score_override is not None else result.plan_assessment.raw_score)),
        1,
    )
    findings = result.plan_assessment.findings
    critical_count = sum(1 for f in findings if f.severity == "CRITICAL") + extra_critical_count
    warning_count = sum(1 for f in findings if f.severity == "WARNING") + extra_warning_count

    flag_penalty = round(
        min(
            config.max_flag_penalty,
            critical_count * config.critical_flag_penalty + warning_count * config.warning_flag_penalty,
        ),
        1,
    )
    post_penalty_score = round(max(0.0, raw_score - flag_penalty), 1)

    l_count, m_count, h_count = count_distinct_mapped_barriers(result)
    low_exp = result.impact_exposed_to_low_barriers_pct
    cap_cfg = config.barrier_overlay_cap

    if cap_cfg.enabled:
        if l_count >= cap_cfg.severe_l_count_threshold or low_exp >= cap_cfg.severe_low_exposure_pct:
            barrier_cap: float | None = cap_cfg.severe_cap
            cap_reason = "Severe barrier exposure"
        elif l_count >= cap_cfg.moderate_l_count_threshold or (m_count > h_count and m_count >= 2):
            barrier_cap = cap_cfg.moderate_cap
            cap_reason = "Moderate barrier exposure"
        else:
            barrier_cap = cap_cfg.low_cap
            cap_reason = "Supportive barrier environment"
        final_score = round(min(post_penalty_score, barrier_cap), 1)
        capped_by_barriers = post_penalty_score > barrier_cap
    else:
        barrier_cap = None
        cap_reason = "Barrier overlay cap disabled"
        final_score = round(post_penalty_score, 1)
        capped_by_barriers = False

    letter_rating, stewardiq_grade = map_score_to_band(final_score, scale)
    return OverallScoreSummary(
        raw_score=raw_score,
        flag_penalty=flag_penalty,
        post_penalty_score=post_penalty_score,
        barrier_cap=barrier_cap,
        final_score=final_score,
        capped_by_barriers=capped_by_barriers,
        barrier_cap_reason=cap_reason,
        letter_rating=letter_rating,
        stewardiq_grade=stewardiq_grade,
        maturity_tier=result.plan_assessment.maturity_tier,
        feasibility_score=result.overall_feasibility_score,
        feasibility_tier=result.feasibility_tier,
        binding_pillar=result.binding_pillar.value if result.binding_pillar else None,
        conclusion_label=result.conclusion_label,
        conclusion_summary=result.conclusion_summary,
        recommended_actions=list(result.recommended_actions),
        provisional=provisional,
        scoring_mode=scoring_mode,
        critical_count=critical_count,
        warning_count=warning_count,
        l_barrier_count=l_count,
        m_barrier_count=m_count,
        h_barrier_count=h_count,
        low_barrier_exposure_pct=low_exp,
    )
