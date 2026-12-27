"""The answer to a valuation request: value today, value with the effects, what each effect does, and what to doubt."""
from __future__ import annotations

from collections.abc import Callable, Sequence

from pydantic import BaseModel

from arp.core.valuation.discounting import Discounted, discount
from arp.core.valuation.lines import YearCashFlow
from arp.core.valuation.request import CashFlowEffect, ValueCompanyRequest

DECIMALS = 4
HIGH_TERMINAL_SHARE_PCT = 75
GROWTH_BOUNDS_PCT = (-50.0, 100.0)


class CompanyValue(BaseModel):
    years: list[YearCashFlow]
    value_of_forecast: float
    value_of_terminal: float
    terminal_share_pct: float | None
    enterprise_value: float
    equity_value: float | None
    value_per_share: float | None


class EffectValue(BaseModel):
    """What one effect does to the enterprise value on its own, and at both ends of its range."""

    cause: str
    line: str
    basis: str
    source: str | None
    value_change: float
    value_change_range: tuple[float, float] | None


class ValueCompanyResponse(BaseModel):
    unit: str
    wacc_pct: float
    before: CompanyValue
    after: CompanyValue | None  # None without effects
    value_change: float | None
    value_change_pct: float | None
    value_change_range: tuple[float, float] | None  # every ranged effect at its worse or better end
    effects: list[EffectValue]
    joint_change: float | None  # the part of value_change that only the effects together explain
    implied_revenue_growth_pct: float | None  # the yearly growth that explains market_enterprise_value
    warnings: list[str]


def value_company(req: ValueCompanyRequest) -> ValueCompanyResponse:
    before = discount(req, [])
    after = discount(req, req.effects) if req.effects else None
    change = after.enterprise_value - before.enterprise_value if after else None
    effects = [_effect_value(req, e, before.enterprise_value) for e in req.effects]
    implied = _implied_growth(req)
    return _rounded(ValueCompanyResponse(
        unit=req.figures.unit, wacc_pct=req.base_wacc_pct, before=_company_value(req, before),
        after=_company_value(req, after) if after else None, value_change=change,
        value_change_pct=100 * change / before.enterprise_value if change is not None and before.enterprise_value > 0 else None,
        value_change_range=_joint_range(req, before.enterprise_value), effects=effects,
        joint_change=change - sum(e.value_change for e in effects) if change is not None else None,
        implied_revenue_growth_pct=implied, warnings=_warnings(req, before, after, implied)))


def _company_value(req: ValueCompanyRequest, found: Discounted) -> CompanyValue:
    value, figures = found.enterprise_value, req.figures
    equity = value - figures.net_debt if figures.net_debt is not None else None
    return CompanyValue(
        years=found.rows, value_of_forecast=found.value_of_forecast, value_of_terminal=found.value_of_terminal,
        terminal_share_pct=100 * found.value_of_terminal / value if value > 0 else None, enterprise_value=value, equity_value=equity,
        value_per_share=equity / figures.shares if equity is not None and figures.shares else None)


def _at(effect: CashFlowEffect, change: float) -> CashFlowEffect:
    return effect.model_copy(update={"change": change})


def _effect_value(req: ValueCompanyRequest, effect: CashFlowEffect, before: float) -> EffectValue:
    def change_in_value(change: float) -> float:
        return discount(req, [_at(effect, change)]).enterprise_value - before

    return EffectValue(
        cause=effect.cause, line=effect.line, basis=effect.basis, source=effect.source, value_change=change_in_value(effect.change),
        value_change_range=_ends(effect, change_in_value))


def _ends(effect: CashFlowEffect, change_in_value: Callable[[float], float]) -> tuple[float, float] | None:
    if effect.change_range is None:
        return None
    low, high = sorted(change_in_value(c) for c in effect.change_range)
    return low, high


def _joint_range(req: ValueCompanyRequest, before: float) -> tuple[float, float] | None:
    """All ranged effects at the end that lowers the value, then all at the end that raises it."""
    if not any(e.change_range for e in req.effects):
        return None

    def value(effects: Sequence[CashFlowEffect]) -> float:
        return discount(req, effects).enterprise_value

    worst, best = [], []
    for effect in req.effects:
        ends = sorted(effect.change_range or (effect.change,), key=lambda change: value([_at(effect, change)]))
        worst.append(_at(effect, ends[0]))
        best.append(_at(effect, ends[-1]))
    return value(worst) - before, value(best) - before


def _implied_growth(req: ValueCompanyRequest) -> float | None:
    """The one yearly growth rate over the forecast that gives the market's enterprise value; None when no rate does."""
    if req.market_enterprise_value is None:
        return None

    def gap(growth: float) -> float:
        return discount(req.model_copy(update={"revenue_growth_pct": [growth]}), []).enterprise_value - req.market_enterprise_value

    low, high = GROWTH_BOUNDS_PCT
    rising = gap(high) > gap(low)
    if gap(low) * gap(high) > 0:
        return None
    for _ in range(60):
        middle = (low + high) / 2
        if (gap(middle) > 0) == rising:
            high = middle
        else:
            low = middle
    return (low + high) / 2


def _warnings(req: ValueCompanyRequest, before: Discounted, after: Discounted | None, implied: float | None) -> list[str]:
    share = 100 * before.value_of_terminal / before.enterprise_value if before.enterprise_value > 0 else 0
    risk_free = req.capital_cost.risk_free_rate_pct if req.capital_cost else None
    rows = [*before.rows, *(after.rows if after else [])]
    assumed = [e.cause for e in req.effects if e.basis == "assumption"]
    found = [
        (share > HIGH_TERMINAL_SHARE_PCT, f"{share:.0f} pct of the value lies after the forecast"),
        (risk_free is not None and req.terminal_growth_pct > risk_free, "terminal growth is above the risk-free rate"),
        (any(row.operating_income < 0 for row in rows), "a loss year pays no tax here; later use of the loss is not counted"),
        (before.enterprise_value <= 0, "the cash flows give no positive value, so changes in pct are left out"),
        (bool(assumed), "assumed, not measured: " + ", ".join(dict.fromkeys(assumed))),
        (req.market_enterprise_value is not None and implied is None, "no growth between -50 and 100 pct explains the market value"),
    ]
    return [text for applies, text in found if applies]


def _rounded(answer: ValueCompanyResponse) -> ValueCompanyResponse:
    def cut(value):
        if isinstance(value, float):
            return round(value, DECIMALS) + 0.0  # + 0.0 turns -0.0 into 0.0
        if isinstance(value, dict):
            return {k: cut(v) for k, v in value.items()}
        return [cut(v) for v in value] if isinstance(value, list | tuple) else value

    return ValueCompanyResponse.model_validate(cut(answer.model_dump()))
