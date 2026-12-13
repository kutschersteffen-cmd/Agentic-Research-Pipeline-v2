"""Deterministic climate-accounting cross-reconciliation checks (6 rules) & ESRS table normalizer.

Pure deterministic numeric verification with zero LLM calls:
1. MATH_SCOPE_ADD_01             — Scope 1 + Scope 2 + Scope 3 vs Total GHG additivity (<=2% PASS, <=10% WARN, >10% CRITICAL)
2. MATH_TAX_REV_02               — EU Taxonomy turnover denominator vs FS revenue (<=2% PASS, <=5% WARN, >5% CRITICAL)
3. MATH_TAX_CAPEX_04             — Management green CapEx / EU Taxonomy-aligned CapEx ratio (<=3.0 PASS, >3.0 WARN)
4. MATH_ICP_ETS_07               — Internal carbon price realism band (20.0 <= EUR/t <= 300.0 PASS, else WARN)
5. MATH_SCALE_UNIT_08            — 1000x unit/scale slip detection across paired climate/financial metrics (500x..2000x CRITICAL)
6. MATH_RESTATEMENT_ASYMMETRY_09 — Scope 1/2 restatement without matching Scope 3 restatement detection (WARN)
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel

from arp.schemas.common import TableSpan

MathSeverity = Literal["PASS", "WARN", "CRITICAL"]

_NUM_EXTRACT_RE = re.compile(r"[-+]?\d[\d,\s]*(?:\.\d+)?")
_EU_DEC_RE = re.compile(r"^\d{1,3}(?:\.\d{3})*,\d+$")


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

    scope12_restated: bool = False
    scope3_restated: bool = False
    restatement_reason: str | None = None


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


def _check_restatement_asymmetry(facts: ClimateFinancialFacts) -> MathFinding | None:
    if not facts.scope12_restated and not facts.scope3_restated:
        return None
    reason_suffix = f" ({facts.restatement_reason})" if facts.restatement_reason else ""
    if facts.scope12_restated and not facts.scope3_restated:
        return MathFinding(
            rule_id="MATH_RESTATEMENT_ASYMMETRY_09",
            severity="WARN",
            detail=(
                "Scope 1/2 emissions were restated for perimeter/M&A changes without matching Scope 3 "
                f"restatement, distorting YoY total GHG comparability{reason_suffix}."
            ),
        )
    return MathFinding(
        rule_id="MATH_RESTATEMENT_ASYMMETRY_09",
        severity="PASS",
        detail=f"Boundary restatement applied consistently across Scope 1/2 and Scope 3{reason_suffix}.",
    )


def _parse_number(raw: str) -> float | None:
    cleaned = raw.strip().replace("\u00a0", " ")
    if not cleaned or "%" in cleaned:
        return None
    if _EU_DEC_RE.match(cleaned):
        cleaned = cleaned.replace(".", "").replace(",", ".")
    m = _NUM_EXTRACT_RE.search(cleaned)
    if not m:
        return None
    token = m.group(0).replace(" ", "").replace(",", "")
    try:
        return float(token)
    except ValueError:
        return None


def _ghg_unit_multiplier_to_mt(label: str) -> float:
    low = label.lower()
    if "mtco" in low or "million t" in low or "mt " in low:
        return 1.0
    if "ktco" in low or "thousand t" in low or "kt " in low:
        return 1e-3
    if "tco2" in low or "tons" in low or "tonnes" in low:
        return 1e-6
    return 1.0


def _pick_latest_year_value(row_cells: list[tuple[str | None, float]]) -> float | None:
    if not row_cells:
        return None
    year_tagged = []
    for col, val in row_cells:
        ym = re.search(r"\b(202[0-9])\b", col or "")
        if ym:
            year_tagged.append((int(ym.group(1)), val))
    if year_tagged:
        year_tagged.sort(key=lambda item: item[0], reverse=True)
        return year_tagged[0][1]
    return row_cells[0][1]


def _classify_ghg_row(low: str) -> str | None:
    if "gross scope 1" in low or ("scope 1" in low and "scope 2" not in low and "%" not in low):
        return "scope1_mt"
    if "scope 2" in low and "market" in low and "%" not in low:
        return "scope2_mt"
    if "scope 2" in low and "location" in low and "%" not in low:
        return "scope2_loc"
    if ("total" in low or "gross" in low) and "scope 3" in low and "%" not in low:
        return "scope3_mt"
    if "total ghg" in low and "location" not in low and "%" not in low:
        return "total_ghg_mt"
    if "aligned" in low and "capex" in low:
        return "taxonomy_aligned_capex_m"
    return None


_YEAR_RE = re.compile(r"(?<!\d)20\d\d(?!\d)")
_RANGE_TAIL_RE = re.compile(r"[/\-\u2013]\d")
# Tried in this order within one text, the first group with a hit decides (so "ktCO2e" is not read as "tCO2e"). Words are bounded;
# "Mt" is megatonnes only in that exact case and "MTCO2e" is US metric tons, so a lone "mt" names no unit.
_UNIT_TERMS = (
    (1.0, re.compile(r"(?i:\bmillion\b|\bmegatonnes?\b|\bmio\b|\bmn\b|\bmln\b)|\bMt(?:\s?CO|\b)")),
    (0.001, re.compile(r"(?i:\bthousand\b|\bkilotonnes?\b|\bkilo ton|\btsd\b|'000 t|\b000 t|\bkt\s?CO|\bkt\b)")),
    (0.000001, re.compile(r"(?i:\bt\s?CO2|\btonnes\b|\btons\b|\(t\))|\bMTCO")),
)
_INTENSITY_TABLE = re.compile(r"intensity|\bper\b", re.I)
_NOT_AN_ABSOLUTE_ROW = re.compile(r"intensity|\bper\b|/", re.I)
_NOT_A_YEAR_COLUMN = re.compile(r"%|\bchange\b|\bvs\.?\b|\u0394|\bdelta\b|\byoy\b", re.I)
_AMBIGUOUS_NUMBER = re.compile(r"^\d{1,3}[.,]\d{3}$")  # "2,500" is 2500 in English and 2.5 in German: never guessed
_GHG_KEYS = {"scope1_mt": "scope1_mt", "scope2_mt": "scope2_mt", "scope2_loc": "scope2_mt", "scope3_mt": "scope3_mt"}


def _named_unit_to_mt(text: str) -> float | None:
    return next((mult for mult, pattern in _UNIT_TERMS if pattern.search(text)), None)


def _column_year(col_label: str | None) -> int | None:
    """The one calendar year a column header names; `2023/24`, `2023-24`, two years, a change column or none give None."""
    label = col_label or ""
    years = list(_YEAR_RE.finditer(label))
    if len(years) != 1 or _RANGE_TAIL_RE.match(label[years[0].end() :]) or _NOT_A_YEAR_COLUMN.search(label):
        return None
    return int(years[0].group(0))


def ghg_values_by_year(text: str, tables: list[TableSpan]) -> dict[str, dict[int, float]]:
    """Scope 1, 2 (market-based, else location-based) and 3 per year in MtCO2e from GHG tables.
    A cell counts only with a single-year column header and a unit named in its row label, caption or unit note;
    the unit is never guessed from the size of the number. The first table, then the first row, wins a clash."""
    by_kind: dict[str, dict[int, float]] = {}
    for table in tables:
        if _INTENSITY_TABLE.search(f"{table.caption} {table.unit_note}"):
            continue
        for cell in table.cells:
            row = cell.row_label or ""
            kind = _classify_ghg_row(row.lower())
            year = _column_year(cell.col_label)
            if kind not in _GHG_KEYS or year is None or _NOT_AN_ABSOLUTE_ROW.search(row):
                continue
            mult = next((m for t in (row, table.caption, table.unit_note) if (m := _named_unit_to_mt(t or "")) is not None), None)
            raw = text[cell.char_start : cell.char_end].strip()
            value = None if _AMBIGUOUS_NUMBER.match(raw) else _parse_number(raw)
            if mult is None or value is None:
                continue
            by_kind.setdefault(kind, {}).setdefault(year, round(value * mult, 9))
    out: dict[str, dict[int, float]] = {}
    for kind, key in _GHG_KEYS.items():  # scope2_mt (market) before scope2_loc, so a market value wins per year
        for year, value in by_kind.get(kind, {}).items():
            out.setdefault(key, {}).setdefault(year, value)
    return out


def extract_climate_facts_from_tables(text: str, tables: list[TableSpan]) -> ClimateFinancialFacts:
    """Deterministically normalize ESRS E1-6 GHG & EU Taxonomy TableSpan cells into ClimateFinancialFacts."""
    found: dict[str, float] = {}
    for table in tables:
        caption = table.caption or ""
        rows: dict[str, list[tuple[str | None, float]]] = {}
        for cell in table.cells:
            if not cell.row_label:
                continue
            val = _parse_number(text[cell.char_start : cell.char_end])
            if val is None:
                continue
            rows.setdefault(cell.row_label, []).append((cell.col_label, val))
        for rlabel, rvals in rows.items():
            key = _classify_ghg_row(rlabel.lower())
            if key is None or key in found:
                continue
            picked = _pick_latest_year_value(rvals)
            if picked is None:
                continue
            if key.endswith("_mt") or key == "scope2_loc":
                mult = _ghg_unit_multiplier_to_mt(f"{rlabel} {caption}")
                if mult == 1.0 and picked > 5000.0:
                    mult = 1e-6 if picked > 500_000.0 else 1e-3
                found[key] = round(picked * mult, 4)
            else:
                found[key] = round(picked, 2)

    scope2 = found.get("scope2_mt") if "scope2_mt" in found else found.get("scope2_loc")
    return ClimateFinancialFacts(
        scope1_mt=found.get("scope1_mt"),
        scope2_mt=scope2,
        scope3_mt=found.get("scope3_mt"),
        total_ghg_mt=found.get("total_ghg_mt"),
        taxonomy_aligned_capex_m=found.get("taxonomy_aligned_capex_m"),
    )


def run_climate_math_checks(facts: ClimateFinancialFacts) -> list[MathFinding]:
    """Run all applicable deterministic climate-accounting cross-reconciliation checks."""
    checks = (
        _check_scope_additivity,
        _check_taxonomy_revenue,
        _check_taxonomy_capex_ratio,
        _check_icp_band,
        _check_scale_unit,
        _check_restatement_asymmetry,
    )
    return [res for fn in checks if (res := fn(facts)) is not None]
