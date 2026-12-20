"""Multi-architecture scoring engine, Canvas DAG evaluator, JSON Schema 2020-12 & What-If (PR 2).

Pure domain logic (zero cross-domain internal imports, every function C901 <= 15).
Backed by existing Postgres ``app_documents`` JSONB via ``JsonDocumentRepo`` for custom indicators.
"""

from __future__ import annotations

import math
from collections import deque
from typing import Any

from pydantic import BaseModel, Field

from arp.db.json_document_repo import JsonDocumentRepo
from arp.domains.transition.frameworks import (
    CanvasGraph,
    FrameworkIndicator,
    FrameworkScoring,
    check_scoring,
)
from arp.domains.transition.reference_library import ReferenceIndicator
from arp.domains.transition.store import Invalid, NotFound

_CUSTOM_DOC_KIND = "design_studio_custom_indicators"
_CUSTOM_DOC_ID = "global"


class CustomIndicatorCreate(BaseModel):
    code: str
    fw: str = "CUSTOM"
    domain: str = "Climate"
    pillar: str = "Custom"
    key: str
    name: str
    type: str = "boolean"
    unit: str = ""
    passOp: str = "=="
    passValue: Any = True
    mandatory: bool = False
    formula: str = ""
    mapsTo: str = ""


class CustomIndicatorList(BaseModel):
    indicators: list[ReferenceIndicator]
    total: int


class ImportIndicatorsRequest(BaseModel):
    indicator_keys: list[str] = Field(default_factory=list)


class PayloadValidateRequest(BaseModel):
    payload: dict[str, Any] = Field(default_factory=dict)


class PayloadFieldError(BaseModel):
    key: str
    code: str
    message: str


class PayloadValidateResponse(BaseModel):
    valid: bool
    errors: list[PayloadFieldError]
    checked_fields: int


class ArchitectureValidationResponse(BaseModel):
    valid: bool
    architecture: str
    errors: list[str]
    warnings: list[str]


class ParadigmResult(BaseModel):
    paradigm: str
    score: float
    grade: str
    note: str


class ParadigmCompareRequest(BaseModel):
    component_scores: dict[str, float] = Field(default_factory=dict)
    power_mean_p: float | None = None


class ParadigmCompareResponse(BaseModel):
    results: list[ParadigmResult]
    power_mean_curve: list[dict[str, float]]


class CanvasTemplate(BaseModel):
    id: str
    name: str
    description: str
    graph: CanvasGraph


class CanvasTemplateList(BaseModel):
    templates: list[CanvasTemplate]


class CanvasValidateRequest(BaseModel):
    graph: CanvasGraph


class CanvasValidateResponse(BaseModel):
    valid: bool
    order: list[str]
    cycle_nodes: list[str]
    errors: list[str]


class CanvasEvaluateRequest(BaseModel):
    graph: CanvasGraph | None = None
    values: dict[str, Any] = Field(default_factory=dict)


class CanvasEvaluateResponse(BaseModel):
    node_scores: dict[str, float]
    fired_edges: list[str]
    final_score: float
    grade: str
    trace: list[str]


class WhatIfRequest(BaseModel):
    overrides: dict[str, Any] = Field(default_factory=dict)
    scoring: FrameworkScoring | None = None


class FlatCriterionResult(BaseModel):
    key: str
    name: str
    passed: bool
    mandatory: bool
    value: Any = None


class StageResult(BaseModel):
    stage: int
    passed: int
    total: int
    pct: float
    unlocked: bool
    blockers: list[str]


class ArchitectureEvalResponse(BaseModel):
    architecture: str
    paradigm: str
    final_score: float
    grade: str
    scale_min: float
    scale_max: float
    scale_unit: str
    next_band_gap: float | None = None
    mandatory_breaches: list[str] = Field(default_factory=list)
    flat_matrix: list[FlatCriterionResult] = Field(default_factory=list)
    staged_staircase: list[StageResult] = Field(default_factory=list)
    paradigm_comparison: list[ParadigmResult] = Field(default_factory=list)
    glass_box_trace: list[str] = Field(default_factory=list)


CANVAS_TEMPLATES: list[CanvasTemplate] = [
    CanvasTemplate(
        id="tpl_transition_gate",
        name="Transition Gate (Ambition + CapEx → Rule Cap)",
        description="Combines Ambition & CapEx indicator groups with a Fossil Phase-Out conditional rule gate.",
        graph=CanvasGraph.model_validate(
            {
                "nodes": [
                    {"id": "n_amb", "kind": "indicator", "label": "2030 GHG Target (%)", "x": 40, "y": 40, "config": {"key": "tpt_4_3_ghg_2030_target_pct"}},
                    {"id": "n_cap", "kind": "indicator", "label": "Low-Carbon CapEx (%)", "x": 40, "y": 150, "config": {"key": "tpt_2_4_financial_plan_capex_pct"}},
                    {"id": "n_fos", "kind": "indicator", "label": "Unabated Fossil CapEx (%)", "x": 40, "y": 260, "config": {"key": "tpt_2_3_policies_conditions"}},
                    {"id": "n_grp", "kind": "group", "label": "Core Transition Score", "x": 300, "y": 90, "config": {"mode": "weighted"}},
                    {"id": "n_rul", "kind": "rule", "label": "Fossil Cap Gate (≤ 45)", "x": 540, "y": 150, "config": {"op": "<", "threshold": 50, "action": "cap", "amount": 45}},
                    {"id": "n_bkt", "kind": "bucket", "label": "Rating Scale Output", "x": 790, "y": 150, "config": {}},
                ],
                "edges": [
                    {"id": "e1", "source": "n_amb", "target": "n_grp", "port": "main", "weight": 0.5},
                    {"id": "e2", "source": "n_cap", "target": "n_grp", "port": "main", "weight": 0.5},
                    {"id": "e3", "source": "n_grp", "target": "n_rul", "port": "main", "weight": 1.0},
                    {"id": "e4", "source": "n_fos", "target": "n_rul", "port": "cond", "weight": 1.0},
                    {"id": "e5", "source": "n_rul", "target": "n_bkt", "port": "main", "weight": 1.0},
                ],
            }
        ),
    ),
    CanvasTemplate(
        id="tpl_eu_tax_3gate",
        name="EU Taxonomy 3-Gate Alignment (TSC + DNSH + Art. 18)",
        description="Deterministic AND gate requiring Substantial Contribution TSC, DNSH compliance, and Art. 18 Minimum Safeguards.",
        graph=CanvasGraph.model_validate(
            {
                "nodes": [
                    {"id": "n_tsc", "kind": "indicator", "label": "Substantial Contribution TSC", "x": 40, "y": 40, "config": {"key": "eu_tax_sc_tsc"}},
                    {"id": "n_dnsh", "kind": "indicator", "label": "Art. 17 DNSH Pass", "x": 40, "y": 150, "config": {"key": "eu_tax_dnsh"}},
                    {"id": "n_ms", "kind": "indicator", "label": "Art. 18 Minimum Safeguards", "x": 40, "y": 260, "config": {"key": "eu_tax_min_safeguards"}},
                    {"id": "n_and", "kind": "logic", "label": "ALL_OF Alignment Gate", "x": 320, "y": 150, "config": {"op": "MIN"}},
                    {"id": "n_bkt", "kind": "bucket", "label": "Aligned / Non-Aligned", "x": 600, "y": 150, "config": {}},
                ],
                "edges": [
                    {"id": "e1", "source": "n_tsc", "target": "n_and", "port": "main", "weight": 1.0},
                    {"id": "e2", "source": "n_dnsh", "target": "n_and", "port": "main", "weight": 1.0},
                    {"id": "e3", "source": "n_ms", "target": "n_and", "port": "main", "weight": 1.0},
                    {"id": "e4", "source": "n_and", "target": "n_bkt", "port": "main", "weight": 1.0},
                ],
            }
        ),
    ),
    CanvasTemplate(
        id="tpl_empty",
        name="Empty Canvas",
        description="Blank Visual Rating Canvas with a single Rating Scale output node.",
        graph=CanvasGraph.model_validate(
            {
                "nodes": [{"id": "n_bkt", "kind": "bucket", "label": "Rating Scale Output", "x": 520, "y": 160, "config": {}}],
                "edges": [],
            }
        ),
    ),
]


class CustomIndicatorStore:
    """Stores custom Reference Library indicators in Postgres ``app_documents`` JSONB."""

    def __init__(self, dsn: str) -> None:
        self._repo = JsonDocumentRepo(dsn)

    def list_all(self) -> list[ReferenceIndicator]:
        doc = self._repo.get(_CUSTOM_DOC_KIND, _CUSTOM_DOC_ID)
        items = doc.get("indicators", []) if isinstance(doc, dict) else []
        return [ReferenceIndicator.model_validate(x) for x in items]

    def add(self, req: CustomIndicatorCreate) -> list[ReferenceIndicator]:
        existing = [x for x in self.list_all() if x.key != req.key]
        item = ReferenceIndicator.model_validate(req.model_dump())
        existing.append(item)
        self._repo.put(_CUSTOM_DOC_KIND, _CUSTOM_DOC_ID, {"indicators": [x.model_dump() for x in existing]})
        return existing

    def delete(self, key: str) -> list[ReferenceIndicator]:
        current = self.list_all()
        remaining = [x for x in current if x.key != key]
        if len(remaining) == len(current):
            raise NotFound(f"Custom indicator not found: {key}")
        self._repo.put(_CUSTOM_DOC_KIND, _CUSTOM_DOC_ID, {"indicators": [x.model_dump() for x in remaining]})
        return remaining


# --- Grade & Scale Helpers ------------------------------------------------------------------


def _scale_bounds(scoring: dict[str, Any]) -> tuple[float, float, str]:
    sc = scoring.get("scale_config") or {}
    return float(sc.get("min", 0.0)), float(sc.get("max", 100.0)), str(sc.get("unit", "%"))


def _pick_grade(score: float, grades: list[dict[str, Any]]) -> tuple[str, float | None]:
    ordered = sorted(grades, key=lambda g: float(g["min"]), reverse=True)
    for idx, band in enumerate(ordered):
        if score >= float(band["min"]) - 1e-9:
            nxt = float(ordered[idx - 1]["min"]) - score if idx > 0 else None
            gap = round(max(0.0, nxt), 2) if nxt is not None else None
            return str(band["grade"]), gap
    return (str(ordered[-1]["grade"]) if ordered else "Unrated"), None


def _indicator_passed(ind: dict[str, Any], raw: Any) -> bool:
    if raw is None:
        return False
    op = str(ind.get("pass_op", "=="))
    target = ind.get("pass_value", True)
    if ind.get("type") == "boolean":
        return bool(raw) is bool(target)
    if isinstance(raw, int | float) and isinstance(target, int | float):
        if op == ">=":
            return float(raw) >= float(target)
        if op == "<=":
            return float(raw) <= float(target)
        if op == ">":
            return float(raw) > float(target)
        if op == "<":
            return float(raw) < float(target)
        return abs(float(raw) - float(target)) < 1e-9
    return str(raw) == str(target)


def _indicator_score(ind: dict[str, Any], raw: Any) -> float:
    if raw is None:
        return 0.0
    t = ind.get("type", "boolean")
    if t == "boolean":
        return 100.0 if _indicator_passed(ind, raw) else 0.0
    if t == "enum":
        scores = ind.get("enum_scores") or {}
        return float(scores.get(str(raw), 100.0 if _indicator_passed(ind, raw) else 0.0))
    if isinstance(raw, int | float):
        best = float(ind.get("best") if ind.get("best") is not None else 100.0)
        worst = float(ind.get("worst") if ind.get("worst") is not None else 0.0)
        if abs(best - worst) < 1e-9:
            return 100.0 if _indicator_passed(ind, raw) else 0.0
        pct = (float(raw) - worst) / (best - worst) * 100.0
        return max(0.0, min(100.0, pct))
    return 100.0 if _indicator_passed(ind, raw) else 0.0


# --- Multi-Pillar 5 Synthesis Paradigms -----------------------------------------------------


def _weighted_mean(comp_scores: dict[str, float], components: list[dict[str, Any]]) -> float:
    num = 0.0
    den = 0.0
    for c in components:
        w = float(c.get("weight", 0.0))
        if w <= 0 or c["id"] not in comp_scores:
            continue
        num += w * float(comp_scores[c["id"]])
        den += w
    return round(num / den, 2) if den > 0 else 0.0


def _power_mean(comp_scores: dict[str, float], components: list[dict[str, Any]], p: float) -> float:
    pairs = [(float(c.get("weight", 0.0)), max(0.0, float(comp_scores[c["id"]]))) for c in components if float(c.get("weight", 0.0)) > 0 and c["id"] in comp_scores]
    if not pairs:
        return 0.0
    total_w = sum(w for w, _ in pairs)
    if all(v <= 0.0 for _, v in pairs):
        return 0.0
    if abs(p) < 1e-6:
        if any(v <= 0.0 for _, v in pairs):
            return 0.0
        acc = sum((w / total_w) * math.log(v) for w, v in pairs)
        return round(math.exp(acc), 2)
    if p < 0 and any(v <= 0.0 for _, v in pairs):
        return 0.0
    acc = sum((w / total_w) * (v**p) for w, v in pairs)
    return round(acc ** (1.0 / p), 2)


def _matrix_score(comp_scores: dict[str, float], components: list[dict[str, Any]]) -> float:
    ids = [c["id"] for c in components if c["id"] in comp_scores]
    if len(ids) < 2:
        return _weighted_mean(comp_scores, components)
    x = float(comp_scores[ids[0]])
    y = float(comp_scores[ids[1]])
    return round(0.5 * x + 0.5 * y - (10.0 if abs(x - y) > 35.0 else 0.0), 2)


def _notching_score(comp_scores: dict[str, float], components: list[dict[str, Any]]) -> float:
    base = _weighted_mean(comp_scores, components)
    vals = [float(comp_scores[c["id"]]) for c in components if c["id"] in comp_scores]
    if not vals:
        return 0.0
    low_pen = sum(5.0 for v in vals if v < 40.0)
    high_bon = sum(2.5 for v in vals if v >= 85.0)
    return round(max(0.0, min(100.0, base - low_pen + high_bon)), 2)


def _ladder_score(comp_scores: dict[str, float], components: list[dict[str, Any]]) -> float:
    vals = [float(comp_scores[c["id"]]) for c in components if c["id"] in comp_scores]
    if not vals:
        return 0.0
    floor_v = min(vals)
    avg_v = _weighted_mean(comp_scores, components)
    if floor_v < 35.0:
        return round(min(avg_v, 45.0), 2)
    if floor_v < 60.0:
        return round(min(avg_v, 70.0), 2)
    return avg_v


def compare_paradigms(scoring: dict[str, Any], comp_scores: dict[str, float], p_override: float | None = None) -> ParadigmCompareResponse:
    components = scoring.get("components", [])
    grades = scoring.get("grades", [])
    p = float(p_override if p_override is not None else scoring.get("power_mean_p", 1.0))
    specs = [
        ("weighted", _weighted_mean(comp_scores, components), "Fully compensatory arithmetic mean"),
        ("powermean", _power_mean(comp_scores, components, p), f"Generalized power mean (p={p:g})"),
        ("matrix", _matrix_score(comp_scores, components), "2D matrix penalizing ambition/execution divergence"),
        ("notching", _notching_score(comp_scores, components), "Baseline adjusted by weak-pillar penalties & leader bonuses"),
        ("ladder", _ladder_score(comp_scores, components), "Gated non-compensatory ceiling on weakest pillar"),
    ]
    results = [ParadigmResult(paradigm=name, score=sc, grade=_pick_grade(sc, grades)[0], note=note) for name, sc, note in specs]
    curve = [{"p": pv, "score": _power_mean(comp_scores, components, pv)} for pv in (-2.0, -1.0, 0.0, 0.5, 1.0, 2.0)]
    return ParadigmCompareResponse(results=results, power_mean_curve=curve)


# --- Flat Checklist & Staged Maturity Evaluators --------------------------------------------


def _eval_flat(scoring: dict[str, Any], indicators: list[dict[str, Any]], values: dict[str, Any]) -> ArchitectureEvalResponse:
    s_min, s_max, s_unit = _scale_bounds(scoring)
    cfg = scoring.get("flat_config") or {}
    matrix: list[FlatCriterionResult] = []
    breaches: list[str] = []
    passed_count = 0
    for ind in indicators:
        val = values.get(ind["key"])
        ok = _indicator_passed(ind, val)
        if ok:
            passed_count += 1
        elif ind.get("mandatory"):
            breaches.append(ind["key"])
        matrix.append(FlatCriterionResult(key=ind["key"], name=ind["name"], passed=ok, mandatory=bool(ind.get("mandatory")), value=val))
    total = len(indicators)
    raw_pct = (passed_count / total * 100.0) if total > 0 else 0.0
    score = s_min + (raw_pct / 100.0) * (s_max - s_min)
    trace = [f"Flat Checklist: {passed_count}/{total} criteria passed ({raw_pct:.1f}%)."]
    policy = cfg.get("mandatory_policy", "flag")
    override_grade: str | None = None
    if breaches and policy == "cap":
        cap_v = float(cfg.get("mandatory_cap", 45.0))
        if score > cap_v:
            score = cap_v
            trace.append(f"Mandatory breach ({', '.join(breaches)}): score capped at {cap_v:g}.")
    elif breaches and policy == "override":
        override_grade = cfg.get("mandatory_override_grade") or scoring["grades"][-1]["grade"]
        trace.append(f"Mandatory breach ({', '.join(breaches)}): grade overridden to {override_grade}.")
    score = round(score, 2)
    grade, gap = _pick_grade(score, scoring["grades"])
    if override_grade:
        grade = override_grade
    return ArchitectureEvalResponse(
        architecture="flat",
        paradigm=scoring.get("paradigm", "weighted"),
        final_score=score,
        grade=grade,
        scale_min=s_min,
        scale_max=s_max,
        scale_unit=s_unit,
        next_band_gap=gap,
        mandatory_breaches=breaches,
        flat_matrix=matrix,
        glass_box_trace=trace,
    )


def _eval_staged(scoring: dict[str, Any], indicators: list[dict[str, Any]], values: dict[str, Any]) -> ArchitectureEvalResponse:
    s_min, s_max, s_unit = _scale_bounds(scoring)
    cfg = scoring.get("staged_config") or {}
    n_stages = int(cfg.get("stages", 4))
    unlock_pct = float(cfg.get("unlock_pct", 75.0))
    req_mand = bool(cfg.get("require_mandatory_per_stage", True))
    staircase: list[StageResult] = []
    trace: list[str] = []
    highest_unlocked = 0
    prev_ok = True
    for st in range(1, n_stages + 1):
        st_inds = [i for i in indicators if int(i.get("stage", 1)) == st]
        passed = 0
        blockers: list[str] = []
        mand_failed = False
        for ind in st_inds:
            if _indicator_passed(ind, values.get(ind["key"])):
                passed += 1
            else:
                blockers.append(ind["key"])
                if ind.get("mandatory"):
                    mand_failed = True
        pct = (passed / len(st_inds) * 100.0) if st_inds else 100.0
        unlocked = prev_ok and pct >= unlock_pct and not (req_mand and mand_failed)
        if unlocked:
            highest_unlocked = st
        prev_ok = unlocked
        staircase.append(StageResult(stage=st, passed=passed, total=len(st_inds), pct=round(pct, 1), unlocked=unlocked, blockers=blockers))
        trace.append(f"Stage {st}: {passed}/{len(st_inds)} ({pct:.1f}%) -> {'UNLOCKED' if unlocked else 'LOCKED'}.")
    score = round(s_min + (highest_unlocked / max(1, n_stages)) * (s_max - s_min), 2)
    grade, gap = _pick_grade(score, scoring["grades"])
    return ArchitectureEvalResponse(
        architecture="staged",
        paradigm=scoring.get("paradigm", "weighted"),
        final_score=score,
        grade=grade,
        scale_min=s_min,
        scale_max=s_max,
        scale_unit=s_unit,
        next_band_gap=gap,
        staged_staircase=staircase,
        glass_box_trace=trace,
    )


# --- Canvas DAG Validator (Kahn's Topological Sort) & Evaluator -----------------------------


def validate_canvas_graph(graph: CanvasGraph) -> CanvasValidateResponse:
    node_ids = [n.id for n in graph.nodes]
    node_set = set(node_ids)
    errors: list[str] = []
    adj: dict[str, list[str]] = {nid: [] for nid in node_ids}
    indeg: dict[str, int] = {nid: 0 for nid in node_ids}
    for edge in graph.edges:
        if edge.source not in node_set or edge.target not in node_set:
            errors.append(f"Edge references unknown node: {edge.source} -> {edge.target}")
            continue
        adj[edge.source].append(edge.target)
        indeg[edge.target] += 1
    queue = deque(nid for nid in node_ids if indeg[nid] == 0)
    order: list[str] = []
    while queue:
        cur = queue.popleft()
        order.append(cur)
        for nxt in adj[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    cycle_nodes = [nid for nid in node_ids if nid not in set(order)]
    if cycle_nodes:
        errors.append(f"Cycle detected in canvas graph involving: {', '.join(cycle_nodes)}")
    return CanvasValidateResponse(valid=not errors, order=order, cycle_nodes=cycle_nodes, errors=errors)


def _eval_rule_node(node_cfg: dict[str, Any], main_val: float, cond_val: float) -> tuple[float, bool]:
    op = str(node_cfg.get("op", "<"))
    thr = float(node_cfg.get("threshold", 50.0))
    cond_met = (cond_val < thr) if op == "<" else (cond_val <= thr if op == "<=" else (cond_val > thr if op == ">" else cond_val >= thr))
    if not cond_met:
        return main_val, False
    action = str(node_cfg.get("action", "cap"))
    amt = float(node_cfg.get("amount", 45.0))
    if action == "cap":
        return min(main_val, amt), True
    if action == "floor":
        return max(main_val, amt), True
    if action == "subtract":
        return max(0.0, main_val - amt), True
    return min(100.0, main_val + amt), True


def evaluate_canvas_graph(
    graph: CanvasGraph,
    scoring: dict[str, Any],
    indicators: list[dict[str, Any]],
    values: dict[str, Any],
) -> CanvasEvaluateResponse:
    check = validate_canvas_graph(graph)
    if not check.valid:
        raise Invalid("; ".join(check.errors))
    ind_by_key = {i["key"]: i for i in indicators}
    nodes_by_id = {n.id: n for n in graph.nodes}
    in_edges: dict[str, list[Any]] = {n.id: [] for n in graph.nodes}
    for e in graph.edges:
        in_edges[e.target].append(e)
    scores: dict[str, float] = {}
    fired: list[str] = []
    trace: list[str] = []
    for nid in check.order:
        node = nodes_by_id[nid]
        edges = in_edges[nid]
        if node.kind == "indicator":
            key = str(node.config.get("key", ""))
            ind = ind_by_key.get(key, {"key": key, "type": "number"})
            scores[nid] = round(_indicator_score(ind, values.get(key)), 2)
        elif node.kind == "group":
            tw = sum(max(0.0, e.weight) for e in edges)
            val = sum(scores.get(e.source, 0.0) * max(0.0, e.weight) for e in edges) / tw if tw > 0 else 0.0
            scores[nid] = round(val, 2)
        elif node.kind == "logic":
            vals = [scores.get(e.source, 0.0) for e in edges]
            op = str(node.config.get("op", "MIN")).upper()
            scores[nid] = round((min(vals) if op in ("MIN", "AND") else max(vals) if op in ("MAX", "OR") else sum(vals) / len(vals)) if vals else 0.0, 2)
        elif node.kind == "rule":
            main_e = [e for e in edges if e.port != "cond"]
            cond_e = [e for e in edges if e.port == "cond"]
            m_val = sum(scores.get(e.source, 0.0) for e in main_e) / len(main_e) if main_e else 0.0
            c_val = sum(scores.get(e.source, 0.0) for e in cond_e) / len(cond_e) if cond_e else m_val
            out_v, hit = _eval_rule_node(node.config, m_val, c_val)
            scores[nid] = round(out_v, 2)
            if hit:
                fired.extend(e.id or f"{e.source}->{e.target}" for e in cond_e)
                trace.append(f"Rule '{node.label}' fired: {m_val:.1f} -> {out_v:.1f}.")
        else:
            vals = [scores.get(e.source, 0.0) for e in edges]
            scores[nid] = round(sum(vals) / len(vals) if vals else 0.0, 2)
    buckets = [n.id for n in graph.nodes if n.kind == "bucket"]
    final_score = scores.get(buckets[-1], scores.get(check.order[-1], 0.0) if check.order else 0.0) if buckets else (scores.get(check.order[-1], 0.0) if check.order else 0.0)
    grade, _ = _pick_grade(final_score, scoring.get("grades", []))
    return CanvasEvaluateResponse(node_scores=scores, fired_edges=fired, final_score=round(final_score, 2), grade=grade, trace=trace)


# --- Unified Evaluator + Architecture Validator + JSON Schema 2020-12 -----------------------


def evaluate_architecture(scoring: dict[str, Any], indicators: list[dict[str, Any]], values: dict[str, Any]) -> ArchitectureEvalResponse:
    arch = scoring.get("architecture", "pillar")
    if arch == "flat":
        return _eval_flat(scoring, indicators, values)
    if arch == "staged":
        return _eval_staged(scoring, indicators, values)
    if arch == "canvas" and scoring.get("canvas_graph"):
        s_min, s_max, s_unit = _scale_bounds(scoring)
        res = evaluate_canvas_graph(CanvasGraph.model_validate(scoring["canvas_graph"]), scoring, indicators, values)
        _, gap = _pick_grade(res.final_score, scoring.get("grades", []))
        return ArchitectureEvalResponse(
            architecture="canvas",
            paradigm=scoring.get("paradigm", "weighted"),
            final_score=res.final_score,
            grade=res.grade,
            scale_min=s_min,
            scale_max=s_max,
            scale_unit=s_unit,
            next_band_gap=gap,
            glass_box_trace=res.trace,
        )
    s_min, s_max, s_unit = _scale_bounds(scoring)
    components = scoring.get("components", [])
    comp_scores: dict[str, float] = {}
    for comp in components:
        c_inds = [i for i in indicators if i.get("pillar_id") == comp["id"]]
        if c_inds:
            comp_scores[comp["id"]] = round(sum(_indicator_score(i, values.get(i["key"])) for i in c_inds) / len(c_inds), 2)
        elif comp["id"] in values and isinstance(values[comp["id"]], int | float):
            comp_scores[comp["id"]] = float(values[comp["id"]])
    cmp = compare_paradigms(scoring, comp_scores)
    chosen = next((r for r in cmp.results if r.paradigm == scoring.get("paradigm", "weighted")), cmp.results[0])
    _, gap = _pick_grade(chosen.score, scoring.get("grades", []))
    return ArchitectureEvalResponse(
        architecture="pillar",
        paradigm=chosen.paradigm,
        final_score=chosen.score,
        grade=chosen.grade,
        scale_min=s_min,
        scale_max=s_max,
        scale_unit=s_unit,
        next_band_gap=gap,
        paradigm_comparison=cmp.results,
        glass_box_trace=[f"Multi-Pillar ({chosen.paradigm}): {chosen.score:.2f} -> {chosen.grade}"],
    )


def validate_architecture(scoring: dict[str, Any]) -> ArchitectureValidationResponse:
    errors: list[str] = []
    warnings: list[str] = []
    try:
        check_scoring(scoring)
    except Invalid as exc:
        errors.append(str(exc))
    arch = str(scoring.get("architecture", "pillar"))
    if arch == "pillar":
        total_w = sum(float(c.get("weight", 0.0)) for c in scoring.get("components", []))
        if abs(total_w - 100.0) > 1e-6:
            warnings.append(f"Pillar weights sum to {total_w:g} (expected 100 before ratification).")
    if arch == "canvas" and scoring.get("canvas_graph"):
        cv = validate_canvas_graph(CanvasGraph.model_validate(scoring["canvas_graph"]))
        errors.extend(cv.errors)
    return ArchitectureValidationResponse(valid=not errors, architecture=arch, errors=errors, warnings=warnings)


def build_framework_json_schema(framework: dict[str, Any]) -> dict[str, Any]:
    props: dict[str, Any] = {}
    required: list[str] = []
    for ind in framework.get("indicators", []):
        t = ind.get("type", "boolean")
        entry: dict[str, Any] = {"title": ind.get("name", ind["key"])}
        if t == "boolean":
            entry["type"] = "boolean"
        elif t in ("number", "percentage"):
            entry["type"] = "number"
            if ind.get("min_val") is not None:
                entry["minimum"] = ind["min_val"]
            if ind.get("max_val") is not None:
                entry["maximum"] = ind["max_val"]
        elif t == "enum":
            entry["type"] = "string"
            if ind.get("enum_values"):
                entry["enum"] = ind["enum_values"]
        else:
            entry["type"] = "string"
        props[ind["key"]] = entry
        if ind.get("mandatory"):
            required.append(ind["key"])
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": framework.get("name", "Design Studio Framework"),
        "type": "object",
        "properties": props,
        "required": required,
        "additionalProperties": True,
    }


def validate_framework_payload(framework: dict[str, Any], payload: dict[str, Any]) -> PayloadValidateResponse:
    errors: list[PayloadFieldError] = []
    indicators = framework.get("indicators", [])
    for ind in indicators:
        key = ind["key"]
        val = payload.get(key)
        if val is None:
            if ind.get("mandatory"):
                errors.append(PayloadFieldError(key=key, code="missing_mandatory", message=f"Mandatory indicator '{key}' is missing."))
            continue
        t = ind.get("type", "boolean")
        if t == "boolean" and not isinstance(val, bool):
            errors.append(PayloadFieldError(key=key, code="type_error", message=f"Expected boolean for '{key}'."))
        elif t in ("number", "percentage"):
            if isinstance(val, bool) or not isinstance(val, int | float):
                errors.append(PayloadFieldError(key=key, code="type_error", message=f"Expected numeric value for '{key}'."))
            else:
                if ind.get("min_val") is not None and float(val) < float(ind["min_val"]):
                    errors.append(PayloadFieldError(key=key, code="range_min", message=f"Value {val} below min {ind['min_val']}."))
                if ind.get("max_val") is not None and float(val) > float(ind["max_val"]):
                    errors.append(PayloadFieldError(key=key, code="range_max", message=f"Value {val} above max {ind['max_val']}."))
        elif t == "enum" and ind.get("enum_values") and str(val) not in ind["enum_values"]:
            errors.append(PayloadFieldError(key=key, code="enum_invalid", message=f"Value '{val}' not in {ind['enum_values']}."))
    return PayloadValidateResponse(valid=not errors, errors=errors, checked_fields=len(indicators))


def reference_indicator_to_framework_indicator(ind: ReferenceIndicator) -> FrameworkIndicator:
    itype = ind.type if ind.type in ("boolean", "number", "enum", "percentage", "string") else "boolean"
    return FrameworkIndicator(
        key=ind.key,
        code=ind.code,
        name=ind.name,
        type=itype,  # type: ignore[arg-type]
        unit=ind.unit,
        pass_op=ind.passOp,
        pass_value=ind.passValue,
        mandatory=ind.mandatory,
        min_val=ind.min,
        max_val=ind.max,
        best=ind.best,
        worst=ind.worst,
        direction="lower" if ind.direction == "lower" else "higher",
        enum_values=ind.enumValues,
        enum_scores=ind.enumScores,
        source_fw=ind.fw,
    )


def render_framework_spec_md(framework: dict[str, Any]) -> str:
    scoring = framework.get("scoring") or {}
    scale = scoring.get("scale_config") or {"min": 0.0, "max": 100.0, "unit": "%"}
    esma = framework.get("esma_disclosures") or {}
    lines = [
        f"# {framework.get('name', 'Methodology Specification')} (v{framework.get('version', 1)})",
        "",
        f"- **Framework ID:** `{framework.get('framework_id', '')}`",
        f"- **Status:** `{framework.get('status', 'draft')}`",
        f"- **Architecture:** `{scoring.get('architecture', 'pillar')}` · **Paradigm:** `{scoring.get('paradigm', 'weighted')}`",
        f"- **Rating Scale:** `{scale.get('min', 0)}` to `{scale.get('max', 100)}` {scale.get('unit', '%')}",
        f"- **Standards:** {', '.join(framework.get('standards') or []) or '—'}",
        f"- **Sectors:** {', '.join(framework.get('sectors') or []) or '—'}",
        "",
        "## Rating Scale Bands",
        "| Grade | Minimum | Description |",
        "| --- | ---: | --- |",
    ]
    for g in scoring.get("grades") or []:
        lines.append(f"| {g.get('grade', '')} | {g.get('min', 0)} | {g.get('description') or '—'} |")
    lines.extend(["", "## ESMA Annex III Disclosures"])
    esma_fields = [
        ("Objective", esma.get("objective")),
        ("Methodology Version", esma.get("methodology_version")),
        ("Data Sources", esma.get("data_sources")),
        ("Limitations & Assumptions", esma.get("limitations")),
        ("Update Frequency", esma.get("update_frequency")),
        ("Conflicts of Interest", esma.get("conflict_statement")),
    ]
    for label, val in esma_fields:
        lines.append(f"- **{label}:** {val or '_Not yet documented_'}")
    return "\n".join(lines) + "\n"


def render_company_report_md(framework: dict[str, Any], detail: dict[str, Any]) -> str:
    lines = [
        f"# Executive Assessment Report — {detail.get('company', detail.get('issuer_ref', 'Issuer'))}",
        "",
        f"- **Framework:** {framework.get('name', '')} (`v{framework.get('version', 1)}`)",
        f"- **Issuer Ref:** `{detail.get('issuer_ref', '')}` · **Sector:** {detail.get('sector') or '—'} · **Region:** {detail.get('region') or '—'}",
        f"- **Final Score:** **{detail.get('final_score', '—')}** · **Grade:** **{detail.get('grade') or '—'}**",
        f"- **Conclusion:** {detail.get('conclusion') or '—'}",
        "",
        "## Component Breakdown",
        "| Component | Weight | Score |",
        "| --- | ---: | ---: |",
    ]
    for comp in detail.get("components") or []:
        lines.append(f"| {comp.get('name', comp.get('id', ''))} | {comp.get('weight', 0)} | {comp.get('score', '—')} |")
    lines.extend(["", "## Rule & Glass-Box Trace"])
    for rule in detail.get("rules") or []:
        marker = "FIRED" if rule.get("fired") else "pass"
        lines.append(f"- [{marker}] {rule.get('text', '')} ({rule.get('score_before')} → {rule.get('score_after')})")
    return "\n".join(lines) + "\n"

