"""The sections a company's fact sheet shares with the Overview of its page (spec company-page, slice 4): the same figures by
the same rules. A section with nothing to say is left out."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from arp.reporting.standard.content import Cell, Label, Num, Section, Table, said

Money = tuple[float, str]  # value, unit text such as `USD million`
Years = dict[int, Money]
MAX_YEARS = 5
MAX_THEMES = 5
_YEAR_METRICS = ("revenue", "capex", "rnd")  # a year is a column when it has one of these
_LINES = (("revenue", "Revenue"), ("operating_income", "Operating income"), ("capex", "Capex"), ("rnd", "R&D"),
          ("free_cash_flow", "Free cash flow"), ("net_debt", "Net debt (minus: net cash)"))


@dataclass(frozen=True)
class Overview:
    metrics: dict[str, Years]  # metric -> year -> the value shown for that year
    description: tuple[str, str] | None = None  # what the company does, the report it is from
    rating: tuple[str, str] | None = None  # name, letter
    glance: list[tuple[str, str | None]] = field(default_factory=list)
    stewardship: list[tuple[str, str | None]] = field(default_factory=list)
    plan_rating: str | None = None
    indicators: int = 0
    risks: list[tuple[str, int]] = field(default_factory=list)  # theme, risks; the theme with the most first
    holders: list[tuple[str, float | None]] = field(default_factory=list)  # portfolio, weight in percent


def _share(part: Money | None, whole: Money | None) -> float | None:
    """`part` as a percentage of `whole`; None when one is missing, the units differ or the whole is not positive."""
    if part is None or whole is None or part[1] != whole[1] or whole[0] <= 0:
        return None
    return part[0] / whole[0] * 100


def _pct(value: float | None, key: str) -> Num | None:
    return None if value is None else Num(value, "pct1", key)


def money_num(money: Money | None, key: str, *, billions: bool, currency: bool = True) -> Num | None:
    """`716924 USD million` as `716.9 USD bn`; an amount in another unit as it is."""
    if money is None:
        return None
    value, unit = money
    code, _, scale = unit.rpartition(" ")
    if scale != "million" or not code:
        return Num(value, "amount", key, unit=unit)
    code = f"{code} " if currency else ""
    if not billions:
        return Num(value, "amount0" if float(value).is_integer() else "amount", key, unit=f"{code}m")
    return Num(value / 1000, "amount" if abs(value) >= 10_000 else "amount2", key, unit=f"{code}bn")


def in_billions(amounts: Iterable[Money]) -> bool:
    """Whether amounts shown side by side read in billions: when one is a billion or more."""
    return any(unit.endswith(" million") and abs(v) >= 1000 for v, unit in amounts)


def shown_years(metrics: dict[str, Years]) -> list[int]:
    return sorted({y for k in _YEAR_METRICS for y in metrics.get(k, {})})[-MAX_YEARS:]


def _cagr(revenue: Years, years: list[int]) -> tuple[float, int, int] | None:
    """Revenue growth a year in percent, with the first and the last year it runs over."""
    stored = [y for y in years if y in revenue]
    if len(stored) < 2 or revenue[stored[0]][0] <= 0 or revenue[stored[-1]][0] < 0:
        return None
    first, last = stored[0], stored[-1]
    return ((revenue[last][0] / revenue[first][0]) ** (1 / (last - first)) - 1) * 100, first, last


def _key_figures(o: Overview, years: list[int]) -> Section | None:
    revenue = o.metrics.get("revenue", {})

    def line(label: str, metric: str, value: Callable[[float], float] = float) -> tuple[Cell, ...]:
        year = max((y for y in years if y in o.metrics.get(metric, {})), default=None)
        if year is None:
            return Label(label), None, None, None
        amount, unit = o.metrics[metric][year]
        money = (value(amount), unit)
        of_revenue = None if metric in ("revenue", "net_debt") else _share(money, revenue.get(year))
        return (Label(label), money_num(money, f"key.{metric}", billions=abs(amount) >= 1000), Label(f"FY{year}"),
                _pct(of_revenue, f"key.{metric}.share"))

    debt = {y: v for y, v in o.metrics.get("net_debt", {}).items() if y in years}
    if not debt:
        balance = line("R&D", "rnd")
    else:
        balance = line("Net cash", "net_debt", abs) if debt[max(debt)][0] < 0 else line("Net debt", "net_debt")
    growth = _cagr(revenue, years)
    rows = (
        line("Revenue", "revenue"),
        (Label("Revenue growth a year"), _pct(growth and growth[0], "key.growth"), Label(f"{growth[1]}–{growth[2]}") if growth else None, None),
        line("Operating income", "operating_income"), line("Capex", "capex"), balance,
        (Label(f"Rating: {o.rating[0]}" if o.rating else "Rating"), Label(o.rating[1]) if o.rating else None, None, None),
    )
    if all(value is None for _, value, _, _ in rows):
        return None
    return Section("Key figures", table=Table(("Figure", "Value", "Year", "Share of revenue"), rows))


def _financials(o: Overview, years: list[int]) -> Section | None:
    revenue = o.metrics.get("revenue", {})
    units = {o.metrics[k][y][1] for k, _ in _LINES for y in years if y in o.metrics.get(k, {})}
    shared = len(units) == 1
    rows: list[tuple[Cell, ...]] = []

    def growth(year: int) -> float | None:
        ratio = _share(revenue.get(year), revenue.get(year - 1))
        return None if ratio is None else ratio - 100

    def percent(label: str, key: str, of_year: Callable[[int], float | None], *, keep: bool = False) -> None:
        cells = tuple(_pct(of_year(y), f"{key}.{y}") for y in years)
        if keep or any(cells):
            rows.append((Label(label), *cells))

    for metric, label in _LINES:
        values = {y: v for y, v in o.metrics.get(metric, {}).items() if y in years}
        if not values:
            continue
        billions = in_billions(values.values())
        rows.append((Label(label), *(money_num(values.get(y), f"{metric}.{y}", billions=billions, currency=not shared) for y in years)))
        if metric == "revenue":
            percent("Growth", "growth", growth, keep=len(values) > 1)  # also when no two years follow each other
        elif metric == "operating_income":
            percent("Operating margin", "margin", lambda y, v=values: _share(v.get(y), revenue.get(y)))
        elif metric == "capex":
            percent("Capex, share of revenue", "capex_share", lambda y, v=values: _share(v.get(y), revenue.get(y)))
    if not rows:
        return None
    first = next(iter(units)).rpartition(" ")[0] if shared else ""
    return Section("Financials", table=Table((first or "Figure", *(f"FY{y}" for y in years)), tuple(rows)))


def _facts(heading: str, rows: list[tuple[str, Cell]]) -> Section | None:
    shown = tuple((Label(label), value) for label, value in rows if value is not None)
    return Section(heading, table=Table(("Item", "Value"), shown)) if shown else None


def _texts(rows: list[tuple[str, str | None]]) -> list[tuple[str, Cell]]:
    return [(label, Label(value) if value else None) for label, value in rows]


def figure_sections(o: Overview) -> list[Section]:
    years = shown_years(o.metrics)
    does = Section("What the company does", (said(Label(o.description[0])), said("Source: ", Label(o.description[1]), "."))) if o.description else None
    found = [_key_figures(o, years), does, _facts("At a glance", _texts(o.glance)), _financials(o, years)]
    return [s for s in found if s is not None]


def fact_sections(o: Overview) -> list[Section]:
    transition = [("Plan rating", Label(o.plan_rating) if o.plan_rating else None),
                  ("Stored indicators", Num(o.indicators, "int", "transition.indicators"))] if o.indicators else []
    risks = tuple((Label(theme), Num(n, "int", f"risks.{theme}")) for theme, n in o.risks[:MAX_THEMES])
    held = tuple((Label(name), None if w is None else Num(w, "pct2", f"held.{name}")) for name, w in o.holders)
    found = [
        _facts("Stewardship", _texts(o.stewardship)), _facts("Transition", transition),
        Section("Main risks", table=Table(("Theme", "Risks"), risks)) if risks else None,
        Section("Held in", table=Table(("Portfolio", "Weight"), held)) if held else None,
    ]
    return [s for s in found if s is not None]
