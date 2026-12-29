"""Metric definitions, aggregation policies and the hybrid metric catalog (spec Phase 1.3).

The catalog merges, on every read (no cache in v1): the code-defined built-ins below, the live fields a
`MetricSource` adapter introspects from Postgres and presets, then the adapter's `semantic_metric_overlays`."""

from __future__ import annotations

import re
from collections.abc import Iterable
from enum import StrEnum
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel

from arp.platform.semantic.key_figures import KEY_FIGURES, formula_lines


class AggregationPolicy(StrEnum):
    SUM = "sum"
    MV_WEIGHTED_AVG = "mv_weighted_avg"
    EVIC_WEIGHTED = "evic_weighted"
    RATIO_OF_SUMS = "ratio_of_sums"
    LATEST = "latest"
    COUNT = "count"
    COUNT_DISTINCT = "count_distinct"
    NON_ADDITIVE = "non_additive"


P = AggregationPolicy
_ALLOWED: dict[AggregationPolicy, tuple[AggregationPolicy, ...]] = {
    P.NON_ADDITIVE: (P.LATEST, P.COUNT, P.COUNT_DISTINCT),
}


class InvalidAggregationError(ValueError):
    """A numeric aggregation the metric's policy forbids; the API answers it with HTTP 422."""


def allowed_aggregations(policy: AggregationPolicy) -> tuple[AggregationPolicy, ...]:
    return _ALLOWED.get(policy, (policy,))


def check_aggregation(metric_id: str, policy: AggregationPolicy, requested: str) -> AggregationPolicy:
    """`requested` if `policy` allows it, else `InvalidAggregationError` naming the allowed operations."""
    allowed = allowed_aggregations(policy)
    if requested not in allowed:
        raise InvalidAggregationError(
            f"aggregation '{requested}' not allowed for {metric_id}; allowed: {', '.join(allowed)}")
    return AggregationPolicy(requested)


RelationType = Literal["part_of", "sum_of", "ratio_of", "le_of", "alias_of", "xbrl_equivalent"]


class MetricRelation(BaseModel):
    kind: RelationType
    target: str


SourceKind = Literal["builtin", "extracted", "provider", "preset", "formula"]


class MetricDef(BaseModel):
    field_id: str
    name: str
    domain: str | None = None
    description: str = ""
    unit: str | None = None
    canonical_unit: str | None = None
    aggregation_policy: AggregationPolicy
    numerator_field_id: str | None = None
    denominator_field_id: str | None = None
    synonyms: list[str] = []
    xbrl_tags: list[str] = []
    relations: list[MetricRelation] = []
    source_kind: SourceKind
    source_field_id: str | None = None  # built-ins only: the stored field the metric reads
    provider_codes: list[str] = []
    retired: bool = False
    formula: str | None = None  # of a key figure ARP works out from stored figures
    object_type: str | None = None  # a field that states many values per company and period, one per object


class MetricOverlay(BaseModel):
    """One `semantic_metric_overlays` row; a set attribute replaces the metric's, synonyms are appended."""

    field_id: str
    aggregation_policy: AggregationPolicy | None = None
    numerator_field_id: str | None = None
    denominator_field_id: str | None = None
    synonyms: list[str] = []
    domain: str | None = None
    description_override: str | None = None


_DATA_TYPE_POLICY = {"currency_amount": P.SUM}


def default_policy(data_type: str, *, has_ratio: bool = False) -> AggregationPolicy:
    """Policy inferred from `FieldDataType`: currency amounts sum, a share with a declared ratio is a ratio of
    sums, everything else is non-additive."""
    if data_type == "percentage" and has_ratio:
        return P.RATIO_OF_SUMS
    return _DATA_TYPE_POLICY.get(data_type, P.NON_ADDITIVE)


def _b(field_id: str, name: str, domain: str, unit: str | None, policy: AggregationPolicy,
       source: str | None = None, **kw) -> MetricDef:
    return MetricDef(field_id=field_id, name=name, domain=domain, unit=unit, canonical_unit=unit,
                     aggregation_policy=policy, source_kind="builtin", source_field_id=source, **kw)


def _scope(n: int) -> list[str]:
    """What people and models call the scope's emissions besides its name (compared without case and punctuation)."""
    return [f"Scope {n}", f"GHG Scope {n}", f"Scope {n} GHG emissions", f"GHG emissions Scope {n}"]


BUILTIN_METRICS: tuple[MetricDef, ...] = (
    _b("market_value_eur", "Market value", "portfolio", "EUR", P.SUM, description="holdings.market_value_eur",
       synonyms=["holding value", "holding market value", "position value"]),
    _b("portfolio_weight_pct", "Portfolio weight", "portfolio", "%", P.SUM,
       description="A holding's market value as a share of the picked portfolios' total", synonyms=["weight", "weight_pct"]),
    _b("holding_count", "Holding count", "portfolio", None, P.COUNT),
    _b("waci", "Weighted average carbon intensity", "climate", "tCO2e / EUR M revenue", P.MV_WEIGHTED_AVG,
       "climate_carbon_intensity"),
    _b("scope1_emissions", "Scope 1 emissions", "climate", "tCO2e", P.SUM, "climate_scope1_tco2e", synonyms=_scope(1)),
    _b("scope2_emissions", "Scope 2 emissions", "climate", "tCO2e", P.SUM, "climate_scope2_tco2e", synonyms=_scope(2)),
    _b("scope3_emissions", "Scope 3 emissions", "climate", "tCO2e", P.SUM, "climate_scope3_tco2e", synonyms=_scope(3)),
    _b("financed_emissions_pcaf", "Financed emissions (PCAF)", "climate", "tCO2e", P.EVIC_WEIGHTED,
       description="PCAF attribution over climate_scope1_tco2e and climate_evic_eur_m"),
    _b("carbon_intensity", "Carbon intensity", "climate", "tCO2e / EUR M revenue", P.MV_WEIGHTED_AVG,
       "climate_carbon_intensity"),
    _b("tp_walk_share_pct", "Transition plan walk share", "transition", "%", P.MV_WEIGHTED_AVG),
    _b("tp_indicators_disclosed", "Transition plan indicators disclosed", "transition", None, P.LATEST),
    _b("tp_walk_count", "Transition plan walk count", "transition", None, P.LATEST),
    _b("tp_talk_count", "Transition plan talk count", "transition", None, P.LATEST),
    _b("tp_confidence_pct", "Transition plan confidence", "transition", "%", P.LATEST),
    _b("aligned_capex_eur", "Aligned CapEx", "transition", "EUR", P.SUM, "tp_aligned_capex_eur"),
    _b("total_capex_eur", "Total CapEx", "transition", "EUR", P.SUM, "tp_total_capex_eur"),
    _b("aligned_capex_share", "Aligned CapEx share", "transition", None, P.RATIO_OF_SUMS,
       numerator_field_id="aligned_capex_eur", denominator_field_id="total_capex_eur",
       relations=[MetricRelation(kind="ratio_of", target="aligned_capex_eur"),
                  MetricRelation(kind="ratio_of", target="total_capex_eur")]),
    _b("theme_revenue_share", "Theme revenue share", "rd_lab", None, P.MV_WEIGHTED_AVG),
    _b("theme_indirect_exposure", "Theme indirect exposure", "rd_lab", None, P.MV_WEIGHTED_AVG),
    _b("open_engagements", "Open engagements", "stewardship", None, P.COUNT),
    _b("open_commitments", "Open commitments", "stewardship", None, P.COUNT),
)


KEY_FIGURE_METRICS: tuple[MetricDef, ...] = tuple(
    MetricDef(field_id=k.id, name=k.name, domain="financials", description=k.says, unit=k.unit or None, aggregation_policy=P.NON_ADDITIVE,
              synonyms=list(k.synonyms), source_kind="formula", formula="; ".join(formula_lines(k)))
    for k in KEY_FIGURES
)


def _apply(metric: MetricDef, o: MetricOverlay) -> MetricDef:
    update: dict = {"synonyms": list(dict.fromkeys([*metric.synonyms, *o.synonyms]))}
    for attr in ("aggregation_policy", "numerator_field_id", "denominator_field_id", "domain"):
        if getattr(o, attr) is not None:
            update[attr] = getattr(o, attr)
    if o.description_override is not None:
        update["description"] = o.description_override
    return metric.model_copy(update=update)


# What people call a figure that a data provider delivers under one name; a built-in or extracted metric has its own synonyms.
_PROVIDER_SYNONYMS: dict[str, list[str]] = {
    "Revenue": ["revenues", "sales", "net sales", "turnover", "Umsatz"],
    "Net income": ["net profit", "profit", "earnings", "Gewinn", "Nettogewinn", "Jahresueberschuss", "Jahresüberschuss"],
    "Operating income": ["operating profit", "EBIT", "operatives Ergebnis", "Betriebsergebnis"],
    "Capex": ["capital expenditure", "capital expenditures", "Investitionen"],
    "R&D": ["research and development", "R&D spending", "R&D expense", "Forschung und Entwicklung"],
    "Free cash flow": ["FCF", "freier Cashflow"],
    "Operating cash flow": ["cash flow from operations", "operativer Cashflow"],
    "Diluted earnings per share": ["EPS", "diluted EPS", "earnings per share", "Gewinn je Aktie"],
    "Total assets": ["assets", "balance sheet total", "Bilanzsumme"],
    "Total liabilities": ["liabilities"],
    "Equity": ["shareholders equity", "stockholders equity", "Eigenkapital"],
    "Cash and cash equivalents": ["cash"],
    "Dividends paid": ["dividends", "Dividenden"],
    "Share buybacks": ["buybacks", "share repurchases", "Aktienrueckkaeufe", "Aktienrückkäufe"],
    "Net debt": ["Nettoverschuldung"],
    "Long-term debt": ["long term debt"],
    "Gross profit": ["Bruttogewinn"],
    "Goodwill": [],
    "Total debt": ["debt", "financial debt", "Finanzschulden"],
    "Interest expense": ["interest expenses", "Zinsaufwand"],
    "Income before tax": ["pre-tax income", "pretax income", "pre-tax profit", "profit before tax", "EBT", "Vorsteuergewinn", "Vorsteuerergebnis"],
    "Income tax": ["Ertragsteuern"],
    "Current assets": [],
    "Current liabilities": [],
    "Stock-based compensation": ["stock compensation", "share-based compensation"],
    "Selling, general and administrative expense": ["SG&A"],
}


def company_figures(metrics: Iterable[MetricDef]) -> list[MetricDef]:
    """The company figures with well-known names (revenue, net income, …), from whichever provider, and the key figures worked out from them."""
    return [m for m in metrics if m.source_kind == "formula" or (m.source_kind == "provider" and m.name in _PROVIDER_SYNONYMS)]


@lru_cache(maxsize=16_384)  # every catalog name is compared on each question
def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def metrics_named(value: str, metrics: Iterable[MetricDef]) -> list[MetricDef]:
    """The metrics `value` names, by id, name or synonym, compared without case and punctuation, then every other metric
    with one of those names: one figure can come from several sources."""
    metrics = list(metrics)
    direct = [m for m in metrics if m.field_id == value]
    if not direct:
        key = _norm(value)
        direct = [m for m in metrics if key and key in (_norm(m.field_id), _norm(m.name), *(_norm(s) for s in m.synonyms))]
    names = {_norm(m.name) for m in direct}
    return direct + [m for m in metrics if _norm(m.name) in names and m not in direct]


def merge_catalog(live: Iterable[MetricDef], overlays: Iterable[MetricOverlay]) -> list[MetricDef]:
    """Built-ins and key figures first, then live metrics with another id, each with its overlay applied."""
    by_id: dict[str, MetricDef] = {m.field_id: m for m in (*BUILTIN_METRICS, *KEY_FIGURE_METRICS)}
    for m in live:
        known = _PROVIDER_SYNONYMS.get(m.name) if m.source_kind == "provider" else None
        by_id.setdefault(m.field_id, m.model_copy(update={"synonyms": [*m.synonyms, *known]}) if known else m)
    for o in overlays:
        if o.field_id in by_id:
            by_id[o.field_id] = _apply(by_id[o.field_id], o)
    return list(by_id.values())


def _words(q: str) -> list[str]:
    """The query's words, lower-cased, a trailing `s` dropped from those longer than 3 letters."""
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in q.casefold().split()]


def _matches(m: MetricDef, q: str) -> bool:
    """The whole query is a substring of one of the metric's texts, or every word of it is one of the metric's
    id, name, description and synonyms put together, in any order (spec code-mode-eval D6)."""
    q = q.casefold()
    hay = [m.field_id, m.name, m.description, *m.synonyms, *m.xbrl_tags, *m.provider_codes]
    if any(q in h.casefold() for h in hay):
        return True
    text = " ".join([m.field_id, m.name, m.description, *m.synonyms]).casefold()
    return all(w in text for w in _words(q))


def search_catalog(
    metrics: Iterable[MetricDef], *, q: str | None = None, domain: str | None = None, include_retired: bool = False,
) -> list[MetricDef]:
    """Filter by keyword (id, name, description, synonym, XBRL tag or provider code), domain and retirement."""
    return [
        m for m in metrics
        if (include_retired or not m.retired)
        and (domain is None or m.domain == domain)
        and (not q or _matches(m, q))
    ]
