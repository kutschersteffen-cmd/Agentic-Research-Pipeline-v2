"""The watch over a finished folder: which assumptions are held against new reports, what a reading means, and what a person decides.

The model finds passages and copies numbers (`watch_agent.py`); the comparison with the limits is made here."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from arp.core.valuation.request import CashFlowEffect
from arp.domains.rd_lab.research_folder.contents import CompanyCase

Kind = Literal["growth", "tax_rate", "net_debt", "judged"]
Verdict = Literal["holds", "against", "silent"]
WatchState = Literal["holds", "early", "against", "silent"]
Choice = Literal["change", "keep", "end"]
Role = Literal["now", "before", "debt", "cash", "rate"]
NUMBERS_OF: dict[Kind, tuple[Role, ...]] = {"growth": ("now", "before"), "tax_rate": ("rate",), "net_debt": ("debt", "cash"), "judged": ()}
_POINTS, _DEBT_PCT = 10, 25  # how far a number may move before it speaks against the assumption, until a person says otherwise
_LINES = {"price": "the selling price", "volume": "volume", "material_cost": "material cost", "energy_cost": "energy cost", "other_cost": "other cost",
          "capex": "capital expenditure", "working_capital": "working capital", "tax_rate": "the tax rate", "wacc": "the cost of capital"}  # fmt: skip


class WatchItem(BaseModel):
    """One assumption of step 4. A judged one has no limits: the model says whether the report speaks for or against it."""

    id: str
    company: str
    name: str
    assumed: str
    kind: Kind
    expected: float | None = None
    low: float | None = None
    high: float | None = None


class Amount(BaseModel):
    """A number as the report writes it, in the figures' unit or in percent, with the row or sentence it stands in."""

    role: Role
    label: str
    value: float
    row: str


class Reading(BaseModel):
    verdict: Verdict
    announced: bool = Field(default=False, description="The report announces something that will move the assumption.")
    summary: str
    why: str = ""
    quote: str = ""
    numbers: list[Amount] = Field(default_factory=list)
    value: float | None = Field(default=None, description="What the limits are held against, in percent. Code calculates it.")


class WatchReport(BaseModel):
    accession: str
    company: str
    form: str
    period_end: str | None
    filed_at: str
    url: str


class ReadReport(WatchReport):
    readings: dict[str, Reading]
    left_out: list[str] = Field(default_factory=list)
    read_at: datetime
    read_by: str


class Decision(BaseModel):
    choice: Choice
    reason: str
    by: str
    at: datetime
    reports: list[str] = Field(description="The newest report of each company the person saw.")


class WatchRun(BaseModel):
    state: Literal["running", "stopped", "failed"]
    started_by: str
    started_at: datetime
    message: str = ""


class Watch(BaseModel):
    assumptions_version: int
    since: datetime = Field(description="When the assumptions were saved: the figures come from the annual report that was the newest then.")
    items: list[WatchItem]
    reports: list[ReadReport] = Field(default_factory=list, description="Oldest first.")
    unread: list[WatchReport] = Field(default_factory=list, description="Filed, but not read yet.")
    not_watched: list[str] = Field(default_factory=list, description="Companies without reports at the SEC, with the reason.")
    decisions: list[Decision] = Field(default_factory=list, description="Newest first.")
    ended: bool = False
    run: WatchRun | None = None


Limits = dict[str, tuple[Annotated[float, Field(allow_inf_nan=False)], Annotated[float, Field(allow_inf_nan=False)]]]


def items_of(cases: list[CompanyCase]) -> list[WatchItem]:
    return [item for number, case in enumerate(cases, start=1) for item in _items_of(case, f"c{number}")]


def _items_of(case: CompanyCase, prefix: str) -> list[WatchItem]:
    figures, effects = case.valuation.figures, case.valuation.effects
    growth, tax = round(case.valuation.revenue_growth_pct[0], 1), round(figures.tax_rate_pct, 1)

    def item(key: str, name: str, assumed: str, kind: Kind = "judged", expected: float | None = None,
             limits: tuple[float | None, float | None] = (None, None)) -> WatchItem:
        return WatchItem(id=f"{prefix}-{key}", company=case.company, name=name, assumed=assumed, kind=kind, expected=expected, low=limits[0], high=limits[1])

    items = [item(f"e{n}", *_effect(e)) for n, e in enumerate(effects, start=1)]
    if not any(e.line == "volume" for e in effects):
        items.append(item("volume", "Customers do not buy less", "No change in volume"))
    items.append(item("growth", "Revenue grows as assumed", f"{growth:g} % in year 1", "growth", growth, (round(growth - _POINTS, 1), round(growth + _POINTS, 1))))
    if figures.net_debt and figures.unit == "USD m":  # a report states dollars, so only then the two can be compared
        items.append(item("debt", "Net debt stays where it is", f"{figures.net_debt:,.1f} USD m", "net_debt", figures.net_debt, (-_DEBT_PCT, _DEBT_PCT)))
    items.append(item("tax", "The tax rate stays where it is", f"{tax:g} %", "tax_rate", tax, (max(round(tax - _POINTS, 1), 0), round(tax + _POINTS, 1))))
    return items


def _effect(effect: CashFlowEffect) -> tuple[str, str]:
    shares = effect.pass_through_pct
    if any(shares):
        later = [f"{s:g}" for s in (shares[1:2] if len(set(shares[1:])) == 1 else shares[1:])]
        then = f", then {', '.join(later)} %" if later else ""
        return f"Customers pay for the change in {_LINES[effect.line]}: {effect.cause}", f"{shares[0]:g} % in year {effect.start_year}{then}"
    unit = {"pct": " %", "points": " points", "amount": ""}[effect.unit]
    return f"{effect.cause} changes {_LINES[effect.line]}", f"{effect.change:+g}{unit}"


def value_of(item: WatchItem, numbers: list[Amount]) -> float | None:
    """What the limits are held against: growth and tax rate in percent, net debt as change against the assumption in percent."""
    by_role = {n.role: n.value for n in numbers}
    match item.kind:
        case "growth" if by_role.get("before") and "now" in by_role:
            return (by_role["now"] / by_role["before"] - 1) * 100
        case "tax_rate":
            return by_role.get("rate")
        case "net_debt" if item.expected and {"debt", "cash"} <= by_role.keys():
            return (by_role["debt"] - by_role["cash"] - item.expected) / abs(item.expected) * 100
    return None


def state_of_reading(item: WatchItem, reading: Reading | None) -> WatchState:
    if reading is None:
        return "silent"
    if item.kind == "judged":
        against, silent = reading.verdict == "against", reading.verdict == "silent"
    else:
        silent = reading.value is None
        against = reading.value is not None and not (item.low or 0) <= reading.value <= (item.high or 0)
    if against:
        return "against"
    if reading.announced:
        return "early"
    return "silent" if silent else "holds"


def newest_reports(watch: Watch) -> list[ReadReport]:
    """The last report of each company, in the order of the items."""
    last = {r.company: r for r in watch.reports}
    return [last[c] for c in dict.fromkeys(i.company for i in watch.items) if c in last]


def due(watch: Watch) -> list[ReadReport]:
    """The reports that speak against an assumption and wait for a person's decision."""
    decided = {accession for d in watch.decisions for accession in d.reports}
    items = {i.id: i for i in watch.items}
    return [] if watch.ended else [
        r for r in newest_reports(watch)
        if r.accession not in decided and any(state_of_reading(items[key], reading) == "against" for key, reading in r.readings.items())]
