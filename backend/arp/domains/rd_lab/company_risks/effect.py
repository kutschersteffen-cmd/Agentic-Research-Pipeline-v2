"""The same change for every company that names a risk: what it does to operating income, free cash flow and company value.

A quick comparison, not a valuation: a company's own figures and five stated assumptions. How likely the change is, it does not say."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from arp.domains.rd_lab.company_risks.categories import BY_KEY, Line
from arp.domains.rd_lab.company_risks.contents import Change, Figures

TAX, COSTS_FOLLOWING_VOLUME, COST_OF_CAPITAL, GROWTH = 0.25, 0.7, 0.085, 0.02
FIGURES = ("operating_income", "capex", "long_term_debt", "free_cash_flow")  # taken from the company data besides revenue
OTHER_MODEL = ("Financials", "Real Estate")  # their cash flows need another calculation


class RiskShock(BaseModel):
    """Percent of the line; interest and cost of capital in points."""

    model_config = ConfigDict(extra="forbid")

    volume: Change = 0
    price: Change = 0
    costs: Change = 0
    capex: Change = 0
    interest: Change = 0
    wacc: Change = 0


# What a person sees first; every value can be changed on the screen.
FIRST: dict[Line, RiskShock] = {
    "price": RiskShock(price=-1), "volume": RiskShock(volume=-5), "costs": RiskShock(costs=1), "capex": RiskShock(capex=10),
    "wacc": RiskShock(interest=1, wacc=0.5), "tax_rate": RiskShock(), "none": RiskShock(),
}


def first_shock(key: str) -> RiskShock:
    return FIRST[BY_KEY[key].line] if key in BY_KEY else RiskShock()


class RiskShockEffect(BaseModel):
    """USD m a year; the shares are fractions. None: the company does not report what it takes."""

    revenue: float
    operating_income: float
    operating_income_share: float | None
    free_cash_flow: float | None
    value_share: float | None


def effect(figures: Figures, shock: RiskShock) -> RiskShockEffect | None:
    if figures.operating_income is None:
        return None
    volume, price, costs = shock.volume / 100, shock.price / 100, shock.costs / 100
    revenue = figures.revenue * (1 + volume) * (1 + price)
    expenses = (figures.revenue - figures.operating_income) * (1 + COSTS_FOLLOWING_VOLUME * volume) * (1 + costs)
    change = revenue - expenses - figures.operating_income
    cash = _free_cash_flow(figures, shock, change)
    return RiskShockEffect(
        revenue=revenue - figures.revenue, operating_income=change, free_cash_flow=cash, value_share=_value_share(figures, shock, cash),
        operating_income_share=change / figures.operating_income if figures.operating_income > 0 else None)


def _free_cash_flow(figures: Figures, shock: RiskShock, operating_income: float) -> float | None:
    if figures.free_cash_flow is None or (shock.capex and figures.capex is None) or (shock.interest and figures.long_term_debt is None):
        return None
    interest = (figures.long_term_debt or 0) * shock.interest / 100
    return (operating_income - interest) * (1 - TAX) - (figures.capex or 0) * shock.capex / 100


def _value_share(figures: Figures, shock: RiskShock, change: float | None) -> float | None:
    """Of a cash flow that grows at the same rate for ever, before and after."""
    rate = COST_OF_CAPITAL + shock.wacc / 100
    if change is None or not figures.free_cash_flow or figures.free_cash_flow < 0 or rate <= GROWTH:
        return None
    return (figures.free_cash_flow + change) / figures.free_cash_flow * (COST_OF_CAPITAL - GROWTH) / (rate - GROWTH) - 1
