"""The working of `aggregate_holdings`: the holdings and company values behind a figure (spec agent-audit-trail)."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from arp.platform.semantic import registry
from arp.platform.semantic.metrics import AggregationPolicy as P
from arp.platform.semantic.metrics import MetricDef
from arp.platform.semantic.ports import HoldingRow
from arp.platform.semantic.working import Figure, RowFormula, Working


@dataclass(frozen=True)
class Lookup:
    """What the query engine read for the call, so that the working shows exactly those values."""

    values: Callable[[MetricDef], Any]  # the company values of a metric (`query_engine._Values`)
    amount: Callable[[Any, str | None], float | None]  # a stored fact in a unit
    number: Callable[[Any], float | None]
    metric: Callable[[str], MetricDef]
    issuer_inputs: Callable[[], dict[tuple[str, str], tuple]]  # (security, date) -> enterprise value, Scope 1, Scope 2


_FACT = ["value", "unit", "period_end", "source", "trust"]


def _fact(sf: Any) -> list[Any]:
    return [sf.value, sf.unit, sf.period_end, sf.source, str(sf.tier)] if sf else [None] * len(_FACT)


class _Rows:
    """The rows of one call. A figure that counts every company once has one row per group and company, the others one per holding."""

    def __init__(self, holdings: list[HoldingRow], group_by: str | None, unresolved: str) -> None:
        self.holdings, self.group_by, self.unresolved = holdings, group_by, unresolved
        ids = sorted({h.company_uuid for h in holdings if h.company_uuid})
        self.names = {cid: c.name for cid, c in registry.get("EntityResolver").describe(ids).items()}

    def group(self, h: HoldingRow) -> str:
        return (h.dimensions.get(self.group_by) or self.unresolved) if self.group_by else "all"

    def per_holding(self, more: Callable[[HoldingRow], list[Any]]) -> list[list[Any]]:
        return [[self.group(h), h.portfolio_id, h.security_id, self.names.get(h.company_uuid or ""), h.as_of_date, h.market_value_eur, *more(h)]
                for h in self.holdings]

    def per_company(self, more: Callable[[str], list[Any]]) -> list[list[Any]]:
        seen = dict.fromkeys((self.group(h), h.company_uuid) for h in self.holdings)
        return [[group, self.names.get(cid) or cid, *more(cid)] if cid else [group, None, *more("")] for group, cid in seen]


_HOLDING = ["group", "portfolio", "security", "company", "holdings_date", "market_value_eur"]


def _by_company(metric: MetricDef, rows: _Rows, look: Lookup) -> tuple[list[str], list[list[Any]]]:
    values = look.values(metric).by_company
    return (["group", "company", *_FACT, "amount"],
            rows.per_company(lambda cid: [*_fact(values.get(cid)), look.amount(values[cid], metric.canonical_unit) if cid in values else None]))


def _ratio(metric: MetricDef, rows: _Rows, look: Lookup) -> tuple[list[str], list[list[Any]], dict[str, str]]:
    parts = [look.metric(i or "") for i in (metric.numerator_field_id, metric.denominator_field_id)]
    unit = parts[0].canonical_unit or parts[1].canonical_unit
    values = [look.values(m).by_company for m in parts]

    def both(cid: str) -> list[Any]:
        amounts = [look.amount(v[cid], unit) if cid in v else None for v in values]
        counted = amounts if None not in amounts else [None, None]
        return [*(x for v in values for x in _fact(v.get(cid))[:4]), *counted]

    columns = ["group", "company", *(f"{side}_{k}" for side in ("top", "bottom") for k in ("value", "unit", "period_end", "source")), "top_amount", "bottom_amount"]
    return columns, rows.per_company(both), {"top": parts[0].name, "bottom": parts[1].name}


def _weighted(metric: MetricDef, rows: _Rows, look: Lookup) -> tuple[list[str], list[list[Any]]]:
    values = look.values(metric)

    def one(h: HoldingRow) -> list[Any]:
        sf = values.at(h.company_uuid, h.as_of_date)
        number = look.number(sf.value) if sf else None
        return [*_fact(sf), h.market_value_eur if number is not None else None, None if number is None else h.market_value_eur * number]

    return [*_HOLDING, *_FACT, "counted_market_value", "product"], rows.per_holding(one)


def _emissions(rows: _Rows, look: Lookup) -> tuple[list[str], list[list[Any]]]:
    inputs = look.issuer_inputs()

    def one(h: HoldingRow) -> list[Any]:
        evic, scope1, scope2 = inputs.get((h.security_id, h.as_of_date)) or (None, None, None)
        full = evic and scope1 is not None and scope2 is not None
        return [evic, scope1, scope2, h.market_value_eur / 1_000_000 / evic * (scope1 + scope2) if full else None]

    return [*_HOLDING, "evic_eur_million", "scope_1_tco2e", "scope_2_tco2e", "financed_tco2e"], rows.per_holding(one)


def working_of(agg: P, metric: MetricDef, holdings: list[HoldingRow], look: Lookup, value: float | None, groups: list[Any] | None,
               group_by: str | None, totals: Callable[[str | None], float], unresolved: str) -> Working | None:
    """The working of one call; `totals` gives the market value that a weight is a share of. None for a figure that is no
    sum of its rows (a count of distinct values, one company's latest value): its values stand in the result."""
    rows = _Rows(holdings, group_by, unresolved)
    facts: dict[str, Any] = {"metric": metric.name, "unit": metric.canonical_unit}
    method, top, bottom, formulas, factor = "", None, None, [], 1.0
    if metric.field_id in ("portfolio_weight_pct", "market_value_eur") and agg == P.SUM:
        method = "weight" if metric.field_id == "portfolio_weight_pct" else "market_value"
        columns, body, top = _HOLDING, rows.per_holding(lambda _h: []), "market_value_eur"
    elif agg == P.SUM:
        method, top = "sum", "amount"
        columns, body = _by_company(metric, rows, look)
    elif agg == P.RATIO_OF_SUMS:
        method, top, bottom = "ratio_of_sums", "top_amount", "bottom_amount"
        columns, body, named = _ratio(metric, rows, look)
        facts |= named
    elif agg == P.MV_WEIGHTED_AVG:
        method, top, bottom = "weighted_average", "product", "counted_market_value"
        columns, body = _weighted(metric, rows, look)
        formulas = [RowFormula("product", "product", "counted_market_value", "value")]
    elif agg == P.EVIC_WEIGHTED:
        method, top = "financed_emissions", "financed_tco2e"
        columns, body = _emissions(rows, look)
    elif metric.field_id == "holding_count":
        method, columns, body = "count", _HOLDING, rows.per_holding(lambda _h: [])
    else:
        return None

    def figure(label: str, shown: float | None, key: str | None) -> Figure:
        below, times = (totals(key), 100.0) if method == "weight" else (bottom, factor)
        return Figure(label, shown, top, below, times, ("group", key) if key is not None else None)

    figures = [figure("all", value, None)] if method not in ("sum", "ratio_of_sums") or not group_by else []
    figures += [figure(g.label or g.key, g.value, g.key) for g in groups or []]
    return Working(method, columns, body, figures, formulas, facts)
