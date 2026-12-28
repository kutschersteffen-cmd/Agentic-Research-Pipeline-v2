"""Enterprise value of a forecast: each year's cash flow at the end of its year, plus a terminal value.

After the forecast the company grows at one rate for ever. Growth is not free: it takes `growth / return on new capital` of
the income after tax. With a return equal to the WACC, growth beyond the first of those years adds nothing to the value."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from arp.core.valuation.lines import YearCashFlow, forecast
from arp.core.valuation.request import CashFlowEffect, ValueCompanyRequest


@dataclass(frozen=True)
class Discounted:
    rows: list[YearCashFlow]  # the forecast years, without the terminal year
    income_after_tax_terminal: float
    reinvestment_terminal: float
    value_of_forecast: float
    value_of_terminal: float

    @property
    def enterprise_value(self) -> float:
        return self.value_of_forecast + self.value_of_terminal


def discount(req: ValueCompanyRequest, effects: Sequence[CashFlowEffect]) -> Discounted:
    *rows, terminal = forecast(req, effects)
    factor, value_of_forecast = 1.0, 0.0
    for row in rows:
        factor /= 1 + row.wacc_pct / 100
        value_of_forecast += row.free_cash_flow * factor
    reinvestment = _terminal_reinvestment(req, effects, terminal)
    spread = (terminal.wacc_pct - req.terminal_growth_pct) / 100
    value_of_terminal = (terminal.income_after_tax - reinvestment) / spread * factor
    return Discounted(rows, terminal.income_after_tax, reinvestment, value_of_forecast, value_of_terminal)


def _terminal_reinvestment(req: ValueCompanyRequest, effects: Sequence[CashFlowEffect], terminal: YearCashFlow) -> float:
    """What growth costs for ever, plus permanent effects on capex, which earn no extra income. A loss that grows sets no cash free."""
    return_on_new_capital = req.terminal_return_on_new_capital_pct or terminal.wacc_pct
    for_growth = max(terminal.income_after_tax, 0) * req.terminal_growth_pct / return_on_new_capital
    if not any(e.line == "capex" for e in effects):
        return for_growth
    without = forecast(req, [e for e in effects if e.line != "capex"])[-1]
    return for_growth + terminal.capex - without.capex
