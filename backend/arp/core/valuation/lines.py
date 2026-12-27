"""From a company's figures and the effects to its cash flow lines, year by year.

Without effects every line keeps its share of revenue. Costs rise with volume but not with price: that is what makes a
price effect different from a volume effect."""
from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel

from arp.core.valuation.request import COST_LINES, CashFlowEffect, CompanyFigures, ValueCompanyRequest


class YearCashFlow(BaseModel):
    year: int
    revenue: float
    material_cost: float
    energy_cost: float
    other_cost: float
    depreciation: float
    operating_income: float
    tax: float
    capex: float
    working_capital: float
    working_capital_increase: float
    free_cash_flow: float
    wacc_pct: float

    @property
    def income_after_tax(self) -> float:
        return self.operating_income - self.tax


def forecast(req: ValueCompanyRequest, effects: Sequence[CashFlowEffect]) -> list[YearCashFlow]:
    """The forecast years and, as last row, the first year of the terminal value."""
    rows: list[YearCashFlow] = []
    growth_index, working_capital = 1.0, req.figures.working_capital
    for year in range(1, req.years + 2):
        growth = _growth(req, year)
        growth_index *= 1 + growth / 100
        row = _year(req, [e for e in effects if e.active(year)], year, growth_index, working_capital)
        rows.append(row)
        working_capital = row.working_capital
    return rows


def _growth(req: ValueCompanyRequest, year: int) -> float:
    if year > req.years:
        return req.terminal_growth_pct
    return req.revenue_growth_pct[min(year, len(req.revenue_growth_pct)) - 1]


def _year(req: ValueCompanyRequest, active: Sequence[CashFlowEffect], year: int, growth_index: float,
          working_capital_before: float) -> YearCashFlow:
    figures = req.figures
    volume = _factor(active, "volume")
    costs, passed_on = {}, 0.0
    for line in COST_LINES:
        planned = _cost_at_volume(figures, line, volume) * growth_index
        extras = [_extra(e, planned) for e in active if e.line == line]
        costs[line] = planned + sum(extras)
        passed_on += sum(x * e.pass_through(year) for x, e in zip(extras, [e for e in active if e.line == line], strict=True))
    revenue = figures.revenue * growth_index * volume * _factor(active, "price") + passed_on
    depreciation, planned_capex = figures.depreciation * growth_index, figures.capex * growth_index
    capex = planned_capex + sum(_extra(e, planned_capex) for e in active if e.line == "capex")
    working_capital = figures.working_capital / figures.revenue * revenue * _factor(active, "working_capital")
    operating_income = revenue - sum(costs.values()) - depreciation
    tax = max(operating_income, 0) * (figures.tax_rate_pct + _points(active, "tax_rate")) / 100
    increase = working_capital - working_capital_before
    return YearCashFlow(
        year=year, revenue=revenue, **costs, depreciation=depreciation, operating_income=operating_income, tax=tax, capex=capex,
        working_capital=working_capital, working_capital_increase=increase,
        free_cash_flow=operating_income - tax + depreciation - capex - increase,
        wacc_pct=req.base_wacc_pct + _points(active, "wacc"))


def _cost_at_volume(figures: CompanyFigures, line: str, volume: float) -> float:
    cost = getattr(figures, line) or 0.0
    moving = figures.other_cost_variable_pct / 100 if line == "other_cost" else 1.0
    return cost * (1 + moving * (volume - 1))


def _extra(effect: CashFlowEffect, planned: float) -> float:
    return effect.change if effect.unit == "amount" else planned * effect.change / 100


def _factor(active: Sequence[CashFlowEffect], line: str) -> float:
    factor = 1.0
    for effect in active:
        if effect.line == line:
            factor *= 1 + effect.change / 100
    return factor


def _points(active: Sequence[CashFlowEffect], line: str) -> float:
    return sum(e.change for e in active if e.line == line)
