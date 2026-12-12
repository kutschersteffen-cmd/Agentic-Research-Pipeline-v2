"""Pure deterministic Lever-to-Barrier Mapping & Feasibility Synthesis Engine.

Connects a company's disclosed ActionLevers and DependencyAssumptions against
the 4-pillar Barrier Matrix (Regulation, Technology, Demand, Economics).
"""

from __future__ import annotations

from arp.domains.transition.engine.barrier_engine import evaluate_barrier_matrix
from arp.domains.transition.engine.models import (
    ActionLever,
    AssessmentPlan,
    AssumptionRealityGap,
    BarrierCellResult,
    BarrierIndicatorSpec,
    BarrierPillar,
    BarrierRating,
    FeasibilityScoringConfig,
    IntegratedAssessmentResult,
    LeverBarrierLink,
    LeverFeasibilityResult,
    PlanAssessmentResult,
    TopicPack,
)
from arp.domains.transition.engine.plan_engine import assess_plan

ALL_PILLARS: tuple[BarrierPillar, ...] = (
    BarrierPillar.REGULATION,
    BarrierPillar.TECHNOLOGY,
    BarrierPillar.DEMAND,
    BarrierPillar.ECONOMICS,
)

_SECTOR_ALIASES: dict[str, str] = {
    "power": "power_and_utilities",
    "power & utilities": "power_and_utilities",
    "power and utilities": "power_and_utilities",
    "utilities": "power_and_utilities",
    "electric utilities": "power_and_utilities",
    "steel": "steel",
    "iron & steel": "steel",
    "iron and steel": "steel",
    "cement": "cement",
    "building materials": "cement",
    "construction materials": "cement",
    "chemicals": "chemicals",
    "industrial gases": "chemicals",
    "petrochemicals": "chemicals",
    "oil & gas": "oil_and_gas",
    "oil and gas": "oil_and_gas",
    "energy": "oil_and_gas",
    "financials": "financial_services",
    "financial services": "financial_services",
    "banks": "financial_services",
    "manufacturing": "power_and_utilities",
    "industrials": "power_and_utilities",
    "automobiles": "power_and_utilities",
    "aviation": "oil_and_gas",
    "shipping": "oil_and_gas",
}


def normalize_sector_for_pack(sector: str | None, pack: TopicPack) -> str:
    """Map human-readable ARPv2 sector names to the pack's barrier indicator sector key."""
    if not sector:
        fallback = pack.barrier_indicators[0].sector if pack.barrier_indicators else "power_and_utilities"
        from arp.platform.signals import emit_signal

        emit_signal(
            stage="domain",
            signal_type="sector_fallback_used",
            severity="warn",
            field_key="sector:missing",
            payload={"input_sector": None, "fallback_sector": fallback, "pack_id": pack.topic_id},
        )
        return fallback
    s_clean = sector.strip().lower()
    pack_sectors = {ind.sector for ind in pack.barrier_indicators}
    if s_clean in pack_sectors:
        return s_clean
    mapped = _SECTOR_ALIASES.get(s_clean)
    if mapped and mapped in pack_sectors:
        return mapped
    from arp.platform.signals import emit_signal

    emit_signal(
        stage="domain",
        signal_type="sector_fallback_used",
        severity="warn",
        field_key=f"sector:{s_clean}",
        payload={"input_sector": sector, "fallback_sector": s_clean, "pack_id": pack.topic_id},
    )
    return s_clean


def _rating_map(cfg: FeasibilityScoringConfig) -> dict[str, float]:
    return {"H": cfg.rating_score_h, "M": cfg.rating_score_m, "L": cfg.rating_score_l}


def _score_to_rating(score: float | None, cfg: FeasibilityScoringConfig) -> BarrierRating:
    if score is None:
        return "not_rated"
    if score >= cfg.binding_pillar_cutoff:
        return "H"
    if score >= (cfg.rating_score_m + cfg.rating_score_l) / 2.0:
        return "M"
    return "L"


def _score_to_band(score: float | None, cfg: FeasibilityScoringConfig) -> str:
    if score is None:
        return "Unmapped"
    if score >= cfg.high_feasibility_min:
        return "High"
    if score >= cfg.moderate_feasibility_min:
        return "Moderate"
    if score >= cfg.moderate_feasibility_min * 0.65:
        return "Constrained"
    return "Low"


def _lever_readiness_multiplier(
    lever: ActionLever, plan: AssessmentPlan, cfg: FeasibilityScoringConfig
) -> tuple[float, list[str]]:
    notes: list[str] = []
    has_funding = any(
        r.linked_lever_id == lever.lever_id and not r.is_misaligned and r.amount > 0
        for r in plan.resources
    )
    has_impact = lever.expected_impact is not None and lever.expected_impact > 0
    if lever.status == "implemented":
        return cfg.readiness_implemented, notes
    if lever.status == "piloting":
        if not has_funding:
            notes.append("Piloting lever has no linked transition CapEx allocation.")
        return (cfg.readiness_piloting_funded if has_funding else cfg.readiness_piloting_unfunded), notes
    if lever.status == "planned":
        if has_funding and has_impact:
            return cfg.readiness_planned_funded, notes
        if not has_funding:
            notes.append("Planned lever lacks dedicated CapEx funding.")
        if not has_impact:
            notes.append("Planned lever lacks quantified expected impact.")
        return cfg.readiness_planned_unfunded, notes
    notes.append("Unverified lever status reduces execution confidence.")
    return cfg.readiness_unverified, notes


def _weighted_pillar_mean(scored_pillars: dict[BarrierPillar, float], cfg: FeasibilityScoringConfig) -> float:
    num = sum(sc * cfg.pillar_weights.get(p, 25.0) for p, sc in scored_pillars.items())
    den = sum(cfg.pillar_weights.get(p, 25.0) for p in scored_pillars)
    return (num / den) if den > 0 else (sum(scored_pillars.values()) / len(scored_pillars))


def _matching_indicator_specs(
    lever: ActionLever, plan: AssessmentPlan, pack: TopicPack
) -> list[BarrierIndicatorSpec]:
    direct = [
        ind
        for ind in pack.barrier_indicators
        if lever.action_type in ind.action_types or (lever.criterion_code and ind.code == lever.criterion_code)
    ]
    if direct:
        return direct
    if lever.action_type in ("generic", "other"):
        norm_sector = normalize_sector_for_pack(plan.entity.sector, pack)
        sector_specs = [ind for ind in pack.barrier_indicators if ind.sector == norm_sector]
        if sector_specs:
            return sector_specs
        if pack.barrier_indicators:
            first_sector = pack.barrier_indicators[0].sector
            return [ind for ind in pack.barrier_indicators if ind.sector == first_sector]
    return []


def _material_regions_and_weights(
    regions: list[str],
    entity_weights: dict[str, float],
    materiality_threshold: float,
) -> tuple[list[str], dict[str, float]]:
    """Filter immaterial regions (< threshold) when revenue/asset weights are supplied."""
    if not entity_weights:
        if len(regions) > 1:
            from arp.platform.signals import emit_signal

            emit_signal(
                stage="domain",
                signal_type="unweighted_region_fallback",
                severity="info",
                field_key="region_weights",
                payload={"regions": regions},
            )
        return regions, {r: 1.0 for r in regions}
    positive = {r: float(entity_weights[r]) for r in regions if entity_weights.get(r, 0.0) > 0}
    total = sum(positive.values())
    if total <= 0:
        return regions, {r: 1.0 for r in regions}
    norm = {r: w / total for r, w in positive.items()}
    kept = [r for r in regions if norm.get(r, 0.0) >= materiality_threshold]
    if not kept:
        kept = [max(norm, key=norm.__getitem__)]
    return kept, {r: norm[r] for r in kept}


def _collect_lever_links(
    specs: list[BarrierIndicatorSpec],
    regions: list[str],
    cell_index: dict[tuple[str, str], BarrierCellResult],
    rmap: dict[str, float],
    region_weights: dict[str, float] | None = None,
) -> tuple[list[LeverBarrierLink], dict[BarrierPillar, list[tuple[float, float]]]]:
    links: list[LeverBarrierLink] = []
    buckets: dict[BarrierPillar, list[tuple[float, float]]] = {p: [] for p in ALL_PILLARS}
    wmap = region_weights or {r: 1.0 for r in regions}
    for spec in specs:
        for region in regions:
            cell = cell_index.get((spec.code, region))
            if not cell:
                continue
            summary = spec.rubric_summary.get(cell.rating, "") if cell.rating in ("H", "M", "L") else cell.rating
            links.append(
                LeverBarrierLink(
                    indicator_code=cell.indicator_code,
                    indicator_name=cell.indicator_name,
                    pillar=cell.pillar,
                    region=cell.region,
                    rating=cell.rating,
                    confidence=cell.confidence,
                    is_stale=cell.is_stale,
                    summary=summary,
                )
            )
            if cell.rating in rmap:
                buckets[cell.pillar].append((rmap[cell.rating], wmap.get(region, 1.0)))
    return links, buckets


def _weighted_bucket_avg(vals: list[tuple[float, float]]) -> float | None:
    if not vals:
        return None
    w_sum = sum(w for _, w in vals)
    if w_sum <= 0:
        return None
    return round(sum(score * w for score, w in vals) / w_sum, 1)


def _map_single_lever(
    lever: ActionLever,
    plan: AssessmentPlan,
    pack: TopicPack,
    cell_index: dict[tuple[str, str], BarrierCellResult],
    total_quantified_impact: float,
) -> LeverFeasibilityResult:
    cfg = pack.feasibility_scoring
    rmap = _rating_map(cfg)
    raw_regions = lever.regions or plan.entity.operating_regions or pack.regions
    regions, wmap = _material_regions_and_weights(
        raw_regions,
        plan.entity.region_weights,
        cfg.region_materiality_threshold,
    )
    impact_share = (
        round(((lever.expected_impact or 0.0) / total_quantified_impact) * 100.0, 1)
        if total_quantified_impact > 0 and lever.expected_impact
        else 0.0
    )
    specs = _matching_indicator_specs(lever, plan, pack)
    links, buckets = _collect_lever_links(specs, regions, cell_index, rmap, region_weights=wmap)

    pillar_scores: dict[BarrierPillar, float | None] = {
        p: _weighted_bucket_avg(vals) for p, vals in buckets.items()
    }
    pillar_ratings: dict[BarrierPillar, BarrierRating] = {
        p: _score_to_rating(sc, cfg) for p, sc in pillar_scores.items()
    }
    scored_pillars = {p: sc for p, sc in pillar_scores.items() if sc is not None}
    readiness, notes = _lever_readiness_multiplier(lever, plan, cfg)

    if not scored_pillars:
        from arp.platform.signals import emit_signal

        emit_signal(
            stage="domain",
            signal_type="unmapped_action_lever",
            severity="warn",
            company_id=plan.entity.entity_id,
            field_key=f"action_type:{lever.action_type}",
            payload={"lever_id": lever.lever_id, "sector": plan.entity.sector, "regions": regions},
        )
        notes.append(f"No barrier indicators mapped to action_type '{lever.action_type}' in {', '.join(regions)}.")
        return LeverFeasibilityResult(
            lever_id=lever.lever_id,
            lever_name=lever.name,
            action_type=lever.action_type,
            status=lever.status,
            expected_impact=lever.expected_impact,
            impact_share_pct=impact_share,
            regions_evaluated=regions,
            pillar_scores=pillar_scores,
            pillar_ratings=pillar_ratings,
            readiness_multiplier=readiness,
            matched_barriers=links,
            notes=notes,
        )

    lowest_pillar = min(scored_pillars, key=scored_pillars.__getitem__)
    w_mean = _weighted_pillar_mean(scored_pillars, cfg)
    min_score = scored_pillars[lowest_pillar]
    binding_pillar = lowest_pillar if min_score < cfg.binding_pillar_cutoff else None
    bw = cfg.binding_pillar_weight
    env_score = round((1.0 - bw) * w_mean + bw * min_score, 1)
    effective = round(env_score * readiness, 1)
    if any(lk.is_stale for lk in links):
        notes.append("One or more mapped barrier indicators are stale and due for re-verification.")

    return LeverFeasibilityResult(
        lever_id=lever.lever_id,
        lever_name=lever.name,
        action_type=lever.action_type,
        status=lever.status,
        expected_impact=lever.expected_impact,
        impact_share_pct=impact_share,
        regions_evaluated=regions,
        pillar_scores=pillar_scores,
        pillar_ratings=pillar_ratings,
        binding_pillar=binding_pillar,
        barrier_environment_score=env_score,
        readiness_multiplier=readiness,
        effective_feasibility_score=effective,
        feasibility_band=_score_to_band(effective, cfg),  # type: ignore[arg-type]
        matched_barriers=links,
        notes=notes,
    )


def _is_lower_better(spec_levels: dict) -> bool:
    node = spec_levels.get("H", {})
    children = node.get("all") or node.get("any") or [node]
    return any(isinstance(c, dict) and c.get("op") in ("<=", "<") for c in children)


def _evaluate_gap_verdict(
    assumed: float,
    verified: float,
    tol: float,
    lower_better: bool,
    unit_label: str,
    doc_name: str,
) -> tuple[str, str]:
    if lower_better:
        if assumed < verified * (1.0 - tol):
            return "optimistic_gap", f"Plan assumes {assumed}{unit_label}, materially easier than verified {verified} ({doc_name})."
        if assumed > verified * (1.0 + tol):
            return "conservative", f"Plan assumes {assumed}, more conservative than verified {verified}."
        return "aligned", f"Plan assumption ({assumed}) aligns closely with verified barrier fact ({verified})."
    if assumed > verified * (1.0 + tol):
        return "optimistic_gap", f"Plan assumes {assumed}{unit_label}, materially above verified {verified} ({doc_name})."
    if assumed < verified * (1.0 - tol):
        return "conservative", f"Plan assumes {assumed}, more conservative than verified {verified}."
    return "aligned", f"Plan assumption ({assumed}) aligns closely with verified barrier fact ({verified})."


def compare_assumptions_to_barriers(
    plan: AssessmentPlan,
    pack: TopicPack,
    cell_index: dict[tuple[str, str], BarrierCellResult],
) -> list[AssumptionRealityGap]:
    """Compare company quantitative assumptions directly against verified Barrier facts (±15% default)."""
    tol = pack.feasibility_scoring.assumption_tolerance_pct / 100.0
    gaps: list[AssumptionRealityGap] = []
    metric_to_specs: dict[str, list[BarrierIndicatorSpec]] = {}
    for spec in pack.barrier_indicators:
        for mk in spec.assumption_metric_keys:
            metric_to_specs.setdefault(mk, []).append(spec)

    for dep in plan.dependencies:
        if not dep.metric_key or dep.assumed_value is None:
            continue
        specs = metric_to_specs.get(dep.metric_key, [])
        regions = [dep.region] if dep.region else (plan.entity.operating_regions or pack.regions)
        matched_any = False
        for spec in specs:
            lower_better = _is_lower_better(spec.levels)
            for region in regions:
                cell = cell_index.get((spec.code, region))
                if not cell or not cell.cited_facts:
                    continue
                numeric_facts = [
                    f for f in cell.cited_facts if isinstance(f.value, (int, float)) and not isinstance(f.value, bool)
                ]
                if not numeric_facts:
                    continue
                matched_any = True
                fact = numeric_facts[0]
                verified_val = float(fact.value)
                unit_txt = f" {dep.unit or fact.unit}" if (dep.unit or fact.unit) else ""
                verdict, expl = _evaluate_gap_verdict(
                    dep.assumed_value, verified_val, tol, lower_better, unit_txt, fact.document
                )
                gaps.append(
                    AssumptionRealityGap(
                        dependency_id=dep.dependency_id,
                        pillar=dep.pillar,
                        region=region,
                        metric_key=dep.metric_key,
                        assumed_value=dep.assumed_value,
                        assumed_unit=dep.unit,
                        verified_value=verified_val,
                        verified_unit=fact.unit,
                        indicator_code=spec.code,
                        gap_value=round(dep.assumed_value - verified_val, 3),
                        assessment=verdict,  # type: ignore[arg-type]
                        explanation=expl,
                    )
                )
        if not matched_any:
            gaps.append(
                AssumptionRealityGap(
                    dependency_id=dep.dependency_id,
                    pillar=dep.pillar,
                    region=dep.region or "Unspecified",
                    metric_key=dep.metric_key,
                    assumed_value=dep.assumed_value,
                    assumed_unit=dep.unit,
                    assessment="unverified",
                    explanation=f"No verified barrier fact found for metric '{dep.metric_key}' in target regions.",
                )
            )
    return gaps


def synthesize_conclusion(
    plan_res: PlanAssessmentResult,
    feasibility_tier: str,
    overall_feasibility: float | None,
    binding_pillar: BarrierPillar | None,
    low_barrier_exposure_pct: float,
    assumption_gaps: list[AssumptionRealityGap],
) -> tuple[str, str, list[str]]:
    cred = plan_res.maturity_tier
    matrix = {
        ("Advanced", "High"): "Credible & Feasible",
        ("Advanced", "Moderate"): "Credible — Execution Constrained",
        ("Advanced", "Low"): "Credible — Structural Headwinds",
        ("Intermediate", "High"): "Execution-Ready — Plan Gaps Remain",
        ("Intermediate", "Moderate"): "Developing — Dual Credibility & Barrier Risk",
        ("Intermediate", "Low"): "High Risk — Weak Plan Meets Hard Barriers",
        ("Basic", "High"): "Laggard in Supportive Environment",
        ("Basic", "Moderate"): "Early Stage — Unbacked Ambition",
        ("Basic", "Low"): "Structurally Blocked / Uncredible",
    }
    label = matrix.get((cred, feasibility_tier), f"{cred} Plan / {feasibility_tier} Feasibility")
    if binding_pillar:
        binding_text = f"Primary binding constraint: {binding_pillar.value.title()}."
    elif overall_feasibility is not None:
        binding_text = "All mapped barrier pillars (Regulation, Technology, Demand, Economics) are supportive (H)."
    else:
        binding_text = "No mapped sector-region barriers."
    feas_str = f"{overall_feasibility:.1f}/100 ({feasibility_tier})" if overall_feasibility is not None else "Unmapped"
    summary = (
        f"{plan_res.entity_name} achieves a '{cred}' plan credibility tier ({plan_res.raw_score:.1f}/100) "
        f"with {feas_str} external-and-lever execution feasibility. {binding_text} "
        f"{low_barrier_exposure_pct:.0f}% of quantified lever impact depends on at least one L-rated barrier."
    )
    recs: list[str] = []
    if plan_res.capped_by_gating:
        recs.append("Resolve gating CRITICAL findings before upgrading plan credibility tier.")
    if binding_pillar:
        recs.append(
            f"Prioritize risk mitigation and policy/offtake de-risking on the binding '{binding_pillar.value}' pillar."
        )
    optimistic = [g for g in assumption_gaps if g.assessment == "optimistic_gap"]
    if optimistic:
        metrics = ", ".join(sorted({g.metric_key for g in optimistic}))
        recs.append(f"Challenge optimistic plan assumptions against verified market reality ({metrics}).")
    if low_barrier_exposure_pct >= 40.0:
        recs.append("Require contingency levers or phase-in milestones for abatement exposed to L-rated barriers.")
    if not recs:
        recs.append("Maintain annual verification of lever delivery milestones and barrier indicator freshness.")
    return label, summary, recs


def _aggregate_feasibility(
    plan: AssessmentPlan,
    pack: TopicPack,
    cells: list[BarrierCellResult],
    lever_results: list[LeverFeasibilityResult],
) -> tuple[dict[BarrierPillar, float | None], float | None, float]:
    cfg = pack.feasibility_scoring
    rmap = _rating_map(cfg)
    pillar_acc: dict[BarrierPillar, list[tuple[float, float]]] = {p: [] for p in ALL_PILLARS}
    weighted_num = 0.0
    weighted_den = 0.0
    low_weight = 0.0
    total_weight = 0.0

    for lr in lever_results:
        weight = lr.impact_share_pct if lr.impact_share_pct > 0 else (100.0 / max(1, len(lever_results)))
        total_weight += weight
        if any(lk.rating == "L" for lk in lr.matched_barriers):
            low_weight += weight
        if lr.effective_feasibility_score is not None:
            weighted_num += lr.effective_feasibility_score * weight
            weighted_den += weight
        for p, sc in lr.pillar_scores.items():
            if sc is not None:
                pillar_acc[p].append((sc, weight))

    if weighted_den == 0.0:
        norm_sector = normalize_sector_for_pack(plan.entity.sector, pack)
        raw_regions = plan.entity.operating_regions or pack.regions
        regions, wmap = _material_regions_and_weights(
            raw_regions,
            plan.entity.region_weights,
            cfg.region_materiality_threshold,
        )
        sector_cells = [c for c in cells if c.sector == norm_sector and c.region in regions and c.rating in rmap]
        if not sector_cells:
            sector_cells = [c for c in cells if c.region in regions and c.rating in rmap]
        for cell in sector_cells:
            pillar_acc[cell.pillar].append((rmap[cell.rating], wmap.get(cell.region, 1.0)))

    pillar_scores: dict[BarrierPillar, float | None] = {}
    for p in ALL_PILLARS:
        items = pillar_acc[p]
        den = sum(w for _, w in items)
        pillar_scores[p] = round(sum(sc * w for sc, w in items) / den, 1) if den > 0 else None

    scored_dict = {p: sc for p, sc in pillar_scores.items() if sc is not None}
    if weighted_den > 0:
        overall = round(weighted_num / weighted_den, 1)
    elif scored_dict:
        bw = cfg.binding_pillar_weight
        overall = round((1.0 - bw) * _weighted_pillar_mean(scored_dict, cfg) + bw * min(scored_dict.values()), 1)
    else:
        overall = None

    low_exposure_pct = round((low_weight / total_weight) * 100.0, 1) if total_weight > 0 else 0.0
    return pillar_scores, overall, low_exposure_pct


def assess_integrated(
    plan: AssessmentPlan,
    pack: TopicPack,
    barrier_cells: list[BarrierCellResult] | None = None,
) -> IntegratedAssessmentResult:
    """Run Plan Credibility + 4-Pillar Barrier Mapping + Feasibility Synthesis end-to-end."""
    cfg = pack.feasibility_scoring
    plan_res = assess_plan(plan, pack)
    cells = barrier_cells if barrier_cells is not None else evaluate_barrier_matrix(pack)
    cell_index = {(c.indicator_code, c.region): c for c in cells}

    total_impact = sum(lv.expected_impact or 0.0 for lv in plan.levers)
    lever_results = [_map_single_lever(lv, plan, pack, cell_index, total_impact) for lv in plan.levers]

    pillar_scores, overall_feas, low_exposure_pct = _aggregate_feasibility(plan, pack, cells, lever_results)
    pillar_ratings = {p: _score_to_rating(sc, cfg) for p, sc in pillar_scores.items()}
    scored_pillars = {p: sc for p, sc in pillar_scores.items() if sc is not None}
    lowest_pillar = min(scored_pillars, key=scored_pillars.__getitem__) if scored_pillars else None
    binding_pillar = (
        lowest_pillar
        if (lowest_pillar is not None and scored_pillars[lowest_pillar] < cfg.binding_pillar_cutoff)
        else None
    )

    if overall_feas is None:
        feas_tier = "Unmapped"
    elif overall_feas >= cfg.high_feasibility_min:
        feas_tier = "High"
    elif overall_feas >= cfg.moderate_feasibility_min:
        feas_tier = "Moderate"
    else:
        feas_tier = "Low"

    assumption_gaps = compare_assumptions_to_barriers(plan, pack, cell_index)
    label, summary, recs = synthesize_conclusion(
        plan_res, feas_tier, overall_feas, binding_pillar, low_exposure_pct, assumption_gaps
    )

    return IntegratedAssessmentResult(
        topic_id=pack.topic_id,
        topic_name=pack.name,
        entity_id=plan.entity.entity_id,
        entity_name=plan.entity.name,
        sector=plan.entity.sector,
        operating_regions=plan.entity.operating_regions,
        plan_assessment=plan_res,
        pillar_feasibility_scores=pillar_scores,
        pillar_feasibility_ratings=pillar_ratings,
        overall_feasibility_score=overall_feas,
        feasibility_tier=feas_tier,  # type: ignore[arg-type]
        binding_pillar=binding_pillar,
        impact_exposed_to_low_barriers_pct=low_exposure_pct,
        lever_assessments=lever_results,
        assumption_gaps=assumption_gaps,
        conclusion_label=label,
        conclusion_summary=summary,
        recommended_actions=recs,
    )
