"""Pure deterministic 4-Pillar Transition Barrier Engine (topic-agnostic).

Three-valued logic (pass | fail | unknown) -> H | M | L | not_rated | conflict.
H means HIGH FEASIBILITY (supportive enabling condition).
Confidence and Staleness (default 548 days) are tracked strictly as independent axes.
"""

from __future__ import annotations

import itertools
import operator
from datetime import date
from typing import Any

from arp.domains.transition.engine.models import (
    BarrierCellResult,
    BarrierFactValue,
    BarrierIndicatorSpec,
    BarrierRating,
    ConditionEvaluation,
    ConfidenceTier,
    GovernanceStatus,
    LevelEvaluation,
    TopicPack,
)

MAX_COMBINATIONS = 256
_CONF_RANK = {ConfidenceTier.LOW: 0, ConfidenceTier.MEDIUM: 1, ConfidenceTier.HIGH: 2}
_OPS = {
    ">=": operator.ge,
    "<=": operator.le,
    ">": operator.gt,
    "<": operator.lt,
    "=": operator.eq,
    "in": lambda a, b: a in b,
}


def _lowest_confidence(values: list[BarrierFactValue]) -> ConfidenceTier:
    if not values:
        return ConfidenceTier.LOW
    return min((v.confidence for v in values), key=_CONF_RANK.__getitem__)


def _coerce(value: Any, kind: str) -> Any:
    if kind == "number":
        return float(value)
    if kind == "boolean":
        return bool(value)
    return value


class _ComboEvaluator:
    """Evaluate one pick of counted BarrierFactValue per fact_id."""

    def __init__(self, spec: BarrierIndicatorSpec, region: str, picked: dict[str, BarrierFactValue]):
        self.spec = spec
        self.facts = {f.id: f for f in spec.facts}
        self.params = {p.id: p for p in spec.params}
        self.region = region
        self.picked = picked

    def _resolve_value(self, fact_id: str) -> tuple[Any, list[str]]:
        fspec = self.facts[fact_id]
        if not fspec.formula:
            val = self.picked.get(fact_id)
            return (val.value, []) if val is not None else (None, [fspec.label])
        resolved = [self._resolve_value(inp) for inp in fspec.inputs]
        missing = [m for _, ms in resolved for m in ms]
        if missing:
            return None, missing
        x, y = float(resolved[0][0]), float(resolved[1][0])
        if fspec.formula in ("ratio", "ratio_pct") and y == 0:
            return None, [fspec.label]
        if fspec.formula == "ratio":
            return x / y, []
        if fspec.formula == "ratio_pct":
            return (x / y) * 100.0, []
        return x - y, []

    def _eval_leaf(self, node: dict[str, Any]) -> dict[str, Any]:
        fid = node["fact"]
        fspec = self.facts[fid]
        left, missing = self._resolve_value(fid)
        opens: list[str] = []
        right: Any = None

        if "param" in node:
            param = self.params[node["param"]]
            if param.status == "open":
                opens.append(param.label)
            else:
                right = param.by_region.get(self.region, param.value)
        elif "other_fact" in node:
            right, more = self._resolve_value(node["other_fact"])
            missing.extend(more)
        else:
            right = node["value"]

        if missing or opens:
            return {
                "fact": fid,
                "label": fspec.label,
                "outcome": "unknown",
                "detail": f"{fspec.label}: missing/open",
                "missing": missing,
                "opens": opens,
            }

        coerced_left = _coerce(left, fspec.type)
        coerced_right = (
            [_coerce(r, fspec.type) for r in right] if isinstance(right, list) else _coerce(right, fspec.type)
        )
        ok = _OPS[node["op"]](coerced_left, coerced_right)
        unit = f" {fspec.unit}" if fspec.unit and fspec.type == "number" else ""
        detail = f"{fspec.label} = {coerced_left}{unit} {node['op']} {coerced_right}{unit}"
        return {
            "fact": fid,
            "label": fspec.label,
            "outcome": "pass" if ok else "fail",
            "detail": detail,
            "missing": [],
            "opens": [],
        }

    def _eval_group(self, node: dict[str, Any], leaves: list[dict[str, Any]]) -> str:
        if "all" not in node and "any" not in node:
            leaf = self._eval_leaf(node)
            leaves.append(leaf)
            return leaf["outcome"]
        key = "all" if "all" in node else "any"
        outs = [self._eval_group(child, leaves) for child in node[key]]
        decisive, other = ("fail", "pass") if key == "all" else ("pass", "fail")
        if decisive in outs:
            return decisive
        if all(o == other for o in outs):
            return other
        return "unknown"

    def evaluate(self) -> dict[str, Any]:
        level_results: dict[str, tuple[str, list[dict[str, Any]]]] = {}
        for lvl in ("H", "M"):
            leaves: list[dict[str, Any]] = []
            out = self._eval_group(self.spec.levels[lvl], leaves)
            level_results[lvl] = (out, leaves)

        h_out, h_leaves = level_results["H"]
        m_out, m_leaves = level_results["M"]
        if h_out == "pass":
            rating: BarrierRating = "H"
        elif h_out == "unknown":
            rating = "not_rated"
        elif m_out == "pass":
            rating = "M"
        elif m_out == "unknown":
            rating = "not_rated"
        else:
            rating = "L"

        deciding = h_leaves if h_out == "unknown" else m_leaves if rating == "not_rated" else []
        missing = sorted({m for lf in deciding for m in lf["missing"]})
        opens = sorted({o for lf in deciding for o in lf["opens"]})
        return {"rating": rating, "levels": level_results, "missing": missing, "opens": opens}


def _merge_level_evaluations(runs: list[dict[str, Any]]) -> dict[str, LevelEvaluation]:
    levels_out: dict[str, LevelEvaluation] = {}
    for lvl in ("H", "M"):
        lvl_outs = [r["levels"][lvl][0] for r in runs]
        merged_lvl = lvl_outs[0] if len(set(lvl_outs)) == 1 else "mixed"
        leaf_count = len(runs[0]["levels"][lvl][1]) if runs else 0
        conds: list[ConditionEvaluation] = []
        for idx in range(leaf_count):
            seen = [r["levels"][lvl][1][idx] for r in runs]
            c_outs = [s["outcome"] for s in seen]
            c_merged = c_outs[0] if len(set(c_outs)) == 1 else "mixed"
            details = "; ".join(dict.fromkeys(s["detail"] for s in seen))
            conds.append(
                ConditionEvaluation(
                    fact_id=seen[0]["fact"],
                    label=seen[0]["label"],
                    outcome=c_merged,  # type: ignore[arg-type]
                    detail=details,
                )
            )
        levels_out[lvl] = LevelEvaluation(level=lvl, outcome=merged_lvl, conditions=conds)  # type: ignore[arg-type]
    return levels_out


def evaluate_barrier_cell(
    spec: BarrierIndicatorSpec,
    region: str,
    facts: list[BarrierFactValue],
    *,
    as_of: date | None = None,
    staleness_days: int = 548,
) -> BarrierCellResult:
    """Derive a BarrierCellResult deterministically from cited facts."""
    today = as_of or date.today()
    counted = [f for f in facts if f.counted and f.indicator_code == spec.code and f.region == region]

    by_fact: dict[str, list[BarrierFactValue]] = {}
    for item in counted:
        by_fact.setdefault(item.fact_id, []).append(item)

    raw_fact_ids = [f.id for f in spec.facts if not f.formula]
    choice_lists = [by_fact.get(fid, [None]) for fid in raw_fact_ids]

    combos = list(itertools.islice(itertools.product(*choice_lists), MAX_COMBINATIONS))
    runs = [
        _ComboEvaluator(
            spec,
            region,
            {fid: val for fid, val in zip(raw_fact_ids, combo, strict=True) if val is not None},
        ).evaluate()
        for combo in combos
    ]

    ratings = {r["rating"] for r in runs}
    notes: list[str] = []
    if len(ratings) == 1:
        rating: BarrierRating = next(iter(ratings))
    else:
        rating = "conflict"
        notes.append(
            f"Disagreeing sources produce multiple ratings ({', '.join(sorted(ratings))}); human review required."
        )

    oldest_verified = min((f.verified_at for f in counted), default=None)
    age_days = (today - oldest_verified).days if oldest_verified else None
    is_stale = age_days is not None and age_days > staleness_days

    return BarrierCellResult(
        indicator_code=spec.code,
        indicator_name=spec.name,
        sector=spec.sector,
        pillar=spec.pillar,
        region=region,
        rating=rating,
        confidence=_lowest_confidence(counted),
        verified_at=oldest_verified,
        age_days=age_days,
        is_stale=is_stale,
        status=GovernanceStatus.BUNDLED,
        missing_facts=sorted({m for r in runs for m in r["missing"]}),
        open_params=sorted({o for r in runs for o in r["opens"]}),
        notes=notes,
        levels=_merge_level_evaluations(runs),
        cited_facts=counted,
    )


def evaluate_barrier_matrix(
    pack: TopicPack,
    facts: list[BarrierFactValue] | None = None,
    *,
    as_of: date | None = None,
) -> list[BarrierCellResult]:
    """Evaluate every indicator x region cell defined in the TopicPack."""
    active_facts = facts if facts is not None else pack.initial_barrier_facts
    return [
        evaluate_barrier_cell(
            spec,
            region,
            active_facts,
            as_of=as_of,
            staleness_days=pack.thresholds.staleness_days,
        )
        for spec in pack.barrier_indicators
        for region in spec.regions
    ]
