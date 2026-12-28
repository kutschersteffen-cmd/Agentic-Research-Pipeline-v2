"""Key figures of a company from its SEC company facts, per fiscal year or quarter (spec sec-company-data, slice 2). A figure is what the
filing filed last says, in the reported currency; where a filer's tags give no safe answer it is empty, with the reason in `status`."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from itertools import pairwise
from typing import Literal, NamedTuple

from pydantic import BaseModel

from arp.domains.data_hub.sec_debt import BALANCE_TAGS, Amount, short_term_debt, short_term_investments, total_debt
from arp.domains.data_hub.sec_tags import (
    BALANCES,
    DEPRECIATION_PARTS,
    FREE_CASH_FLOW_INPUTS,
    IFRS_CONTRACTS,
    IFRS_OTHER_INCOME,
    METRICS,
    MINORITIES,
    NET_DEBT_INPUTS,
    OTHER_UNITS,
    SIDES,
    TAGS,
    WORKED_OUT,
    Metric,
)
from arp.ingestion.xbrl_models import fiscal_year_of
from arp.ingestion.xbrl_revenue import REVENUE_TOTAL_TAGS, total_tag

Period = Literal["annual", "quarter"]
_ANNUAL_ANNOUNCED = ("6-K",)  # Canadian National tags its yearly figures there and none in its 40-F; for everyone else the annual report counts
_FORMS: dict[Period, tuple[str, ...]] = {"annual": ("10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A"), "quarter": ("10-Q", "10-Q/A")}
_DAYS: dict[Period, tuple[int, int]] = {"annual": (350, 380), "quarter": (80, 120)}  # retailers have quarters of 16 weeks
_COMPARED = 7  # periods that tell whether one of them is stated in another unit
_NEWEST: dict[Period, int] = {"annual": 5, "quarter": 8}  # periods listed when no year is asked for
_NEVER_NEGATIVE: tuple[Metric, ...] = ("total_assets", "current_assets", "goodwill", "diluted_shares", "capex", "buybacks", "dividends", "interest_expense")
LOWEST_INTEREST = 0.002  # of total debt: TSMC tags only the interest on its leases, 0.16 % of its bonds
_MAKE_NO_PERIOD = {*DEPRECIATION_PARTS, *(t for tags in TAGS.values() for m in ("income_before_tax", "interest_expense") for t in tags.get(m, ()))}
SAME_PERIOD_DAYS = 7  # tags of one 52/53-week period may end a few days apart


class Figure(BaseModel):
    metric: Metric
    fiscal_year: int
    period_start: str | None = None  # None for a balance
    period_end: str
    value: float | None = None
    unit: str  # the currency; `shares` and e.g. `USD/shares` for the two per-share metrics
    status: Literal["found", "not_reported", "contradictory", "implausible"]
    note: str | None = None  # why an implausible one is empty
    tag: str | None = None
    form: str | None = None
    filed_at: str | None = None
    url: str | None = None  # the index page of the filing
    inputs: list[str] = []  # the figures a computed one is worked out from


class _Basis(NamedTuple):
    taxonomy: str
    currency: str


class _Span(NamedTuple):
    start: str
    end: str


def figures(
    facts_json: dict, metrics: Iterable[Metric] = METRICS, *, years: Iterable[int] | None = None, period: Period = "annual"
) -> list[Figure]:
    """One figure per metric and period: metrics in the order of METRICS, newest period first. Without `years` the newest five fiscal years
    or eight quarters."""
    basis = _basis(facts_json)
    if basis is None:
        return []
    rows = _rows(facts_json, basis, _FORMS[period])
    if period == "annual" and not any(rows.values()):
        rows = _rows(facts_json, basis, _ANNUAL_ANNOUNCED)
    spans = _spans(rows, period)
    wanted = [s for s in spans if fiscal_year_of(s.end) in set(years)] if years else spans[: _NEWEST[period]]
    cik = int(facts_json.get("cik") or 0)  # SEC leaves it out now and then
    asked = set(metrics)
    split = _last_split(rows, basis, spans)
    compared = {span: _on_one_share_basis(_period(rows, basis, span, cik), split)
                for span in dict.fromkeys([*wanted, *spans[:_COMPARED]])}
    checked = _without_other_units(compared)
    by_span = [checked[span] for span in wanted]
    return [found[metric] for metric in METRICS if metric in asked for found in by_span]


def _period(rows: dict[str, list[dict]], basis: _Basis, span: _Span, cik: int) -> dict[Metric, Figure]:
    stated = {m: _figure(rows, basis, m, span, cik) for m in METRICS if m not in WORKED_OUT}
    found = _checked(stated, _value(rows, SIDES[basis.taxonomy], span, balance=True))
    return found | {"free_cash_flow": _free_cash_flow(found["operating_cash_flow"], found["capex"])} | _debts(rows, basis, span, cik, found)


def _without_other_units(periods: dict[_Span, dict[Metric, Figure]]) -> dict[_Span, dict[Metric, Figure]]:
    """The periods, those emptied that state everything, or the shares, in about a thousand times (or a thousandth of) what most others say."""
    def times_thousand(metrics: tuple[Metric, ...], low: float, high: float) -> set[_Span]:
        def apart(one: _Span, other: _Span) -> bool:
            pairs = [(periods[one][m].value, periods[other][m].value) for m in metrics]
            return all(a and b and low < max(abs(a / b), abs(b / a)) < high for a, b in pairs)

        alike = {one: sum(not apart(one, other) for other in periods) for one in periods}
        return {one for one, n in alike.items() if n < max(alike.values())}

    all_wrong = times_thousand(("revenue", "total_assets", "total_liabilities"), 300, 3000)
    shares_wrong = times_thousand(("diluted_shares",), 900, 1100)  # New Peoples Bankshares 2022

    def emptied(span: _Span, figure: Figure) -> Figure:
        if figure.value is None or not (span in all_wrong or (span in shares_wrong and figure.metric == "diluted_shares")):
            return figure
        return figure.model_copy(update={"value": None, "status": "implausible", "note": "Stated in another unit than the other periods"})

    return {span: {m: emptied(span, f) for m, f in found.items()} for span, found in periods.items()}


def _last_split(rows: dict[str, list[dict]], basis: _Basis, spans: list[_Span]) -> str:
    """The day of the last filing that restates the shares of a period by half or more, as it does after a share split; empty without one."""
    days = [""]
    for span in spans:
        stated = next((r for t in TAGS[basis.taxonomy]["diluted_shares"] if (r := _stated(rows, t, span, balance=False))), [])
        stated = [r for r in stated if r["val"] and not any(_scaled(r["val"], other["val"]) for other in stated)]
        days += [new["filed"] for new, old in pairwise(stated) if not 0.69 < new["val"] / old["val"] < 1.45]
    return max(days)


def _on_one_share_basis(found: dict[Metric, Figure], split: str) -> dict[Metric, Figure]:
    """A filing restates only the two years before its own: older ones stay on the share count before the split (Netflix 2022)."""
    old = {m: f.model_copy(update={"value": None, "status": "implausible", "note": "Stated before a share split"})
           for m, f in found.items() if m in ("eps_diluted", "diluted_shares") and f.value is not None and f.filed_at < split}
    return found | old


def _basis(facts_json: dict) -> _Basis | None:
    """The taxonomy and currency of the newest annual report, told by its total assets (by any known tag when it has none)."""
    for forms in (_FORMS["annual"], _FORMS["quarter"], _ANNUAL_ANNOUNCED):
        for tags in ({"Assets"}, None):
            filed: dict[_Basis, str] = {}
            for taxonomy, by_metric in TAGS.items():
                concepts = facts_json.get("facts", {}).get(taxonomy, {})
                for tag in tags or {t for ts in by_metric.values() for t in ts}:
                    for unit, rows in concepts.get(tag, {}).get("units", {}).items():
                        if len(unit) == 3 and (dates := [r["filed"] for r in rows if r.get("form") in forms]):
                            filed[_Basis(taxonomy, unit)] = max(filed.get(_Basis(taxonomy, unit), ""), *dates)
            if filed:
                newest = [b for b, day in filed.items() if day == max(filed.values())]
                return min(newest, key=lambda b: (b.taxonomy != "us-gaap", b.currency == "USD"))  # USD beside another is a convenience figure
    return None


def _rows(facts_json: dict, basis: _Basis, forms: tuple[str, ...]) -> dict[str, list[dict]]:
    """Per tag the values from these forms, the one filed last first."""
    concepts = facts_json["facts"][basis.taxonomy]
    others = (SIDES[basis.taxonomy], MINORITIES, *DEPRECIATION_PARTS, *BALANCE_TAGS[basis.taxonomy])
    units = {t: _unit(metric, basis) for metric, ts in TAGS[basis.taxonomy].items() for t in ts} | dict.fromkeys(others, basis.currency)
    return {tag: sorted((r for r in concepts[tag].get("units", {}).get(unit, []) if r.get("form") in forms and r.get("val") is not None),
                        key=lambda r: (r["filed"], r["accn"]), reverse=True)
            for tag, unit in units.items() if tag in concepts}  # fmt: skip


def _unit(metric: str, basis: _Basis) -> str:
    return OTHER_UNITS.get(metric, "{currency}").format(currency=basis.currency)


def _spans(rows: dict[str, list[dict]], period: Period) -> list[_Span]:
    """The fiscal years or quarters the reports have a value for, newest first; ends a few days apart are one period. Notes
    state interest and depreciation also for spans beside the fiscal years (reAlpha 2023), so these make no period."""
    shortest, longest = _DAYS[period]
    all_spans = {_Span(r["start"], r["end"]) for tag, found in rows.items() for r in found
                 if tag not in _MAKE_NO_PERIOD and r.get("start") and shortest <= _days_apart(r["start"], r["end"]) <= longest}
    spans: list[_Span] = []
    for span in sorted(all_spans, key=lambda s: (s.end, s.start), reverse=True):
        if not spans or _days_apart(span.end, spans[-1].end) > SAME_PERIOD_DAYS:
            spans.append(span)
    return spans


def _value(rows: dict[str, list[dict]], tag: str, span: _Span, *, balance: bool = False) -> dict | None:
    """The tag's row for the period (for its last day), as filed last; a filing that states it in thousands of the others loses to them."""
    mine = _stated(rows, tag, span, balance=balance)
    if not mine:
        return None
    if tag == "Assets":  # a later filing may repeat it wrongly (Devon 2022: 23,271 for 23,721); the balance sheet confirms the right one
        sides = [r["val"] for side in SIDES.values() for r in _stated(rows, side, span, balance=True)]
        mine = [r for r in mine if any(_close(r["val"], s) for s in sides)] or mine
    scales = [sum(not _scaled(r["val"], other["val"]) for other in mine) for r in mine]
    return mine[scales.index(max(scales))]


def _stated(rows: dict[str, list[dict]], tag: str, span: _Span, *, balance: bool) -> list[dict]:
    return [r for r in rows.get(tag, []) if _days_apart(r["end"], span.end) <= SAME_PERIOD_DAYS and (
        not r.get("start") if balance else r.get("start") and abs(_days_apart(r["start"], r["end"]) - _days_apart(*span)) <= 2 * SAME_PERIOD_DAYS)]  # fmt: skip


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= 0.001 * max(abs(a), abs(b))


def _scaled(a: float, b: float) -> bool:
    """Whether one is the other in thousands or millions, by mistake."""
    small, large = sorted((abs(a), abs(b)))
    return small > 0 and any(abs(large / small / factor - 1) < 0.02 for factor in (1e3, 1e6))


def _figure(rows: dict[str, list[dict]], basis: _Basis, metric: Metric, span: _Span, cik: int) -> Figure:
    balance = metric in BALANCES
    found = {t: r for t in TAGS[basis.taxonomy][metric] if (r := _value(rows, t, span, balance=balance))}
    tag, status = next(iter(found), None), "not_reported"
    if metric in ("rnd", "depreciation", "interest_expense"):
        tag = _first_whole(found)
    elif metric == "revenue":
        us_gaap = basis.taxonomy == "us-gaap"
        tag = total_tag({t: r["val"] for t, r in found.items()}) if us_gaap else _ifrs_revenue_tag(found)
        status = "contradictory" if any(t in found for t in (*REVENUE_TOTAL_TAGS, IFRS_CONTRACTS)) else "not_reported"
    minorities = _value(rows, MINORITIES, span) if metric == "net_income" and "ProfitLoss" in found and tag != "NetIncomeLoss" else None
    if minorities:
        tag = "ProfitLoss"
    if metric == "depreciation" and tag is None:
        return _depreciation_in_parts(rows, basis, span, cik)
    empty = Figure(metric=metric, fiscal_year=fiscal_year_of(span.end), period_start=None if balance else span.start, period_end=span.end,
                   unit=_unit(metric, basis), status=status)
    if tag is None:
        return empty
    row = found[tag]
    return empty.model_copy(update={
        "value": float(row["val"] - (minorities["val"] if minorities else 0)), "status": "found",
        "tag": f"{basis.taxonomy}:{tag}" + (f" - {MINORITIES}" if minorities else ""), "form": row["form"], "filed_at": row["filed"],
        "period_start": row.get("start"), "period_end": row["end"],
        "url": _url(row, cik),
    })  # fmt: skip


def _depreciation_in_parts(rows: dict[str, list[dict]], basis: _Basis, span: _Span, cik: int) -> Figure:
    """Depreciation plus amortization, for a filer that tags both and no total."""
    parts = [r for t in DEPRECIATION_PARTS if (r := _value(rows, t, span))] if basis.taxonomy == "us-gaap" else []
    empty = Figure(metric="depreciation", fiscal_year=fiscal_year_of(span.end), period_start=span.start, period_end=span.end, unit=basis.currency, status="not_reported")
    if len(parts) < len(DEPRECIATION_PARTS):
        return empty
    row = max(parts, key=lambda r: r["filed"])
    return empty.model_copy(update={"value": float(sum(r["val"] for r in parts)), "status": "found", "tag": f"us-gaap:{' + '.join(DEPRECIATION_PARTS)}",
                                    "form": row["form"], "filed_at": row["filed"], "period_end": row["end"], "url": _url(row, cik)})


def _url(row: dict, cik: int) -> str | None:
    return None if not cik else f"https://www.sec.gov/Archives/edgar/data/{cik}/{row['accn'].replace('-', '')}/{row['accn']}-index.htm"


def _debts(rows: dict[str, list[dict]], basis: _Basis, span: _Span, cik: int, found: dict[Metric, Figure]) -> dict[Metric, Figure]:
    """Total debt, and net debt: total debt less cash and short-term investments. An interest expense that cannot be the interest on that
    debt is emptied."""
    used: dict[str, dict] = {}

    def value(tag: str) -> float | None:
        if row := _value(rows, tag, span, balance=True):
            used[tag] = row
        return row and float(row["val"])

    def figure(metric: Metric, amount: Amount, inputs: list[str]) -> Figure:
        empty = Figure(metric=metric, fiscal_year=fiscal_year_of(span.end), period_end=span.end, unit=basis.currency, status="not_reported", note=amount.note)
        if amount.value is None:
            return empty
        row = max((used[t] for t in amount.tags), key=lambda r: r["filed"])
        return empty.model_copy(update={"value": amount.value, "status": "found", "tag": f"{basis.taxonomy}:{' + '.join(amount.tags)}", "inputs": inputs,
                                        "form": row["form"], "filed_at": row["filed"], "period_end": row["end"], "url": _url(row, cik)})

    borrowed = total_debt(basis.taxonomy, value)
    debt = figure("total_debt", borrowed, [])
    largest = max((float(row["val"]) for row in used.values()), default=0)  # of all debt tags: stands in where no total is sure (TSMC)
    liabilities = found["total_liabilities"].value
    if debt.value is not None and (debt.value < 0 or liabilities and debt.value > liabilities * 1.01):
        debt = debt.model_copy(update={"value": None, "status": "implausible", "note": "More than total liabilities" if debt.value > 0 else "Negative"})
    short = figure("short_term_debt", short_term_debt(basis.taxonomy, value, borrowed if debt.value is not None else Amount(None)), [])
    current = found["current_liabilities"].value
    if short.value is not None and current is not None and short.value > current * 1.01:
        short = short.model_copy(update={"value": None, "status": "implausible", "note": "More than current liabilities"})
    interest = found["interest_expense"]
    owed = debt.value if debt.value is not None else min(largest, liabilities or found["total_assets"].value or largest)
    if owed and interest.value is not None and interest.value < LOWEST_INTEREST * owed:
        interest = interest.model_copy(update={"value": None, "status": "implausible", "note": f"Less than {LOWEST_INTEREST:.1%} of the debt"})
    cash, held = found["cash"].value, short_term_investments(basis.taxonomy, value, found["current_assets"].value)
    if debt.value is None or cash is None or held.value is None:
        return {"interest_expense": interest, "total_debt": debt, "short_term_debt": short, "net_debt": figure("net_debt", Amount(None, note=held.note), [])}
    parts = tuple(t for t in used if t in debt.tag.partition(":")[2].split(" + "))
    net = figure("net_debt", Amount(debt.value - cash - held.value, (*parts, *held.tags)), NET_DEBT_INPUTS)
    return {"interest_expense": interest, "total_debt": debt, "short_term_debt": short, "net_debt": net.model_copy(update={"tag": None})}


def _checked(found: dict[Metric, Figure], sides: dict | None) -> dict[Metric, Figure]:
    """The figures of one period, those that cannot be right emptied: a filer's own statement must add up."""
    value = {m: f.value for m, f in found.items() if f.value is not None}
    wrong: dict[Metric, str] = {}
    assets = value.get("total_assets")
    if assets is not None and sides and not _close(assets, sides["val"]):
        wrong["total_assets"] = "Total assets and total liabilities and equity differ"
    whole = sides["val"] if sides else assets
    if whole is not None:
        wrong |= {m: "More than total assets" for m in ("current_assets", "cash", "goodwill") if value.get(m, 0) > whole * 1.01}
    if assets and value.get("revenue", 0) > max(30 * assets, 1e9):  # Tigo Energy states its revenue a thousand times too high
        wrong["revenue"] = "More than 30 times total assets"
    if value.get("gross_profit", 0) > abs(value.get("revenue", float("inf"))) * 1.01:
        wrong["gross_profit"] = "More than revenue"
    wrong |= {m: "Negative" for m in _NEVER_NEGATIVE if value.get(m, 0) < 0}
    eps, shares, income = (value.get(m) for m in ("eps_diluted", "diluted_shares", "net_income"))
    if eps and shares and income and not 0.02 < (ratio := abs(eps * shares / income)) < 50:
        wrong |= dict.fromkeys(_misstated(ratio), "Earnings per share times shares is not the net income")
    return {m: f.model_copy(update={"value": None, "status": "implausible", "note": wrong[m]}) if m in wrong else f for m, f in found.items()}


def _misstated(ratio: float) -> tuple[Metric, ...]:
    """Which of the two is wrong when earnings per share times shares is `ratio` times the net income: McDonald's states its shares in
    millions, Nomura multiplies them by a million, Wise gives its earnings per share in cents."""
    def about(*factors: float) -> bool:
        return any(0.8 < ratio / factor < 1.25 for factor in factors)

    if about(1e-6, 1e-3, 1e3, 1e6):
        return ("diluted_shares",)
    return ("eps_diluted",) if about(100) else ("eps_diluted", "diluted_shares")


def _ifrs_revenue_tag(found: dict[str, dict]) -> str | None:
    if "Revenue" in found or IFRS_CONTRACTS not in found:
        return "Revenue" if "Revenue" in found else None
    contracts = found[IFRS_CONTRACTS]["val"]
    return None if any(found[t]["val"] > contracts for t in IFRS_OTHER_INCOME if t in found) else IFRS_CONTRACTS


def _first_whole(found: dict[str, dict]) -> str | None:
    """The first tag that does not hold a mere detail: Johnson & Johnson's first R&D tag is a one-off of 0.1 bn beside 14.7 bn in the other,
    McDonald's first depreciation tag 0.4 of 2.1 bn."""
    largest = max((abs(r["val"]) for r in found.values()), default=0)
    return next((t for t, r in found.items() if abs(r["val"]) * 2 >= largest), None)


def _free_cash_flow(cash: Figure, capex: Figure) -> Figure:
    """Operating cash flow less capital expenditure, dated by whichever was filed later."""
    source = max(cash, capex, key=lambda f: f.filed_at or "")
    both = cash.value is not None and capex.value is not None
    return source.model_copy(update={"metric": "free_cash_flow", "tag": None, "inputs": FREE_CASH_FLOW_INPUTS, "note": None} | (
        {"value": cash.value - capex.value} if both else {"value": None, "status": "not_reported", "form": None, "filed_at": None, "url": None}))


def _days_apart(a: str, b: str) -> int:
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)
