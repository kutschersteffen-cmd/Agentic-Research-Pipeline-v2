"""The inputs of a valuation and every reason to refuse one. A request that validates can always be calculated."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Line = Literal["price", "volume", "material_cost", "energy_cost", "other_cost", "capex", "working_capital", "tax_rate", "wacc"]
Unit = Literal["pct", "amount", "points"]

COST_LINES = ("material_cost", "energy_cost", "other_cost")
UNITS: dict[str, tuple[str, ...]] = {
    "price": ("pct",), "volume": ("pct",), "working_capital": ("pct",), "capex": ("pct", "amount"),
    **dict.fromkeys(COST_LINES, ("pct", "amount")), "tax_rate": ("points",), "wacc": ("points",),
}

Share = Annotated[float, Field(ge=0, le=100)]
Growth = Annotated[float, Field(gt=-100, le=100)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class CompanyFigures(_Strict):
    """The last reported year, all amounts in one currency and unit (`unit`, e.g. "EUR m")."""

    unit: str = Field(min_length=1, max_length=20)
    revenue: float = Field(gt=0)
    material_cost: float | None = Field(default=None, ge=0, description="Leave out when not reported; it is then part of other_cost.")
    energy_cost: float | None = Field(default=None, ge=0, description="Leave out when not reported; it is then part of other_cost.")
    other_cost: float = Field(ge=0, description="Operating costs without depreciation and without the costs given above.")
    other_cost_variable_pct: Share = Field(default=0, description="Share of other_cost that moves with sales volume.")
    depreciation: float = Field(ge=0)
    capex: float = Field(ge=0)
    working_capital: float = Field(description="Inventories plus receivables minus payables; negative is allowed.")
    tax_rate_pct: Share
    net_debt: float | None = Field(default=None, description="Debt and finance leases minus cash; needed for the equity value. "
                                   "Leave operating leases out when their rent is an operating cost (US GAAP).")
    shares: float | None = Field(default=None, gt=0, description="Shares in the unit's multiple, e.g. millions for EUR m.")


class CapitalCost(_Strict):
    """What a WACC is built from. ARP holds no market values, so `debt_share_pct` is a share the person gives or an assumption."""

    risk_free_rate_pct: float
    beta: float = Field(description="Levered beta: it already contains the company's debt.")
    equity_risk_premium_pct: float = Field(ge=0)
    credit_spread_pct: float = Field(ge=0)
    debt_share_pct: Share

    def wacc_pct(self, tax_rate_pct: float) -> float:
        equity = self.risk_free_rate_pct + self.beta * self.equity_risk_premium_pct
        debt = (self.risk_free_rate_pct + self.credit_spread_pct) * (1 - tax_rate_pct / 100)
        return equity + self.debt_share_pct / 100 * (debt - equity)


class CashFlowEffect(_Strict):
    """One effect on one line. Without `end_year` it is permanent and goes into the terminal value."""

    cause: str = Field(min_length=1, max_length=120, description="What happens, e.g. 'copper price'. Same cause, same text.")
    line: Line
    change: float = Field(description="Signed change against the forecast without the effect.")
    unit: Unit = Field(description="pct of the line, amount per year in the figures' unit, or points for tax_rate and wacc.")
    change_range: tuple[float, float] | None = Field(default=None, description="Lowest and highest plausible change.")
    pass_through_pct: list[Annotated[float, Field(ge=0, le=200)]] = Field(
        default_factory=lambda: [0.0], min_length=1, max_length=30,
        description="Share of the extra cost customers pay, one value per year from start_year; the last one stays.")
    start_year: int = Field(default=1, ge=1, le=30)
    end_year: int | None = Field(default=None, ge=1, le=30, description="Last year of a temporary effect; leave out when permanent.")
    basis: Literal["evidence", "assumption"]
    source: str | None = Field(default=None, max_length=500, description="Study, filing or data set; required for evidence.")

    @model_validator(mode="after")
    def _fits(self) -> CashFlowEffect:
        if self.unit not in UNITS[self.line]:
            raise ValueError(f"{self.line} takes a change in {' or '.join(UNITS[self.line])}, not {self.unit}")
        if any(self.pass_through_pct) and self.line not in COST_LINES:
            raise ValueError(f"pass_through_pct only fits a cost line, not {self.line}")
        if self.basis == "evidence" and not (self.source or "").strip():
            raise ValueError(f"effect '{self.cause}' is marked as evidence but names no source")
        if self.end_year is not None and self.end_year < self.start_year:
            raise ValueError(f"effect '{self.cause}' ends before it starts")
        if self.change_range and self.change_range[0] > self.change_range[1]:
            raise ValueError(f"effect '{self.cause}': change_range takes the lower value first")
        if self.change_range and not self.change_range[0] <= self.change <= self.change_range[1]:
            raise ValueError(f"effect '{self.cause}': change lies outside change_range")
        if self.unit == "pct" and min((self.change, *(self.change_range or ()))) < -100:
            raise ValueError(f"effect '{self.cause}': a line cannot fall by more than 100 pct")
        return self

    def active(self, year: int) -> bool:
        return self.start_year <= year and (self.end_year is None or year <= self.end_year)

    def pass_through(self, year: int) -> float:
        step = min(year - self.start_year, len(self.pass_through_pct) - 1)
        return self.pass_through_pct[step] / 100


class ValueCompanyRequest(_Strict):
    figures: CompanyFigures
    years: int = Field(default=5, ge=1, le=30, description="Length of the forecast before the terminal value.")
    revenue_growth_pct: list[Growth] = Field(min_length=1, max_length=30, description="One value per year; the last one stays.")
    terminal_growth_pct: float = Field(default=0, ge=-10, le=10)
    terminal_return_on_new_capital_pct: float | None = Field(
        default=None, gt=0, description="Return on investments after the forecast; left out, they earn exactly the WACC.")
    wacc_pct: float | None = Field(default=None, gt=0, le=50)
    capital_cost: CapitalCost | None = Field(default=None, description="Give this or wacc_pct, not both.")
    effects: list[CashFlowEffect] = Field(default_factory=list, max_length=20)

    @property
    def base_wacc_pct(self) -> float:
        if self.wacc_pct is not None:
            return self.wacc_pct
        assert self.capital_cost is not None  # checked by _computable
        return self.capital_cost.wacc_pct(self.figures.tax_rate_pct)

    @model_validator(mode="after")
    def _computable(self) -> ValueCompanyRequest:
        if (self.wacc_pct is None) == (self.capital_cost is None):
            raise ValueError("give either wacc_pct or capital_cost")
        for effect in self.effects:
            self._check_timing(effect)
            self._check_line(effect)
        if len(self.revenue_growth_pct) > self.years:
            raise ValueError(f"revenue_growth_pct has more values than the {self.years} forecast years")
        if (earned := self.terminal_return_on_new_capital_pct) is not None and earned <= self.terminal_growth_pct:
            raise ValueError("terminal_return_on_new_capital_pct must stay above terminal_growth_pct: growth would cost more than the company earns")
        self._check_counted_once()
        self._check_rates()
        return self

    def _check_timing(self, effect: CashFlowEffect) -> None:
        if effect.start_year + len(effect.pass_through_pct) - 1 > self.years:
            raise ValueError(f"effect '{effect.cause}' is not settled within the {self.years} forecast years")
        # the year after a temporary effect still carries the return of working capital, so it must lie in the forecast
        if effect.end_year is not None and effect.end_year >= self.years:
            raise ValueError(f"temporary effect '{effect.cause}' must end before forecast year {self.years}; add years")

    def _check_line(self, effect: CashFlowEffect) -> None:
        if effect.line in ("material_cost", "energy_cost") and getattr(self.figures, effect.line) is None:
            raise ValueError(f"effect '{effect.cause}' needs the company's {effect.line}")
        if effect.unit == "amount" and min((effect.change, *(effect.change_range or ()))) < -getattr(self.figures, effect.line):
            raise ValueError(f"effect '{effect.cause}': {effect.line} cannot fall by more than it is")

    def _check_counted_once(self) -> None:
        in_risk = {_key(e.cause) for e in self.effects if e.line == "wacc"}
        for effect in self.effects:
            if effect.line != "wacc" and _key(effect.cause) in in_risk:
                raise ValueError(f"'{effect.cause}' is counted twice: in the cash flows and in the wacc")

    def _check_rates(self) -> None:
        for points in _reachable_points(self.effects, "tax_rate", self.years):
            if not 0 <= self.figures.tax_rate_pct + points <= 100:
                raise ValueError("the effects move the tax rate out of 0 to 100 pct")
        for points in _reachable_points(self.effects, "wacc", self.years):
            if self.base_wacc_pct + points <= max(self.terminal_growth_pct, 0):
                raise ValueError("the wacc must stay above terminal_growth_pct and above 0")


def _key(cause: str) -> str:
    return " ".join(cause.casefold().split())


def _reachable_points(effects: Sequence[CashFlowEffect], line: str, years: int) -> list[float]:
    """The lowest and highest sum of points on `line` in any year, over the ranges of its effects, also when one works alone."""
    on_line = [e for e in effects if e.line == line]
    points = [0.0]
    for year in range(1, years + 1):
        ends = [(e.change, *(e.change_range or ())) for e in on_line if e.active(year)]
        points += [sum(min(0, *end) for end in ends), sum(max(0, *end) for end in ends)]
    return points
