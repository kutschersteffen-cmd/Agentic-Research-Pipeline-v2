"""Pure deterministic Plan Credibility Engine (topic-agnostic).

Evaluates any AssessmentPlan against its declarative TopicPack using:
1. Sector applicability rules
2. Cross-field mathematical & credibility consistency checks
3. Graduated 5-dimension scoring (no binary 0/100 cliffs)
4. Maturity-tier gating caps (GATE_01, GATE_02, GOV_01)
"""

from __future__ import annotations

from arp.domains.transition.engine.models import (
    AssessmentFinding,
    AssessmentPlan,
    Controllability,
    DimensionScore,
    PlanAssessmentResult,
    QuantifiedTarget,
    TopicPack,
)


def _primary_targets(plan: AssessmentPlan, pack: TopicPack) -> list[QuantifiedTarget]:
    allowed = {pack.primary_scope, *pack.split_primary_scopes}
    return [t for t in plan.targets if t.scope in allowed]


def _baseline_primary(plan: AssessmentPlan, pack: TopicPack) -> float:
    bm = plan.entity.baseline_metrics
    if pack.primary_scope in bm:
        return bm[pack.primary_scope]
    return sum(bm.get(s, 0.0) for s in pack.split_primary_scopes)


def _is_gross_near_term(target: QuantifiedTarget, reporting_year: int, pack: TopicPack) -> bool:
    horizon = target.target_year - reporting_year
    th = pack.thresholds
    return (
        th.near_term_min_years <= horizon <= th.near_term_max_years
        and not target.uses_external_credits
        and target.improvement_pct > 0
    )


def _to_eur(amount: float, currency: str, pack: TopicPack) -> tuple[float | None, bool]:
    rate = pack.fx_to_eur.get(currency.upper())
    if rate is None:
        return None, False
    return amount * rate, True


def check_sector_requirements(plan: AssessmentPlan, pack: TopicPack) -> list[AssessmentFinding]:
    """Evaluate declarative sector applicability rules from the active TopicPack."""
    findings: list[AssessmentFinding] = []
    for rule in pack.sector_requirements:
        if plan.entity.sector != rule.sector:
            continue
        matched = any(
            t.scope == rule.required_scope and rule.required_sub_category in t.sub_categories
            for t in plan.targets
        )
        if not matched:
            findings.append(
                AssessmentFinding(
                    rule_id=rule.rule_id,
                    severity=rule.severity,
                    dimension="ambition",
                    message=rule.message,
                )
            )
    return findings


def _check_abatement_coverage(
    plan: AssessmentPlan, pack: TopicPack, baseline: float
) -> tuple[list[AssessmentFinding], float]:
    findings: list[AssessmentFinding] = []
    ratios: list[float] = []
    for target in _primary_targets(plan, pack):
        target_base = plan.entity.baseline_metrics.get(target.scope, baseline)
        required = target_base * (target.improvement_pct / 100.0)
        if required <= 0:
            continue
        quantified = sum(lv.expected_impact or 0.0 for lv in plan.levers if lv.linked_target_id == target.target_id)
        ratio = quantified / required
        ratios.append(min(1.0, ratio))
        if ratio < pack.thresholds.min_abatement_coverage_ratio:
            pct = int(pack.thresholds.min_abatement_coverage_ratio * 100)
            findings.append(
                AssessmentFinding(
                    rule_id="CON_ABATEMENT_01",
                    severity="WARNING",
                    dimension="levers",
                    message=(
                        f"Target {target.target_id} requires {required:,.0f} {pack.primary_unit} impact, "
                        f"but linked levers quantify only {quantified:,.0f} {pack.primary_unit} "
                        f"({ratio * 100:.0f}%, below {pct}% threshold)."
                    ),
                )
            )
    avg_ratio = sum(ratios) / len(ratios) if ratios else 0.0
    return findings, avg_ratio


def _check_financial_alignment(
    plan: AssessmentPlan, pack: TopicPack
) -> tuple[list[AssessmentFinding], float, float]:
    findings: list[AssessmentFinding] = []
    aligned_eur = 0.0
    misaligned_eur = 0.0
    bad_currencies: set[str] = set()

    for res in plan.resources:
        if res.spend_type != "CapEx":
            continue
        val, ok = _to_eur(res.amount, res.currency, pack)
        if not ok or val is None:
            bad_currencies.add(res.currency)
            continue
        if res.is_misaligned:
            misaligned_eur += val
        else:
            aligned_eur += val

    if bad_currencies:
        findings.append(
            AssessmentFinding(
                rule_id="CON_CURRENCY_01",
                severity="WARNING",
                dimension="resources",
                message=f"Unrecognized currencies excluded from CapEx math: {', '.join(sorted(bad_currencies))}.",
            )
        )
    if plan.levers and aligned_eur == 0.0:
        findings.append(
            AssessmentFinding(
                rule_id="CON_FIN_01",
                severity="WARNING",
                dimension="resources",
                message=f"Action levers are disclosed, but zero {pack.aligned_spend_label} is allocated.",
            )
        )
    if misaligned_eur > aligned_eur and misaligned_eur > 0.0:
        severity = "CRITICAL" if plan.entity.sector in pack.thresholds.critical_misaligned_sectors else "WARNING"
        findings.append(
            AssessmentFinding(
                rule_id="CON_CAPEX_02",
                severity=severity,
                dimension="resources",
                message=(
                    f"{pack.misaligned_spend_label} ({misaligned_eur:,.0f} EUR eq.) exceeds "
                    f"{pack.aligned_spend_label} ({aligned_eur:,.0f} EUR eq.)."
                ),
            )
        )
    return findings, aligned_eur, misaligned_eur


def _check_locked_in_exposure(
    plan: AssessmentPlan, pack: TopicPack, baseline: float
) -> list[AssessmentFinding]:
    primary_targets = _primary_targets(plan, pack)
    if not primary_targets or baseline <= 0:
        return []
    near_term = min(primary_targets, key=lambda t: t.target_year)
    years_left = max(1, near_term.target_year - plan.entity.reporting_year)

    latest_actual = baseline
    if plan.historical_progress:
        latest = max(plan.historical_progress, key=lambda h: h.year)
        if latest.actual_primary_metric is not None:
            latest_actual = latest.actual_primary_metric

    target_end = baseline * (1.0 - near_term.improvement_pct / 100.0)
    implied_budget = ((latest_actual + target_end) / 2.0) * years_left

    horizon_locked = 0.0
    total_locked = 0.0
    for asset in plan.legacy_exposures:
        if asset.phase_out_plan_disclosed:
            continue
        total_locked += asset.projected_locked_in_impact
        frac = min(1.0, years_left / asset.remaining_lifetime_years) if asset.remaining_lifetime_years > 0 else 1.0
        horizon_locked += asset.projected_locked_in_impact * frac

    if horizon_locked > implied_budget:
        return [
            AssessmentFinding(
                rule_id="CON_LOCKIN_01",
                severity="CRITICAL",
                dimension="ambition",
                message=(
                    f"Horizon-prorated unmitigated locked-in exposure ({horizon_locked:,.0f} {pack.primary_unit}; "
                    f"total lifetime {total_locked:,.0f}) exceeds implied cumulative target budget "
                    f"({implied_budget:,.0f} {pack.primary_unit})."
                ),
            )
        ]
    if total_locked > implied_budget:
        return [
            AssessmentFinding(
                rule_id="CON_LOCKIN_02",
                severity="WARNING",
                dimension="ambition",
                message=(
                    f"Full-lifetime unmitigated locked-in exposure ({total_locked:,.0f} {pack.primary_unit}) "
                    f"exceeds near-term cumulative budget ({implied_budget:,.0f} {pack.primary_unit}); "
                    "phase-out plan required."
                ),
            )
        ]
    return []


def _check_historical_progress(
    plan: AssessmentPlan, pack: TopicPack, baseline: float
) -> list[AssessmentFinding]:
    findings: list[AssessmentFinding] = []
    primary_targets = _primary_targets(plan, pack)
    if not (plan.historical_progress and primary_targets and baseline > 0):
        return findings
    latest = max(plan.historical_progress, key=lambda h: h.year)
    if latest.base_year_recalculated and not latest.recalculation_reason:
        findings.append(
            AssessmentFinding(
                rule_id="CON_PROG_01",
                severity="WARNING",
                dimension="delivery",
                message="Base year was recalculated without a disclosed methodological reason.",
            )
        )
    if latest.actual_primary_metric is not None:
        near_term = min(primary_targets, key=lambda t: t.target_year)
        years_left = near_term.target_year - plan.entity.reporting_year
        if years_left <= pack.thresholds.drift_check_max_years_left and latest.actual_primary_metric >= baseline:
            findings.append(
                AssessmentFinding(
                    rule_id="CON_PROG_02",
                    severity="WARNING",
                    dimension="delivery",
                    message=(
                        f"Latest actual {pack.primary_scope} ({latest.actual_primary_metric:,.0f} {pack.primary_unit}) "
                        f"is flat or above baseline ({baseline:,.0f}) with {years_left} years left."
                    ),
                )
            )
    return findings


def _check_dependencies_and_credits(plan: AssessmentPlan, pack: TopicPack) -> list[AssessmentFinding]:
    findings: list[AssessmentFinding] = []
    unmitigated_low_ctrl = sum(
        d.affected_impact_share_pct
        for d in plan.dependencies
        if d.controllability == Controllability.LOW and not d.mitigation_if_delayed
    )
    if unmitigated_low_ctrl > pack.thresholds.max_unmitigated_low_ctrl_dep_pct:
        findings.append(
            AssessmentFinding(
                rule_id="DEP_01",
                severity="WARNING",
                dimension="levers",
                message=(
                    f"{unmitigated_low_ctrl:.1f}% of planned impact relies on low-controllability external "
                    "dependencies without a disclosed mitigation plan."
                ),
            )
        )
    if any(c.used_for_gross_target and c.credit_type == "offset" for c in plan.external_credits):
        findings.append(
            AssessmentFinding(
                rule_id="CON_CREDIT_01",
                severity="CRITICAL",
                dimension="ambition",
                message="External offsets are counted toward gross reduction/improvement targets.",
            )
        )
    if any(
        c.credit_type == "removal_or_restoration" and c.permanence_years is not None and c.permanence_years < 50
        for c in plan.external_credits
    ):
        findings.append(
            AssessmentFinding(
                rule_id="CON_CREDIT_02",
                severity="WARNING",
                dimension="ambition",
                message="Disclosed removals/restoration credits have permanence below 50 years.",
            )
        )
    return findings


def _score_ambition(plan: AssessmentPlan, pack: TopicPack) -> tuple[DimensionScore, bool]:
    w = pack.weights
    primary_targets = _primary_targets(plan, pack)
    has_near_term = any(_is_gross_near_term(t, plan.entity.reporting_year, pack) for t in primary_targets)
    has_validated = any(t.third_party_validated and not t.uses_external_credits for t in plan.targets)
    has_value_chain = any(t.scope == pack.value_chain_scope and not t.uses_external_credits for t in plan.targets)
    frac = (
        (w.ambition_near_term_share if has_near_term else 0.0)
        + (w.ambition_validated_share if has_validated else 0.0)
        + (w.ambition_value_chain_share if has_value_chain else 0.0)
    )
    note = "Gross near-term target verified" if has_near_term else "Missing gross near-term primary target"
    return DimensionScore(dimension="ambition", score=round(w.ambition * min(1.0, frac), 1), max_score=w.ambition, rationale=note), has_near_term


def _score_levers(plan: AssessmentPlan, pack: TopicPack, coverage_ratio: float) -> DimensionScore:
    w = pack.weights
    implemented_share = sum(1 for lv in plan.levers if lv.status == "implemented") / len(plan.levers) if plan.levers else 0.0
    frac = w.levers_coverage_share * coverage_ratio + w.levers_implemented_share * implemented_share
    note = f"{coverage_ratio * 100:.0f}% target coverage; {implemented_share * 100:.0f}% levers implemented"
    return DimensionScore(dimension="levers", score=round(w.levers * min(1.0, frac), 1), max_score=w.levers, rationale=note)


def _score_resources(plan: AssessmentPlan, pack: TopicPack, aligned_eur: float, misaligned_eur: float) -> DimensionScore:
    w = pack.weights
    total = aligned_eur + misaligned_eur
    if total > 0 and aligned_eur > 0:
        capex_ratio = aligned_eur / total
        has_tax = any(r.taxonomy_aligned for r in plan.resources if not r.is_misaligned)
        frac = min(1.0, w.resources_aligned_share * capex_ratio + (w.resources_taxonomy_bonus if has_tax else 0.0))
        note = f"{capex_ratio * 100:.0f}% aligned CapEx ({aligned_eur:,.0f} EUR eq.)"
    else:
        frac = 0.0
        note = f"No quantified {pack.aligned_spend_label}"
    return DimensionScore(dimension="resources", score=round(w.resources * frac, 1), max_score=w.resources, rationale=note)


def _score_governance(plan: AssessmentPlan, pack: TopicPack) -> tuple[DimensionScore, bool]:
    w = pack.weights
    gov = plan.governance
    has_strong_gov = bool(
        gov
        and gov.board_oversight
        and gov.plan_approved_by_board
        and gov.exec_remuneration_linked_pct >= pack.thresholds.min_exec_remuneration_pct
    )
    frac = 0.0
    if gov:
        frac += w.governance_oversight_share if gov.board_oversight else 0.0
        frac += w.governance_approval_share if gov.plan_approved_by_board else 0.0
        rem_ratio = min(1.0, gov.exec_remuneration_linked_pct / max(1.0, pack.thresholds.min_exec_remuneration_pct))
        frac += w.governance_remuneration_share * rem_ratio
    note = (
        f"Board approved + {gov.exec_remuneration_linked_pct:.0f}% exec pay linked"
        if has_strong_gov and gov
        else "Incomplete board approval or remuneration link"
    )
    return DimensionScore(dimension="governance", score=round(w.governance * min(1.0, frac), 1), max_score=w.governance, rationale=note), has_strong_gov


def _score_delivery(plan: AssessmentPlan, pack: TopicPack, baseline: float) -> DimensionScore:
    w = pack.weights
    frac = 0.0
    note = "No historical progress disclosed"
    if plan.historical_progress and baseline > 0:
        latest = max(plan.historical_progress, key=lambda h: h.year)
        if latest.actual_primary_metric is not None:
            if latest.actual_primary_metric < baseline:
                frac = 1.0 if not (latest.base_year_recalculated and not latest.recalculation_reason) else 0.5
                note = f"Tracking below baseline ({latest.actual_primary_metric:,.0f} vs {baseline:,.0f})"
            else:
                frac = 0.25
                note = f"Flat/rising vs baseline ({latest.actual_primary_metric:,.0f} vs {baseline:,.0f})"
    return DimensionScore(dimension="delivery", score=round(w.delivery * frac, 1), max_score=w.delivery, rationale=note)


def _apply_maturity_gates(
    raw_score: float,
    has_near_term: bool,
    has_strong_gov: bool,
    findings: list[AssessmentFinding],
    pack: TopicPack,
) -> tuple[str, bool]:
    th = pack.thresholds
    if raw_score >= th.advanced_min_score:
        tier = "Advanced"
    elif raw_score >= th.intermediate_min_score:
        tier = "Intermediate"
    else:
        tier = "Basic"

    capped = False
    critical_count = sum(1 for f in findings if f.severity == "CRITICAL")
    if th.enable_gate_near_term_basic and not has_near_term and tier != "Basic":
        tier, capped = "Basic", True
        findings.append(
            AssessmentFinding(
                rule_id="GATE_01",
                severity="CRITICAL",
                dimension="gating",
                message="Maturity tier capped at 'Basic': missing gross near-term primary target.",
            )
        )
    elif th.enable_gate_critical_cap and critical_count > 0 and tier == "Advanced":
        tier, capped = "Intermediate", True
        findings.append(
            AssessmentFinding(
                rule_id="GATE_02",
                severity="CRITICAL",
                dimension="gating",
                message="Maturity tier capped at 'Intermediate' due to unresolved CRITICAL findings.",
            )
        )
    elif th.enable_gate_governance_cap and not has_strong_gov and tier == "Advanced":
        tier, capped = "Intermediate", True
        findings.append(
            AssessmentFinding(
                rule_id="GOV_01",
                severity="WARNING",
                dimension="gating",
                message="Maturity tier capped at 'Intermediate': requires board oversight, board approval, and linked executive remuneration.",
            )
        )
    return tier, capped


def assess_plan(plan: AssessmentPlan, pack: TopicPack) -> PlanAssessmentResult:
    """Run all deterministic rules, graduated 5-dimension scoring, and maturity-tier gating."""
    baseline = _baseline_primary(plan, pack)
    findings = check_sector_requirements(plan, pack)
    ab_findings, coverage_ratio = _check_abatement_coverage(plan, pack, baseline)
    fin_findings, aligned_eur, misaligned_eur = _check_financial_alignment(plan, pack)
    findings.extend(
        ab_findings
        + fin_findings
        + _check_locked_in_exposure(plan, pack, baseline)
        + _check_historical_progress(plan, pack, baseline)
        + _check_dependencies_and_credits(plan, pack)
    )

    amb_dim, has_near_term = _score_ambition(plan, pack)
    lev_dim = _score_levers(plan, pack, coverage_ratio)
    res_dim = _score_resources(plan, pack, aligned_eur, misaligned_eur)
    gov_dim, has_strong_gov = _score_governance(plan, pack)
    del_dim = _score_delivery(plan, pack, baseline)
    dims = [amb_dim, lev_dim, res_dim, gov_dim, del_dim]

    weight_sum = sum(d.max_score for d in dims)
    raw_score = round((sum(d.score for d in dims) / weight_sum) * 100.0, 1) if weight_sum > 0 else 0.0
    tier, capped = _apply_maturity_gates(raw_score, has_near_term, has_strong_gov, findings, pack)

    total_capex = aligned_eur + misaligned_eur
    return PlanAssessmentResult(
        topic_id=pack.topic_id,
        entity_id=plan.entity.entity_id,
        entity_name=plan.entity.name,
        sector=plan.entity.sector,
        raw_score=raw_score,
        maturity_tier=tier,  # type: ignore[arg-type]
        capped_by_gating=capped,
        dimension_scores=dims,
        findings=findings,
        metrics_summary={
            "baseline_primary": baseline,
            "abatement_coverage_pct": round(coverage_ratio * 100, 1),
            "aligned_capex_eur": round(aligned_eur, 2),
            "misaligned_capex_eur": round(misaligned_eur, 2),
            "aligned_capex_share_pct": round((aligned_eur / total_capex) * 100, 1) if total_capex > 0 else 0.0,
            "critical_findings": sum(1 for f in findings if f.severity == "CRITICAL"),
            "warning_findings": sum(1 for f in findings if f.severity == "WARNING"),
        },
    )
