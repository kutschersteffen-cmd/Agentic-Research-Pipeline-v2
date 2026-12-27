"""Key figures of a company from its SEC company facts, per fiscal year or quarter (spec sec-company-data, slice 2). A figure is what the
filing filed last says, in the reported currency; where a filer's tags give no safe answer it is empty, with the reason in `status`."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from typing import Literal, NamedTuple, get_args

from pydantic import BaseModel

from arp.ingestion.xbrl import CAPEX_TAGS, RND_TAGS
from arp.ingestion.xbrl_models import fiscal_year_of
from arp.ingestion.xbrl_revenue import REVENUE_RULE_TAGS, REVENUE_TOTAL_TAGS, total_tag

Metric = Literal["revenue", "operating_income", "net_income", "rnd", "capex", "operating_cash_flow", "free_cash_flow", "total_assets", "equity"]
Period = Literal["annual", "quarter"]
METRICS: tuple[Metric, ...] = get_args(Metric)
BALANCES = ("total_assets", "equity")  # at a date, not over a period
FREE_CASH_FLOW_INPUTS = ["operating_cash_flow", "capex"]

# Revenue from contracts leaves out other income: where one of these is larger it is only a part (Barclays' fees, argenx' services).
_IFRS_CONTRACTS = "RevenueFromContractsWithCustomers"
_IFRS_OTHER_INCOME = ("RevenueFromSaleOfGoods", "InterestRevenueCalculatedUsingEffectiveInterestMethod")
# The first tag with a value wins; revenue is chosen by `total_tag` or `_ifrs_revenue_tag`.
_TAGS: dict[str, dict[str, tuple[str, ...]]] = {
    "us-gaap": {
        "revenue": REVENUE_RULE_TAGS,
        "operating_income": ("OperatingIncomeLoss",),
        "net_income": ("NetIncomeLoss", "ProfitLoss"),
        "rnd": tuple(RND_TAGS),
        "capex": tuple(CAPEX_TAGS),
        "operating_cash_flow": ("NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"),
        "total_assets": ("Assets",),
        "equity": ("StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"),
    },
    "ifrs-full": {
        "revenue": ("Revenue", _IFRS_CONTRACTS, *_IFRS_OTHER_INCOME),
        "operating_income": ("ProfitLossFromOperatingActivities",),
        "net_income": ("ProfitLossAttributableToOwnersOfParent", "ProfitLoss"),
        "rnd": ("ResearchAndDevelopmentExpense",),
        "capex": ("PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",),
        "operating_cash_flow": ("CashFlowsFromUsedInOperatingActivities",),
        "total_assets": ("Assets",),
        "equity": ("EquityAttributableToOwnersOfParent", "Equity"),
    },
}
_FORMS: dict[Period, tuple[str, ...]] = {"annual": ("10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A"), "quarter": ("10-Q", "10-Q/A")}
_DAYS: dict[Period, tuple[int, int]] = {"annual": (350, 380), "quarter": (80, 120)}  # retailers have quarters of 16 weeks
_NEWEST: dict[Period, int] = {"annual": 5, "quarter": 8}  # periods listed when no year is asked for
SAME_PERIOD_DAYS = 7  # tags of one 52/53-week period may end a few days apart


class Figure(BaseModel):
    metric: Metric
    fiscal_year: int
    period_start: str | None = None  # None for a balance
    period_end: str
    value: float | None = None
    unit: str  # the currency
    status: Literal["found", "not_reported", "contradictory"]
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
    rows = _rows(facts_json, basis, period)
    spans = _spans(rows, period)
    wanted = [s for s in spans if fiscal_year_of(s.end) in set(years)] if years else spans[: _NEWEST[period]]
    cik = int(facts_json["cik"])
    return [_figure(rows, basis, metric, span, cik) for metric in METRICS if metric in set(metrics) for span in wanted]


def _basis(facts_json: dict) -> _Basis | None:
    """The taxonomy and currency of the newest annual report, told by its total assets (by any known tag when it has none)."""
    for forms in (_FORMS["annual"], _FORMS["quarter"]):
        for tags in ({"Assets"}, None):
            filed: dict[_Basis, str] = {}
            for taxonomy, by_metric in _TAGS.items():
                concepts = facts_json.get("facts", {}).get(taxonomy, {})
                for tag in tags or {t for ts in by_metric.values() for t in ts}:
                    for unit, rows in concepts.get(tag, {}).get("units", {}).items():
                        if len(unit) == 3 and (dates := [r["filed"] for r in rows if r.get("form") in forms]):
                            filed[_Basis(taxonomy, unit)] = max(filed.get(_Basis(taxonomy, unit), ""), *dates)
            if filed:
                newest = [b for b, day in filed.items() if day == max(filed.values())]
                return min(newest, key=lambda b: (b.taxonomy != "us-gaap", b.currency == "USD"))  # USD beside another is a convenience figure
    return None


def _rows(facts_json: dict, basis: _Basis, period: Period) -> dict[str, list[dict]]:
    """Per tag the values from the annual or quarterly reports, the one filed last first."""
    concepts = facts_json["facts"][basis.taxonomy]
    tags = {t for ts in _TAGS[basis.taxonomy].values() for t in ts}
    return {tag: sorted((r for r in concepts[tag].get("units", {}).get(basis.currency, []) if r.get("form") in _FORMS[period] and r.get("val") is not None),
                        key=lambda r: (r["filed"], r["accn"]), reverse=True)
            for tag in tags if tag in concepts}  # fmt: skip


def _spans(rows: dict[str, list[dict]], period: Period) -> list[_Span]:
    """The fiscal years or quarters the reports have a value for, newest first; ends a few days apart are one period."""
    shortest, longest = _DAYS[period]
    all_spans = {_Span(r["start"], r["end"]) for found in rows.values() for r in found
                 if r.get("start") and shortest <= _days_apart(r["start"], r["end"]) <= longest}
    spans: list[_Span] = []
    for span in sorted(all_spans, key=lambda s: (s.end, s.start), reverse=True):
        if not spans or _days_apart(span.end, spans[-1].end) > SAME_PERIOD_DAYS:
            spans.append(span)
    return spans


def _value(rows: dict[str, list[dict]], tag: str, span: _Span, *, balance: bool = False) -> dict | None:
    """The tag's row for the period (for its last day), as filed last."""
    for r in rows.get(tag, []):
        start = r.get("start")
        if _days_apart(r["end"], span.end) <= SAME_PERIOD_DAYS and (
            not start if balance else start and abs(_days_apart(start, r["end"]) - _days_apart(*span)) <= 2 * SAME_PERIOD_DAYS):
            return r
    return None


def _figure(rows: dict[str, list[dict]], basis: _Basis, metric: Metric, span: _Span, cik: int) -> Figure:
    if metric == "free_cash_flow":
        return _free_cash_flow(*(_figure(rows, basis, m, span, cik) for m in ("operating_cash_flow", "capex")))
    balance = metric in BALANCES
    found = {t: r for t in _TAGS[basis.taxonomy][metric] if (r := _value(rows, t, span, balance=balance))}
    tag, status = next(iter(found), None), "not_reported"
    if metric == "rnd":
        tag = _first_whole(found)
    elif metric == "revenue":
        us_gaap = basis.taxonomy == "us-gaap"
        tag = total_tag({t: r["val"] for t, r in found.items()}) if us_gaap else _ifrs_revenue_tag(found)
        status = "contradictory" if any(t in found for t in (*REVENUE_TOTAL_TAGS, _IFRS_CONTRACTS)) else "not_reported"
    empty = Figure(metric=metric, fiscal_year=fiscal_year_of(span.end), period_start=None if balance else span.start, period_end=span.end,
                   unit=basis.currency, status=status)
    if tag is None:
        return empty
    row = found[tag]
    return empty.model_copy(update={
        "value": float(row["val"]), "status": "found", "tag": f"{basis.taxonomy}:{tag}", "form": row["form"], "filed_at": row["filed"],
        "period_start": row.get("start"), "period_end": row["end"],
        "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{row['accn'].replace('-', '')}/{row['accn']}-index.htm",
    })  # fmt: skip


def _ifrs_revenue_tag(found: dict[str, dict]) -> str | None:
    if "Revenue" in found or _IFRS_CONTRACTS not in found:
        return "Revenue" if "Revenue" in found else None
    contracts = found[_IFRS_CONTRACTS]["val"]
    return None if any(found[t]["val"] > contracts for t in _IFRS_OTHER_INCOME if t in found) else _IFRS_CONTRACTS


def _first_whole(found: dict[str, dict]) -> str | None:
    """The first tag that does not hold a mere detail: Johnson & Johnson's first R&D tag is a one-off of 0.1 bn beside 14.7 bn in the other."""
    largest = max((abs(r["val"]) for r in found.values()), default=0)
    return next((t for t, r in found.items() if abs(r["val"]) * 2 >= largest), None)


def _free_cash_flow(cash: Figure, capex: Figure) -> Figure:
    """Operating cash flow less capital expenditure, dated by whichever was filed later."""
    source = max(cash, capex, key=lambda f: f.filed_at or "")
    both = cash.value is not None and capex.value is not None
    return source.model_copy(update={"metric": "free_cash_flow", "tag": None, "inputs": FREE_CASH_FLOW_INPUTS} | (
        {"value": cash.value - capex.value} if both else {"value": None, "status": "not_reported", "form": None, "filed_at": None, "url": None}))


def _days_apart(a: str, b: str) -> int:
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)
