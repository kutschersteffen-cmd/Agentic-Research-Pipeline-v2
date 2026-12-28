"""The figures a valuation starts from, worked out from one company's stored figures of one fiscal year (spec valuation).

What is not stored, or misleads, is named in `missing` and never estimated. Banks and insurers state no current assets, so they come back
without figures, which is right: valuing cash flows does not fit them."""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from pydantic import BaseModel, Field

from arp.core.auth import Principal
from arp.core.fiscal_year import fiscal_year_of
from arp.platform.semantic import registry
from arp.platform.semantic.key_figure_values import amount
from arp.platform.semantic.key_figures import STORED
from arp.platform.semantic.ports import StoredFact
from arp.platform.semantic.query_engine import SemanticQueryError, _catalog, _company_refs, _gather, _Picked, _whole_company
from arp.platform.semantic.trust import DEFAULT_TRUST_FLOOR

HIGH_WORKING_CAPITAL_PCT = 50  # of revenue; above it the line often holds something else, such as a business that is being sold
SAME_END_DAYS = 7
HIGHEST_TAX_RATE_PCT = 50  # above it a one-off charge or a very small profit sets the rate, not the tax system
_NAMES = {k: STORED[k] for k in ("revenue", "operating_income", "depreciation", "capex", "income_tax", "income_before_tax", "current_assets",
                                 "current_liabilities", "total_debt", "net_debt", "interest_expense")} | {"short_term_debt": "Short-term debt", "shares": "Diluted shares"}  # fmt: skip
_NEEDS = {  # input of the valuation -> the stored figures behind it
    "other_cost": ("revenue", "operating_income", "depreciation"), "depreciation": ("depreciation",), "capex": ("capex",),
    "working_capital": ("current_assets", "total_debt", "net_debt", "current_liabilities", "short_term_debt"),
    "tax_rate_pct": ("income_tax", "income_before_tax"), "net_debt": ("net_debt",), "shares": ("shares",),
}  # fmt: skip


class ValuationFiguresRequest(BaseModel):
    company_id: str
    fiscal_year: int | None = Field(None, description="The year the fiscal year ends in; left out, the newest one.")


class StoredFigure(BaseModel):
    figure: str
    value: float
    unit: str | None
    period_end: str


class ValuationFiguresResponse(BaseModel):
    company: str
    period_end: str | None = None
    figures: dict[str, float | str] = {}  # `figures` of value_company, as far as they are safe
    missing: list[str] = []  # what a valuation still needs, and why: "tax_rate_pct: Income before tax is not stored"
    notes: list[str] = []  # a figure that stands in for another
    stored: list[StoredFigure] = []  # what the figures are worked out from


def valuation_figures(req: ValuationFiguresRequest, who: Principal) -> ValuationFiguresResponse:
    uuids, _ = _company_refs([req.company_id])
    known = registry.get("EntityResolver").describe(uuids)
    if not known:
        raise SemanticQueryError(f"unknown company: {req.company_id}")
    company = known[uuids[0]].name
    keys = {name: key for key, name in _NAMES.items()}
    fields = {m.field_id: keys[m.name] for m in _catalog() if m.source_kind == "provider" and m.name in keys}
    facts = _whole_company(_Picked(_gather(uuids, fields, period_end=None, as_of=None), DEFAULT_TRUST_FLOOR, who).rows)
    by_year: dict[int, dict[str, dict[str, StoredFact]]] = defaultdict(lambda: defaultdict(dict))  # year -> source -> figure
    for f in sorted((f for f in facts if f.period_end), key=lambda f: f.period_end):
        by_year[fiscal_year_of(f.period_end)][f.source or ""][fields[f.field_id]] = f
    years = [y for y, sources in by_year.items() if req.fiscal_year in (None, y) and any("revenue" in s for s in sources.values())]
    if not years:
        return ValuationFiguresResponse(company=company, missing=["revenue: not stored"])
    answers = [_of_source(company, stored) for _, stored in sorted(by_year[max(years)].items()) if "revenue" in stored]
    return min(answers, key=lambda a: len(a.missing))


def _of_source(company: str, stored: dict[str, StoredFact]) -> ValuationFiguresResponse:
    """One year from one source, so that no input mixes two ways of counting."""
    end = date.fromisoformat(stored["revenue"].period_end[:10])
    stored = {k: f for k, f in stored.items() if abs((date.fromisoformat(f.period_end[:10]) - end).days) <= SAME_END_DAYS}
    value = {k: amount(f) for k, f in stored.items()}
    notes = []
    if "operating_income" not in value and {"income_before_tax", "interest_expense"} <= value.keys():
        value["operating_income"] = value["income_before_tax"] + value["interest_expense"]
        notes.append("Operating income is not stored; income before tax plus interest expense stands in, which contains other income")
    missing = {name: f"{_NAMES[gaps[0]]} is not stored" for name, needs in _NEEDS.items() if (gaps := [k for k in needs if k not in value])}
    found = {name: _INPUTS[name](value) for name in _NEEDS if name not in missing}
    if "tax_rate_pct" in found and (why := _no_tax_rate(value)):
        missing["tax_rate_pct"] = why
    for name in ("depreciation", "capex"):
        if found.get(name, 0) < 0:
            missing[name] = f"{_NAMES[name]} is stored as a negative amount"
    if value["revenue"] > 0 and abs(share := found.get("working_capital", 0) / value["revenue"] * 100) > HIGH_WORKING_CAPITAL_PCT:
        notes.append(f"Working capital is {share:.0f}% of revenue; check what it holds before you let it grow with revenue")
    if value["revenue"] <= 0:
        missing["revenue"] = "Revenue is zero or less"
    if found.get("other_cost", 0) < 0:
        missing["other_cost"] = "Operating income and depreciation are more than revenue"
    units = {f.canonical_unit or f.unit for k, f in stored.items() if k != "shares"}
    if len(units) > 1:
        missing["revenue"] = "the figures are stored in different units"
    figures = {"unit": " / ".join(sorted(filter(None, units))), "revenue": value["revenue"], **found}
    figures = {k: v for k, v in figures.items() if k not in missing}
    return ValuationFiguresResponse(
        company=company, period_end=stored["revenue"].period_end, figures=figures, missing=[f"{k}: {why}" for k, why in missing.items()],
        notes=notes,
        stored=[StoredFigure(figure=_NAMES[k], value=value[k], unit=f.canonical_unit or f.unit, period_end=f.period_end) for k, f in stored.items()])


_INPUTS = {
    "other_cost": lambda v: v["revenue"] - v["operating_income"] - v["depreciation"],
    "depreciation": lambda v: v["depreciation"],
    "capex": lambda v: v["capex"],
    # current assets without cash and short-term investments (together total debt - net debt), less current liabilities without short-term debt
    "working_capital": lambda v: v["current_assets"] - (v["total_debt"] - v["net_debt"]) - (v["current_liabilities"] - v["short_term_debt"]),
    "tax_rate_pct": lambda v: v["income_tax"] / v["income_before_tax"] * 100 if v["income_before_tax"] else 0.0,
    "net_debt": lambda v: v["net_debt"],
    "shares": lambda v: v["shares"],
}  # fmt: skip


def _no_tax_rate(value: dict[str, float]) -> str | None:
    if value["income_before_tax"] <= 0:
        return "the company made a loss before tax"
    rate = _INPUTS["tax_rate_pct"](value)
    return None if 0 <= rate <= HIGHEST_TAX_RATE_PCT else f"{rate:.0f}% of income before tax is a one-off, no rate to forecast with"
