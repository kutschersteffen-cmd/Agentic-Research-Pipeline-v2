"""Deterministic climate-accounting cross-reconciliation checks (5 rules).

Pure deterministic numeric verification with zero LLM calls:
1. MATH_SCOPE_ADD_01   — Scope 1 + Scope 2 + Scope 3 vs Total GHG additivity (<=2% PASS, <=10% WARN, >10% CRITICAL)
2. MATH_TAX_REV_02     — EU Taxonomy turnover denominator vs FS revenue (<=2% PASS, <=5% WARN, >5% CRITICAL)
3. MATH_TAX_CAPEX_04   — Management green CapEx / EU Taxonomy-aligned CapEx ratio (<=3.0 PASS, >3.0 WARN)
4. MATH_ICP_ETS_07     — Internal carbon price realism band (20.0 <= EUR/t <= 300.0 PASS, else WARN)
5. MATH_SCALE_UNIT_08  — 1000x unit/scale slip detection across paired climate/financial metrics (500x..2000x CRITICAL)
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

MathSeverity = Literal["PASS", "WARN", "CRITICAL"]


class ClimateFinancialFacts(BaseModel):
    scope1_mt: float | None = None
    scope2_mt: float | None = None
    scope3_mt: float | None = None
    total_ghg_mt: float | None = None

    taxonomy_turnover_denom_m: float | None = None
    fs_revenue_m: float | None = None

    taxonomy_aligned_capex_m: float | None = None
    mgmt_green_capex_m: float | None = None

    icp_eur: float | None = None

    scope1_summary: float | None = None
    scope1_detail: float | None = None
    fs_capex_m: float | None = None
    taxonomy_capex_denom_m: float | None = None


class MathFinding(BaseModel):
    rule_id: str
    severity: MathSeverity
    detail: str
    ratio: float | None = None


def _check_scope_additivity(facts: ClimateFinancialFacts) -> MathFinding | None:
    if (
        facts.scope1_mt is None
        or facts.scope2_mt is None
        or facts.scope3_mt is None
        or facts.total_ghg_mt is None
        or facts.total_ghg_mt <= 0
    ):
        return None
    computed = facts.scope1_mt + facts.scope2_mt + facts.scope3_mt
    rel_err = abs(computed - facts.total_ghg_mt) / facts.total_ghg_mt
    if rel_err <= 0.02:
        sev: MathSeverity = "PASS"
    elif rel_err <= 0.10:
        sev = "WARN"
    else:
        sev = "CRITICAL"
    return MathFinding(
        rule_id="MATH_SCOPE_ADD_01",
        severity=sev,
        detail=(
            f"Scope 1+2+3 ({computed:.2f} MtCO2e) vs reported total ({facts.total_ghg_mt:.2f} MtCO2e): "
            f"relative error {rel_err * 100:.2f}%."
        ),
        ratio=round(computed / facts.total_ghg_mt, 1),
    )


def _check_taxonomy_revenue(facts: ClimateFinancialFacts) -> MathFinding | None:
    if facts.taxonomy_turnover_denom_m is None or facts.fs_revenue_m is None or facts.fs_revenue_m <= 0:
        return None
    rel_err = abs(facts.taxonomy_turnover_denom_m - facts.fs_revenue_m) / facts.fs_revenue_m
    if rel_err <= 0.02:
        sev: MathSeverity = "PASS"
    elif rel_err <= 0.05:
        sev = "WARN"
    else:
        sev = "CRITICAL"
    return MathFinding(
        rule_id="MATH_TAX_REV_02",
        severity=sev,
        detail=(
            f"Taxonomy turnover denominator ({facts.taxonomy_turnover_denom_m:.1f}m) vs FS revenue "
            f"({facts.fs_revenue_m:.1f}m): relative error {rel_err * 100:.2f}%."
        ),
        ratio=round(facts.taxonomy_turnover_denom_m / facts.fs_revenue_m, 1),
    )


def _check_taxonomy_capex_ratio(facts: ClimateFinancialFacts) -> MathFinding | None:
    if (
        facts.mgmt_green_capex_m is None
        or facts.taxonomy_aligned_capex_m is None
        or facts.taxonomy_aligned_capex_m <= 0
    ):
        return None
    ratio = round(facts.mgmt_green_capex_m / facts.taxonomy_aligned_capex_m, 1)
    sev: MathSeverity = "PASS" if ratio <= 3.0 else "WARN"
    return MathFinding(
        rule_id="MATH_TAX_CAPEX_04",
        severity=sev,
        detail=(
            f"Management green CapEx ({facts.mgmt_green_capex_m:.1f}m) is {ratio:.1f}x "
            f"EU Taxonomy-aligned CapEx ({facts.taxonomy_aligned_capex_m:.1f}m)."
        ),
        ratio=ratio,
    )


def _check_icp_band(facts: ClimateFinancialFacts) -> MathFinding | None:
    if facts.icp_eur is None:
        return None
    sev: MathSeverity = "PASS" if 20.0 <= facts.icp_eur <= 300.0 else "WARN"
    return MathFinding(
        rule_id="MATH_ICP_ETS_07",
        severity=sev,
        detail=f"Internal carbon price {facts.icp_eur:.1f} EUR/tCO2e ({'within' if sev == 'PASS' else 'outside'} 20-300 EUR/t band).",
    )


def _check_scale_unit(facts: ClimateFinancialFacts) -> MathFinding | None:
    pairs = [
        ("scope1", facts.scope1_summary, facts.scope1_detail),
        ("revenue", facts.fs_revenue_m, facts.taxonomy_turnover_denom_m),
        ("capex", facts.fs_capex_m, facts.taxonomy_capex_denom_m),
    ]
    checked_any = False
    for label, a, b in pairs:
        if a is None or b is None or a <= 0 or b <= 0:
            continue
        checked_any = True
        factor = max(a, b) / min(a, b)
        if 500.0 <= factor <= 2000.0:
            return MathFinding(
                rule_id="MATH_SCALE_UNIT_08",
                severity="CRITICAL",
                detail=f"Likely 1000x unit/scale slip on {label}: {a:g} vs {b:g} (ratio {factor:.1f}x).",
                ratio=round(factor, 1),
            )
    if not checked_any:
        return None
    return MathFinding(
        rule_id="MATH_SCALE_UNIT_08",
        severity="PASS",
        detail="No 1000x scale/unit discrepancies detected across paired climate and financial metrics.",
    )


def run_climate_math_checks(facts: ClimateFinancialFacts) -> list[MathFinding]:
    """Run all applicable deterministic climate-accounting cross-reconciliation checks."""
    checks = (
        _check_scope_additivity,
        _check_taxonomy_revenue,
        _check_taxonomy_capex_ratio,
        _check_icp_band,
        _check_scale_unit,
    )
    return [res for fn in checks if (res := fn(facts)) is not None]
