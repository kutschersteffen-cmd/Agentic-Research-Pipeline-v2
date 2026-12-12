"""Postgres JSONB persistence, four-eyes 4-pillar barrier governance, and single-company evaluation.

Uses `JsonDocumentRepo` on the existing `app_documents` table (zero Alembic DDL migrations):
- `ti_scoring_config` (key `<project_id>`)
- `ti_barrier_overlays` (key `<project_id>:<code>:<region>`)
- `ti_company_assessments` (key `<project_id>:<issuer_ref>`)
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from arp.config import get_settings
from arp.db import models as m
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import require_dsn
from arp.domains.argus.public import PRESETS, ClimateFinancialFacts, run_climate_math_checks
from arp.domains.transition.argus_values import (
    TRANSITION_PRESETS,
    argus_to_assessment_plan,
    project_companies,
)
from arp.domains.transition.engine.barrier_engine import evaluate_barrier_matrix
from arp.domains.transition.engine.feasibility import assess_integrated
from arp.domains.transition.engine.models import (
    AssessmentPlan,
    BarrierCellResult,
    GovernanceStatus,
    OverallScoreSummary,
    ScoringConfig,
    TopicPack,
)
from arp.domains.transition.engine.packs import build_tool_schemas, extract_pack_synonyms, pack_for_theme
from arp.domains.transition.engine.scoring import compute_overall_score, walk_talk_binary_score
from arp.domains.transition.overlays import indicators as project_indicators
from arp.domains.transition.projects import get_project
from arp.domains.transition.scorecard.definition import SCALES, CustomScale, scale_of
from arp.domains.transition.scorecards import latest_ratified
from arp.domains.transition.store import Conflict, Forbidden, Invalid, NotFound, now, tx

NS_SCORING_CONFIG = "ti_scoring_config"
NS_BARRIER_OVERLAYS = "ti_barrier_overlays"
NS_COMPANY_ASSESSMENTS = "ti_company_assessments"
VALID_RATINGS = ("H", "M", "L")
PILLARS = ("regulation", "technology", "demand", "economics")


def _repo(namespace: str) -> JsonDocumentRepo:
    return JsonDocumentRepo(require_dsn(get_settings()), namespace)


def _overlay_key(project_id: str, code: str, region: str) -> str:
    return f"{project_id}:{code}:{region}"


def _assessment_key(project_id: str, issuer_ref: str) -> str:
    return f"{project_id}:{issuer_ref}"


def _resolve_pack(project_id_or_theme: str) -> tuple[TopicPack, str]:
    """Resolve either a project_id in Postgres or a direct theme/topic_id into `(TopicPack, project_id)`."""
    if get_settings().postgres_dsn:
        try:
            proj = get_project(project_id_or_theme)
            return pack_for_theme(proj["theme"]), proj["project_id"]
        except NotFound:
            if project_id_or_theme in ("climate_transition", "nature_tnfd", "nature_biodiversity", "critical_minerals"):
                return pack_for_theme(project_id_or_theme), project_id_or_theme
            raise
    return pack_for_theme(project_id_or_theme), project_id_or_theme


def _default_config_for_pack(pack: TopicPack) -> ScoringConfig:
    return ScoringConfig(
        weights=pack.weights.model_copy(deep=True),
        thresholds=pack.thresholds.model_copy(deep=True),
        feasibility=pack.feasibility_scoring.model_copy(deep=True),
    )


def _pack_with_config(pack: TopicPack, config: ScoringConfig) -> TopicPack:
    return pack.model_copy(
        update={
            "weights": config.weights,
            "thresholds": config.thresholds,
            "feasibility_scoring": config.feasibility,
        }
    )


def _active_scale(project_id: str) -> CustomScale:
    if not get_settings().postgres_dsn:
        return SCALES["7_band"]
    try:
        _, _, definition = latest_ratified(project_id)
        return scale_of(definition)
    except Exception:
        return SCALES["7_band"]


# ---------------------------------------------------------------------------
# Topic Pack metadata, synonyms & dynamic tool schemas
# ---------------------------------------------------------------------------


def topic_synonyms(project_id_or_theme: str) -> dict[str, list[str]]:
    """Return the active Topic Pack's synonym map for passing into `EvidenceRequest.synonyms`."""
    pack, _ = _resolve_pack(project_id_or_theme)
    return extract_pack_synonyms(pack)


def build_topic_tool_schemas(project_id_or_theme: str) -> list[dict[str, Any]]:
    """Return dynamic agent tool schemas whose metric enum matches the active Topic Pack."""
    pack, _ = _resolve_pack(project_id_or_theme)
    return build_tool_schemas(pack)


def topic_pack_summary(project_id: str) -> dict[str, Any]:
    """Full Topic Pack metadata, semantic_registry, synonyms, and agent_tool_schemas for a project."""
    proj = get_project(project_id)
    pack = pack_for_theme(proj["theme"])
    return {
        "project_id": project_id,
        "theme": proj["theme"],
        "topic_id": pack.topic_id,
        "name": pack.name,
        "short_label": pack.short_label,
        "description": pack.description,
        "frameworks": list(pack.frameworks),
        "sectors": list(pack.sectors),
        "regions": list(pack.regions),
        "barrier_indicator_count": len(pack.barrier_indicators),
        "semantic_registry": {k: v.model_dump(mode="json") for k, v in pack.semantic_registry.items()},
        "synonyms": extract_pack_synonyms(pack),
        "agent_tool_schemas": build_tool_schemas(pack),
    }


# ---------------------------------------------------------------------------
# 4-Pillar Barrier Matrix & Four-Eyes Governance (TB1..TB5)
# ---------------------------------------------------------------------------


def apply_propose_transition(
    current: dict[str, Any] | None,
    *,
    proposed_rating: str,
    rationale: str,
    by: str,
    timestamp: str | None = None,
) -> dict[str, Any]:
    """Pure state transition for proposing a new rating on a 4-pillar barrier cell (TB4)."""
    if proposed_rating not in VALID_RATINGS:
        raise Invalid(f"proposed_rating must be one of {VALID_RATINGS}")
    if len(rationale.strip()) < 3:
        raise Invalid("rationale must be at least 3 characters")
    ts = timestamp or now()
    state = dict(current) if current else {
        "rating": None,
        "has_ratified": False,
        "status": "bundled",
        "proposed_rating": None,
        "proposed_rationale": None,
        "proposed_by": None,
        "proposed_at": None,
        "ratified_by": None,
        "ratified_at": None,
        "audit": [],
    }
    audit = list(state.get("audit") or [])
    audit.append({"action": "proposed", "rating": proposed_rating, "rationale": rationale.strip(), "by": by, "at": ts})
    state["proposed_rating"] = proposed_rating
    state["proposed_rationale"] = rationale.strip()
    state["proposed_by"] = by
    state["proposed_at"] = ts
    state["status"] = "proposed"
    state["audit"] = audit
    return state


def apply_ratify_transition(
    current: dict[str, Any] | None,
    *,
    accept: bool,
    by: str,
    is_approver: bool = True,
    timestamp: str | None = None,
) -> dict[str, Any]:
    """Pure state transition for ratifying or rejecting a 4-pillar barrier proposal (TB1, TB2, TB3, TB5)."""
    if not is_approver:
        raise Forbidden("approver role is required to ratify barrier proposals")
    if not current or not current.get("proposed_rating"):
        raise Conflict("no open barrier proposal to ratify")
    if current.get("proposed_by") == by:
        raise Forbidden("four-eyes: the proposer cannot ratify their own barrier proposal")

    ts = timestamp or now()
    state = dict(current)
    audit = list(state.get("audit") or [])
    if accept:
        new_rating = state["proposed_rating"]
        state["rating"] = new_rating
        state["has_ratified"] = True
        state["status"] = "ratified"
        state["ratified_by"] = by
        state["ratified_at"] = ts
        state["proposed_rating"] = None
        state["proposed_rationale"] = None
        state["proposed_by"] = None
        state["proposed_at"] = None
        audit.append({"action": "ratified", "rating": new_rating, "by": by, "at": ts})
    else:
        state["proposed_rating"] = None
        state["proposed_rationale"] = None
        state["proposed_by"] = None
        state["proposed_at"] = None
        state["status"] = "ratified" if state.get("has_ratified") else "bundled"
        audit.append({"action": "rejected", "by": by, "at": ts})
    state["audit"] = audit
    return state


def _load_overlay_map(project_id: str) -> dict[tuple[str, str], dict[str, Any]]:
    if not get_settings().postgres_dsn:
        return {}
    prefix = f"{project_id}:"
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for key, payload in _repo(NS_BARRIER_OVERLAYS).list_items():
        if not key.startswith(prefix):
            continue
        rest = key[len(prefix):]
        code, sep, region = rest.partition(":")
        if sep:
            out[(code, region)] = payload
    return out


def ratified_barrier_overrides_map(project_id: str) -> dict[tuple[str, str], dict[str, Any]]:
    """Return `(code, region) -> overlay` for cells with a ratified override in `ti_barrier_overlays`."""
    return {
        k: v
        for k, v in _load_overlay_map(project_id).items()
        if v.get("has_ratified") and v.get("rating") in VALID_RATINGS
    }


def _merge_cell_with_overlay(cell: BarrierCellResult, overlay: dict[str, Any] | None) -> BarrierCellResult:
    if not overlay:
        return cell
    updates: dict[str, Any] = {
        "status": GovernanceStatus(overlay.get("status") or "bundled"),
        "proposed_rating": overlay.get("proposed_rating"),
        "proposed_rationale": overlay.get("proposed_rationale"),
        "proposed_by": overlay.get("proposed_by"),
        "ratified_by": overlay.get("ratified_by"),
        "audit_count": len(overlay.get("audit") or []),
    }
    if overlay.get("ratified_at"):
        from contextlib import suppress

        with suppress(ValueError):
            updates["ratified_at"] = datetime.fromisoformat(overlay["ratified_at"])
    if overlay.get("has_ratified") and overlay.get("rating") in VALID_RATINGS:
        updates["rating"] = overlay["rating"]
    return cell.model_copy(update=updates)


def _evaluated_cells(project_id: str, pack: TopicPack) -> list[BarrierCellResult]:
    overlays = _load_overlay_map(project_id)
    base_cells = evaluate_barrier_matrix(pack)
    return [_merge_cell_with_overlay(c, overlays.get((c.indicator_code, c.region))) for c in base_cells]


def _ensure_cell_exists(pack: TopicPack, code: str, region: str) -> None:
    for ind in pack.barrier_indicators:
        if ind.code == code and region in ind.regions:
            return
    raise NotFound(f"unknown 4-pillar barrier cell {code} / {region}")


def four_pillar_matrix(project_id: str) -> dict[str, Any]:
    """All 4-pillar barrier cells for the project's active Topic Pack with overlay status."""
    proj = get_project(project_id)
    pack = pack_for_theme(proj["theme"])
    cells = _evaluated_cells(project_id, pack)
    overlays = _load_overlay_map(project_id)
    indicators_meta = [
        {
            "code": ind.code,
            "sector": ind.sector,
            "pillar": ind.pillar.value,
            "name": ind.name,
            "question": ind.question,
            "metric_description": ind.metric_description,
            "unit": ind.unit,
            "regions": list(ind.regions),
            "action_types": list(ind.action_types),
            "rubric_summary": dict(ind.rubric_summary),
        }
        for ind in pack.barrier_indicators
    ]
    cell_dicts = []
    for c in cells:
        ov = overlays.get((c.indicator_code, c.region)) or {}
        d = c.model_dump(mode="json")
        d["audit"] = list(ov.get("audit") or [])
        cell_dicts.append(d)
    return {
        "project_id": project_id,
        "topic_id": pack.topic_id,
        "regions": list(pack.regions),
        "pillars": list(PILLARS),
        "indicators": indicators_meta,
        "cells": cell_dicts,
    }


def propose_four_pillar_cell(
    project_id: str,
    code: str,
    region: str,
    proposed_rating: str,
    rationale: str,
    by: str,
) -> dict[str, Any]:
    """Propose a new rating for a 4-pillar barrier cell without mutating its live rating."""
    proj = get_project(project_id)
    pack = pack_for_theme(proj["theme"])
    _ensure_cell_exists(pack, code, region)
    key = _overlay_key(project_id, code, region)
    updated = _repo(NS_BARRIER_OVERLAYS).update(
        key,
        lambda cur: apply_propose_transition(cur, proposed_rating=proposed_rating, rationale=rationale, by=by),
    )
    base_cells = evaluate_barrier_matrix(pack)
    cell = next(c for c in base_cells if c.indicator_code == code and c.region == region)
    merged = _merge_cell_with_overlay(cell, updated).model_dump(mode="json")
    merged["audit"] = list(updated.get("audit") or [])
    return merged


def ratify_four_pillar_cell(
    project_id: str,
    code: str,
    region: str,
    accept: bool,
    by: str,
    *,
    is_approver: bool = True,
) -> dict[str, Any]:
    """Ratify (`accept=True`) or reject (`accept=False`) an open 4-pillar barrier proposal."""
    proj = get_project(project_id)
    pack = pack_for_theme(proj["theme"])
    _ensure_cell_exists(pack, code, region)
    key = _overlay_key(project_id, code, region)
    updated = _repo(NS_BARRIER_OVERLAYS).update(
        key,
        lambda cur: apply_ratify_transition(cur, accept=accept, by=by, is_approver=is_approver),
    )
    base_cells = evaluate_barrier_matrix(pack)
    cell = next(c for c in base_cells if c.indicator_code == code and c.region == region)
    merged = _merge_cell_with_overlay(cell, updated).model_dump(mode="json")
    merged["audit"] = list(updated.get("audit") or [])
    return merged


# ---------------------------------------------------------------------------
# Scoring Configuration CRUD & Live Preview
# ---------------------------------------------------------------------------


def _validate_scoring_config(payload: dict[str, Any] | ScoringConfig) -> ScoringConfig:
    cfg = payload if isinstance(payload, ScoringConfig) else ScoringConfig.model_validate(payload)
    w = cfg.weights
    total = round(w.ambition + w.levers + w.resources + w.governance + w.delivery, 2)
    if abs(total - 100.0) > 0.01:
        raise Invalid(f"dimension weights sum to {total:g}, must be 100")
    return cfg


def get_scoring_config(project_id: str) -> dict[str, Any]:
    """Return persisted `ScoringConfig` for `project_id`, or Topic Pack defaults."""
    proj = get_project(project_id)
    pack = pack_for_theme(proj["theme"])
    stored = _repo(NS_SCORING_CONFIG).get(project_id)
    cfg = ScoringConfig.model_validate(stored["config"]) if stored and "config" in stored else _default_config_for_pack(pack)
    return {
        "project_id": project_id,
        "topic_id": pack.topic_id,
        "is_custom": stored is not None,
        "updated_by": stored.get("updated_by") if stored else None,
        "updated_at": stored.get("updated_at") if stored else None,
        "config": cfg.model_dump(mode="json"),
    }


def save_scoring_config(project_id: str, payload: dict[str, Any], by: str) -> dict[str, Any]:
    """Validate and persist `ScoringConfig` for `project_id` in `ti_scoring_config`."""
    get_project(project_id)
    raw_cfg = payload.get("config") if isinstance(payload, dict) and "config" in payload else payload
    cfg = _validate_scoring_config(raw_cfg)
    _repo(NS_SCORING_CONFIG).put(
        project_id,
        {"config": cfg.model_dump(mode="json"), "updated_by": by, "updated_at": now()},
    )
    return get_scoring_config(project_id)


def reset_scoring_config(project_id: str, by: str) -> dict[str, Any]:
    """Remove custom `ScoringConfig` for `project_id`, restoring Topic Pack defaults."""
    get_project(project_id)
    _repo(NS_SCORING_CONFIG).delete(project_id)
    out = get_scoring_config(project_id)
    out["reset_by"] = by
    return out


def preview_scoring_config(project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Live what-if evaluation of every company under a candidate `ScoringConfig` without saving."""
    get_project(project_id)
    raw_cfg = payload.get("config") if isinstance(payload, dict) and "config" in payload else payload
    cfg = _validate_scoring_config(raw_cfg)
    companies = project_companies(project_id)
    rows: list[dict[str, Any]] = []
    for ref, entry in sorted(companies.items(), key=lambda kv: (kv[1].get("company") or kv[0]).lower()):
        ev = evaluate_company(project_id, ref, config_override=cfg)
        ov = ev["overall_score"]
        rows.append({
            "issuer_ref": ref,
            "company": entry.get("company") or ref,
            "sector": entry.get("sector"),
            "raw_score": ov["raw_score"],
            "flag_penalty": ov["flag_penalty"],
            "post_penalty_score": ov["post_penalty_score"],
            "barrier_cap": ov["barrier_cap"],
            "final_score": ov["final_score"],
            "capped_by_barriers": ov["capped_by_barriers"],
            "letter_rating": ov["letter_rating"],
            "stewardiq_grade": ov["stewardiq_grade"],
            "conclusion_label": ov["conclusion_label"],
        })
    return {"project_id": project_id, "config": cfg.model_dump(mode="json"), "companies": rows}


# ---------------------------------------------------------------------------
# Single-Company Evaluation & Apply Assessment (TA1, TA2, AC-18a..AC-18d)
# ---------------------------------------------------------------------------


def _climate_math_audit(values: dict[str, Any]) -> list[dict[str, Any]]:
    def _f(k: str) -> float | None:
        v = values.get(k)
        if isinstance(v, bool) or v is None:
            return None
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    facts = ClimateFinancialFacts(
        scope1_mt=_f("scope1_mt"),
        scope2_mt=_f("scope2_mt"),
        scope3_mt=_f("scope3_mt"),
        total_ghg_mt=_f("total_ghg_mt"),
        taxonomy_turnover_denom_m=_f("taxonomy_turnover_denom_m"),
        fs_revenue_m=_f("fs_revenue_m"),
        taxonomy_aligned_capex_m=_f("taxonomy_aligned_capex_m"),
        mgmt_green_capex_m=_f("mgmt_green_capex_m"),
        icp_eur=_f("ta_assumed_carbon_price") if _f("ta_assumed_carbon_price") is not None else _f("icp_eur"),
    )
    return [f.model_dump(mode="json") for f in run_climate_math_checks(facts)]


def _effective_coverage_pct(entry: dict[str, Any]) -> float:
    given = entry.get("coverage_pct")
    if isinstance(given, int | float):
        return float(given)
    values = entry.get("indicators") or {}
    preset_scores: list[float] = []
    for pid in TRANSITION_PRESETS:
        fids = [f.field_id for f in PRESETS[pid]().fields]
        have = sum(1 for fid in fids if values.get(fid) not in (None, "", "N/A"))
        if have > 0 and fids:
            preset_scores.append(100.0 * have / len(fids))
    return round(sum(preset_scores) / len(preset_scores), 1) if preset_scores else 0.0


def _indicator_kinds_map(project_id: str) -> dict[str, str]:
    if get_settings().postgres_dsn:
        try:
            return {i["id"]: i.get("classification") for i in project_indicators(project_id) if i.get("classification")}
        except Exception:
            pass
    schema = PRESETS["transition_plan_indicators"]()
    return {f.field_id: f.indicator_kind for f in schema.fields if f.indicator_kind}


def _resolve_raw_score_and_mode(
    plan: AssessmentPlan,
    entry: dict[str, Any] | None,
    project_id: str,
    plan_raw_score: float,
    raw_score_override: float | None,
) -> tuple[float, str, float | None, float | None]:
    if raw_score_override is not None:
        return raw_score_override, "plan_credibility", None, None
    values = (entry or {}).get("indicators") or {}
    kinds = _indicator_kinds_map(project_id)
    wt_score, wt_walk, wt_talk = walk_talk_binary_score(
        values,
        kinds,
        walk_pct=(entry or {}).get("walk_pct"),
        talk_pct=(entry or {}).get("talk_pct"),
    )
    has_structured_plan = bool(plan.targets or plan.resources or plan.historical_progress)
    has_walk_talk = any(isinstance(values.get(k), bool) for k in kinds) or (
        (entry or {}).get("walk_pct") is not None or (entry or {}).get("talk_pct") is not None
    )
    if not has_structured_plan and has_walk_talk:
        return wt_score, "walk_talk_fallback", wt_walk, wt_talk
    return plan_raw_score, "plan_credibility", wt_walk, wt_talk


def get_last_applied(project_id: str, issuer_ref: str) -> dict[str, Any] | None:
    """Read last persisted `apply-assessment` metadata for `(project_id, issuer_ref)`."""
    if not get_settings().postgres_dsn:
        return None
    return _repo(NS_COMPANY_ASSESSMENTS).get(_assessment_key(project_id, issuer_ref))


def evaluate_company(
    project_id: str,
    issuer_ref: str,
    *,
    run_id: str | None = None,
    include_unreviewed: bool = False,
    config_override: ScoringConfig | None = None,
    plan_override: AssessmentPlan | None = None,
    cells_override: list[BarrierCellResult] | None = None,
    raw_score_override: float | None = None,
    coverage_pct_override: float | None = None,
    used_unreviewed_override: bool | None = None,
) -> dict[str, Any]:
    """Run live multi-topic Plan Credibility + 4-Pillar Barrier + Barrier Overlay Cap evaluation."""
    pack, resolved_pid = _resolve_pack(project_id)
    if config_override is not None:
        cfg = _validate_scoring_config(config_override)
    elif get_settings().postgres_dsn:
        try:
            cfg = ScoringConfig.model_validate(get_scoring_config(resolved_pid)["config"])
        except NotFound:
            cfg = _default_config_for_pack(pack)
    else:
        cfg = _default_config_for_pack(pack)

    active_pack = _pack_with_config(pack, cfg)
    entry: dict[str, Any] | None = None
    if plan_override is not None:
        plan = plan_override
    else:
        companies = project_companies(resolved_pid, run_id=run_id, include_unreviewed=include_unreviewed)
        entry = companies.get(issuer_ref)
        if entry is None:
            raise NotFound(f"no inputs or Argus values for company {issuer_ref}")
        plan = argus_to_assessment_plan(
            resolved_pid, issuer_ref, run_id=run_id, include_unreviewed=include_unreviewed
        )

    cells = cells_override if cells_override is not None else _evaluated_cells(resolved_pid, active_pack)
    integrated = assess_integrated(plan, active_pack, barrier_cells=cells)

    values = (entry or {}).get("indicators") or {}
    math_findings = _climate_math_audit(values)
    math_crit = sum(1 for f in math_findings if f["severity"] == "CRITICAL")
    math_warn = sum(1 for f in math_findings if f["severity"] == "WARN")

    raw_score, mode, wt_walk, wt_talk = _resolve_raw_score_and_mode(
        plan, entry, resolved_pid, integrated.plan_assessment.raw_score, raw_score_override
    )
    used_unreviewed = (
        used_unreviewed_override
        if used_unreviewed_override is not None
        else bool((entry or {}).get("used_unreviewed_facts", False))
    )
    cov_pct = (
        coverage_pct_override
        if coverage_pct_override is not None
        else (100.0 if plan_override is not None else _effective_coverage_pct(entry or {}))
    )
    provisional = bool(used_unreviewed or cov_pct < 50.0)

    overall: OverallScoreSummary = compute_overall_score(
        integrated,
        cfg,
        raw_score_override=raw_score,
        scoring_mode=mode,  # type: ignore[arg-type]
        extra_critical_count=math_crit,
        extra_warning_count=math_warn,
        scale=_active_scale(resolved_pid),
        provisional=provisional,
    )
    pillar_feasibility = {
        p.value: integrated.pillar_feasibility_scores.get(p)
        for p in integrated.pillar_feasibility_scores
    }
    pillar_ratings = {
        p.value: integrated.pillar_feasibility_ratings.get(p, "not_rated")
        for p in integrated.pillar_feasibility_scores
    }
    return {
        "issuer_ref": issuer_ref,
        "topic_id": active_pack.topic_id,
        "overall_score": overall.model_dump(mode="json"),
        "component_scores": [d.model_dump(mode="json") for d in integrated.plan_assessment.dimension_scores],
        "plan_findings": [f.model_dump(mode="json") for f in integrated.plan_assessment.findings],
        "pillar_feasibility": pillar_feasibility,
        "pillar_ratings": pillar_ratings,
        "lever_assessments": [lv.model_dump(mode="json") for lv in integrated.lever_assessments],
        "assumption_gaps": [g.model_dump(mode="json") for g in integrated.assumption_gaps],
        "math_audit_findings": math_findings,
        "math_critical_count": math_crit,
        "math_warning_count": math_warn,
        "walk_pct": wt_walk,
        "talk_pct": wt_talk,
        "coverage_pct": cov_pct,
        "used_unreviewed_facts": used_unreviewed,
    }


def _ensure_run_exists(run_id: str) -> None:
    with tx() as s:
        if s.get(m.Run, run_id) is None:
            raise NotFound(f"unknown run {run_id}")


def apply_company_assessment(
    project_id: str,
    issuer_ref: str,
    *,
    run_id: str | None = None,
    include_unreviewed: bool = False,
    by: str = "system",
) -> dict[str, Any]:
    """Run live evaluation, persist snapshot metadata in `ti_company_assessments`, and return evaluation."""
    get_project(project_id)
    if run_id is not None:
        _ensure_run_exists(run_id)
    evaluated = evaluate_company(
        project_id, issuer_ref, run_id=run_id, include_unreviewed=include_unreviewed
    )
    record = {
        "project_id": project_id,
        "issuer_ref": issuer_ref,
        "run_id": run_id,
        "include_unreviewed": include_unreviewed,
        "applied_at": now(),
        "applied_by": by,
        "overall_score": evaluated["overall_score"],
    }
    _repo(NS_COMPANY_ASSESSMENTS).put(_assessment_key(project_id, issuer_ref), record)
    return {**evaluated, "last_applied": record}
