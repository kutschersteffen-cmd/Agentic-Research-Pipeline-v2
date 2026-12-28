"""`query_companies`: one read that selects companies, puts metrics beside them, filters, ranks and counts them
(spec agent-layer-parity). `query_facts` lists stored values and cuts at a limit, so a ranking built on it can be wrong;
here every company is compared before the cut, on whole-company annual values of one source per company."""

from __future__ import annotations

import re
import statistics
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from arp.core.auth import Principal
from arp.core.fiscal_year import fiscal_year_of
from arp.core.gics import sector_name
from arp.core.regions import country_name
from arp.platform.semantic import registry, working
from arp.platform.semantic.key_figure_values import KeyFigureValues, NoValue, amount, work_out
from arp.platform.semantic.key_figure_working import note_inputs
from arp.platform.semantic.key_figures import BY_ID, formula_lines
from arp.platform.semantic.metrics import MetricDef, metrics_named
from arp.platform.semantic.ports import CompanyInfo, StoredFact
from arp.platform.semantic.query_engine import (
    HOLDINGS_GRANT,
    SemanticAccessError,
    SemanticQueryError,
    UnknownMetricError,
    _catalog,
    _company_refs,
    _formula_inputs,
    _gather,
    _Picked,
    _portfolio_name,
    _stored_fields,
    _whole_company,
)
from arp.platform.semantic.trust import DEFAULT_TRUST_FLOOR, ProvenanceEnvelope, TrustFloor

_CURRENCY = re.compile(r"[A-Z]{3}\b")
NEWEST_WITHIN = timedelta(days=913)  # 2.5 years: a company whose newest value is older does not rank beside current ones
NAMED_MISSING = 25
SHOWN_INPUTS = 5
MAX_ROWS = 200
NO_GROUP = "(unknown)"


class CompanyColumn(BaseModel):
    metric: str = Field(min_length=1)  # a metric id or name
    divided_by: str | None = None  # a second metric of the same period: net income divided_by revenue is the net margin
    growth_years: int | None = Field(None, ge=1, le=10)  # the change over so many years, in percent
    # Bounds count in ones, not in the unit the metric is shown in: 50 billion is 50000000000, and 20 % is 20.
    above: float | None = Field(None, description="Keep values greater than this, in ones: 50 billion is 50000000000; 20 percent is 20.")
    below: float | None = Field(None, description="Keep values less than this, in ones.")
    min: float | None = Field(None, description="Keep values of at least this, in ones.")
    max: float | None = Field(None, description="Keep values of at most this, in ones.")
    currency: str | None = Field(None, description="The currency the question names for the bound, as an ISO code, else leave out.")

    @model_validator(mode="after")
    def _one_kind(self) -> CompanyColumn:
        if self.divided_by and self.growth_years:
            raise ValueError("use divided_by or growth_years, not both")
        return self

    @property
    def bounds(self) -> dict[str, float]:
        return {k: b for k in ("above", "below", "min", "max") if (b := getattr(self, k)) is not None}

    def keeps(self, value: float | None, scale: int) -> bool:
        """`value` counts in `scale`: 153770 in "USD million" is 153,770,000,000."""
        if not self.bounds:
            return True
        value = None if value is None else value * scale
        return (value is not None and (self.above is None or value > self.above) and (self.below is None or value < self.below)
                and (self.min is None or value >= self.min) and (self.max is None or value <= self.max))


class QueryCompaniesRequest(BaseModel):
    columns: list[CompanyColumn] = Field(min_length=1, max_length=6)
    portfolio_ids: list[str] | None = None  # only companies these portfolios hold
    company_ids: list[str] | None = None
    sectors: list[str] | None = None
    countries: list[str] | None = None
    fiscal_year: int | None = Field(None, ge=1990, le=2100)  # None: each company's newest year
    sort_column: int = Field(0, ge=0)  # index into columns
    order: Literal["desc", "asc"] = "desc"
    group_by: Literal["sector", "country"] | None = None
    limit: int = Field(10, ge=1, le=MAX_ROWS)  # by default every company of company_ids
    trust_floor: TrustFloor = DEFAULT_TRUST_FLOOR

    @field_validator("portfolio_ids", "company_ids", "sectors", "countries", mode="before")
    @classmethod
    def _empty_is_no_filter(cls, value: Any) -> Any:
        return None if value == [] else value

    @model_validator(mode="after")
    def _every_named_company(self) -> QueryCompaniesRequest:
        if self.company_ids and "limit" not in self.model_fields_set:
            self.limit = min(MAX_ROWS, max(self.limit, len(self.company_ids)))
        return self

    @model_validator(mode="after")
    def _sort_exists(self) -> QueryCompaniesRequest:
        if self.sort_column >= len(self.columns):
            raise ValueError("sort_column is not one of the columns")
        return self


class ColumnInfo(BaseModel):
    key: str
    unit: str | None
    companies_with_value: int  # of the matching companies, as the median and the total
    median: float | None
    total: float | None  # None for a ratio, a growth rate and per-share values


class CompanyGroup(BaseModel):
    key: str
    companies: int
    median: float | None  # of the sort column
    total: float | None


class OtherYear(BaseModel):
    """A year that ends in January to May has two names: Home Depot calls the one to February 2025 its fiscal 2024."""

    company: str
    value: float
    unit: str | None
    period_end: str


class KeyFigureInput(BaseModel):
    """A stored figure that went into a key figure."""

    company: str
    figure: str  # "Revenue"; of another year than the newest one shown, as the balance an average starts from, "Equity 2024"
    value: float
    unit: str | None
    period_end: str


class ReportedValue(BaseModel):
    """A value in the currency of the company's own report, where the column shows it converted."""

    company_id: str
    company: str
    column: str
    value: float
    unit: str
    period_end: str | None


class QueryCompaniesResponse(BaseModel):
    columns: list[ColumnInfo]
    rows: list[dict[str, Any]]  # rank, company, company_id, country, sector, weight_pct, then one entry per column, and period_end
    companies_in_scope: int
    companies_matching: int  # with a value in the sort column and inside every bound; the ranking covers all of them
    companies_with_value: int  # in the sort column, whatever the bounds
    companies_without_value: list[str] = []  # by name, when they are few: a large company may be missing from a ranking
    other_units: dict[str, str] = {}  # company -> the unit of its value, which cannot be compared with the rest
    also_that_year: list[OtherYear] = []  # for named companies: the sort column's value of the year `fiscal_year` can also mean
    as_reported: list[ReportedValue] = []  # for named companies that report in another currency than the column
    portfolio_names: list[str] = []
    sorted_by: str = ""  # the key of the column the ranking and the groups are about
    formulas: list[str] = []  # of the key figures in the columns, as ARP worked them out: "Net margin = Net income / Revenue"
    inputs: list[KeyFigureInput] = []  # what went into the key figures, for up to SHOWN_INPUTS companies
    why_no_value: dict[str, NoValue] = {}  # company -> why its key figure in the sort column has none, for the companies of companies_without_value
    grouped_by: Literal["sector", "country"] | None = None
    groups: list[CompanyGroup] | None = None
    notes: list[str] = []
    provenance: ProvenanceEnvelope


@dataclass(frozen=True)
class _Cell:
    value: float
    unit: str | None
    period_end: str | None
    facts: tuple[StoredFact, ...] = ()  # the value itself; of a growth also the start, of a ratio also the divisor
    reported: tuple[float, str] | None = None  # the value and its unit before it was converted


# one company's annual values of one metric, from one source: period end (None: undated) -> fact
_Series = dict[str | None, StoredFact]


def _sources(name: str, catalog: list[MetricDef]) -> list[str]:
    """The stored fields behind a metric name: the same figure from several sources, in the order they are preferred."""
    found = metrics_named(name, catalog)
    if not found:
        raise UnknownMetricError(f"unknown field or metric: {name}")
    return sorted(set(_stored_fields([m.field_id for m in found], catalog).values()))


def _reported(sf: StoredFact) -> tuple[float, str] | None:
    """36,800 "EUR million" of a value stored as 41,560 "USD million"."""
    unit = sf.canonical_unit or sf.unit or ""
    if not sf.fx_rate or not sf.reported_currency or not _CURRENCY.match(unit):
        return None
    return amount(sf) / sf.fx_rate, sf.reported_currency + unit[3:]


def _compared(now: StoredFact, base: StoredFact) -> list[tuple[float | None, str | None]]:
    """The two values a growth compares: as the company reported them when both are in one currency, for the growth of the business and not of the rate."""
    own = [_reported(now), _reported(base)]
    if own[0] and own[1] and own[0][1] == own[1][1]:
        return [own[0], own[1]]
    return [(amount(sf), sf.canonical_unit or sf.unit) for sf in (now, base)]


def _series(facts: list[StoredFact]) -> dict[tuple[str, str], _Series]:
    """(company, field) -> its values."""
    out: dict[tuple[str, str], _Series] = defaultdict(dict)
    for sf in facts:
        out[(sf.company_uuid, sf.field_id)][sf.period_end] = sf
    return out


def _of_year(series: _Series, year: int) -> StoredFact | None:
    return next((series[p] for p in sorted((p for p in series if p), reverse=True) if fiscal_year_of(p) == year), None)


def _newest(cells: Iterable[_Cell | None]) -> _Cell | None:
    return max(filter(None, cells), key=lambda c: fiscal_year_of(c.period_end) if c.period_end else 0, default=None)  # the first of equals


class _Columns:
    """The value of each requested column for a company."""

    def __init__(self, req: QueryCompaniesRequest, catalog: list[MetricDef], today: date) -> None:
        self.req, self.today = req, today
        self.oldest = (today - NEWEST_WITHIN).isoformat()
        names = {n for c in req.columns for n in (c.metric, c.divided_by) if n}
        self.sources = {n: _sources(n, catalog) for n in names}
        self.labels = {n: metrics_named(n, catalog)[0].name for n in names}
        self.stale: set[str] = set()
        self.any_age = False

    def key(self, col: CompanyColumn) -> str:
        if col.divided_by:
            return f"{self.labels[col.metric]} / {self.labels[col.divided_by]}"
        years = f"{col.growth_years} year{'s' if col.growth_years != 1 else ''}"
        return self.labels[col.metric] + (f" growth, {years}" if col.growth_years else "")

    def _current(self, series: _Series, cid: str) -> StoredFact | None:
        if self.req.fiscal_year is not None:
            return _of_year(series, self.req.fiscal_year)
        if not series:
            return None
        newest = max(series, key=lambda p: p or "")
        if newest is not None and newest < self.oldest and not self.any_age:
            self.stale.add(cid)
            return None
        return series[newest]

    def cell(self, col: CompanyColumn, cid: str, values: dict[tuple[str, str], _Series]) -> _Cell | None:
        """The newest value of any source; of one year's values the preferred source's.
        A company the person named shows its newest value however old it is, with the date; a ranking leaves old ones out."""
        found = self._first(col, cid, values)
        if found is not None:
            self.stale.discard(cid)  # one source was old, the next one is not
        if found is None and cid in self.stale and self.req.company_ids is not None:
            self.any_age = True
            found = self._first(col, cid, values)
            self.any_age = False
            self.stale.discard(cid)
        return found

    def _first(self, col: CompanyColumn, cid: str, values: dict[tuple[str, str], _Series]) -> _Cell | None:
        series = [values.get((cid, stored), {}) for stored in self.sources[col.metric]]
        if not col.divided_by:
            return _newest(self._single(s, col.growth_years, cid) for s in series)
        # both figures from one source if any has both; emissions per revenue need two
        return next(filter(None, (_newest(self._ratio(s, col.divided_by, cid, values, one_source) for s in series) for one_source in (True, False))), None)

    def _single(self, series: _Series, growth_years: int | None, cid: str) -> _Cell | None:
        now = self._current(series, cid)
        if now is None:
            return None
        if growth_years is None:
            return _Cell(amount(now), now.canonical_unit or now.unit, now.period_end, (now,), _reported(now))
        base = _of_year(series, fiscal_year_of(now.period_end) - growth_years) if now.period_end else None
        if base is None:
            return None
        (value, _), (start, _) = _compared(now, base)
        if not start or start < 0:  # growth from nothing or from a loss has no meaning
            return None
        return _Cell((value / start - 1) * 100, "%", now.period_end, (now, base))

    def _ratio(self, series: _Series, divisor: str, cid: str, values: dict[tuple[str, str], _Series], one_source: bool) -> _Cell | None:
        for stored in self.sources[divisor]:
            other = values.get((cid, stored), {})
            top = self._current({p: f for p, f in series.items() if p in other and (not one_source or f.source == other[p].source)}, cid)
            below = amount(other[top.period_end]) if top else None
            if not below or below < 0:  # a margin on no revenue, or debt over negative equity, misleads
                continue
            units = (top.canonical_unit or top.unit, other[top.period_end].canonical_unit or other[top.period_end].unit)
            same = units[0] == units[1]
            if not same and all(_CURRENCY.match(u or "") for u in units):  # EUR over USD is no margin
                continue
            return _Cell(amount(top) / below * (100 if same else 1), "%" if same else f"{units[0]} / {units[1]}", top.period_end, (top, other[top.period_end]))
        return None


def _scope(req: QueryCompaniesRequest, who: Principal) -> tuple[dict[str, CompanyInfo], dict[str, float] | None, str | None]:
    """The companies in scope, their weight in the picked portfolios in percent, and the holdings' date."""
    resolver = registry.get("EntityResolver")
    weights, as_of = None, None
    if req.portfolio_ids is not None:
        if HOLDINGS_GRANT not in who.roles:
            raise SemanticAccessError(f"Requires role '{HOLDINGS_GRANT}'")
        rows = registry.get("HoldingsSource").holdings(req.portfolio_ids, None)
        total = sum(h.market_value_eur for h in rows)
        held: dict[str, float] = defaultdict(float)
        dimensions = {}
        for h in rows:
            if h.company_uuid:
                held[h.company_uuid] += h.market_value_eur
                dimensions[h.company_uuid] = h.dimensions
        weights = {cid: mv * 100 / total if total else 0.0 for cid, mv in held.items()}
        as_of = max((h.as_of_date for h in rows), default=None)
        companies = {c.company_uuid: CompanyInfo(c.company_uuid, c.name, dimensions[c.company_uuid].get("country") or c.country,
                                                 dimensions[c.company_uuid].get("sector") or c.sector, c.is_restricted)
                     for c in resolver.companies() if c.company_uuid in held}
    else:
        companies = {c.company_uuid: c for c in resolver.companies()}
    if req.company_ids is not None:
        wanted, _unmapped = _company_refs(req.company_ids)
        companies = {cid: c for cid, c in companies.items() if cid in set(wanted)}
    return companies, weights, as_of


def _in(value: str | None, wanted: list[str] | None, canonical) -> bool:
    return wanted is None or (value is not None and canonical(value) in {canonical(w) for w in wanted})


def _check_known(wanted: list[str] | None, have: set[str], canonical, what: str) -> None:
    """A sector or country no company has would answer "none", which reads as a fact."""
    for name in wanted or []:
        if canonical(name) not in have:
            raise SemanticQueryError(f'no company has the {what} "{name}"; there are: {", ".join(sorted(have)[:40])}')


def _unit(cells: list[_Cell]) -> str | None:
    units: dict[str | None, int] = defaultdict(int)
    for c in cells:
        units[c.unit] += 1
    return max(units, key=lambda u: units[u]) if units else None


_SCALES = {"thousand": 10**3, "million": 10**6, "billion": 10**9}


def _scale(unit: str | None) -> int:
    """What one of the unit is worth in ones: a million for "USD million"."""
    return next((n for word, n in _SCALES.items() if unit and "/" not in unit and re.search(rf"\b{word}s?\b", unit)), 1)


def _check_bounds(col: CompanyColumn, key: str, unit: str | None) -> str | None:
    """A bound that must have been written in the metric's own unit would match every company or none. The note says when
    the question's currency is not the stored one."""
    scale = _scale(unit)
    for name, bound in col.bounds.items():
        if 0 < abs(bound) < scale:
            raise SemanticQueryError(f"{name}={bound:g} for {key} is too small: give the bound in ones, so 50 billion is 50000000000")
    stored = _CURRENCY.match(unit or "")
    if col.bounds and col.currency and stored and stored[0] != col.currency.strip().upper():
        return f"The question's limit is in {col.currency.strip().upper()}, {key} is stored in {stored[0]}: compared without converting"
    return None


def _total(values: list[float], unit: str | None) -> float | None:
    return sum(values) if values and unit and unit != "%" and "/" not in unit and "per " not in unit else None


def _median(values: list[float]) -> float | None:
    return statistics.median(values) if values else None


def query_companies(req: QueryCompaniesRequest, who: Principal) -> QueryCompaniesResponse:
    catalog = _catalog()
    today = datetime.now(UTC).date()
    cols = _Columns(req, catalog, today)
    companies, weights, as_of = _scope(req, who)
    _check_known(req.sectors, {sector_name(c.sector) for c in companies.values() if c.sector}, sector_name, "sector")
    _check_known(req.countries, {country_name(c.country) for c in companies.values() if c.country}, country_name, "country")
    companies = {cid: c for cid, c in companies.items()
                 if _in(c.sector, req.sectors, sector_name) and _in(c.country, req.countries, country_name)}
    every = req.portfolio_ids is None and req.company_ids is None
    fields = sorted({s for sources in cols.sources.values() for s in sources})
    key_figures, inputs = [f for f in fields if f in BY_ID], _formula_inputs(fields, catalog)
    stored = sorted({*fields, *inputs} - {*key_figures})
    picked = _Picked(_gather(None if every else sorted(companies), stored, period_end=None, as_of=None), req.trust_floor, who)
    picked.rows = [(sf, pick) for sf, pick in picked.rows if sf.company_uuid in companies]
    facts = _whole_company(picked.rows)
    worked_out = work_out(facts, key_figures, inputs)
    values = _series([*facts, *(worked_out.facts if req.fiscal_year else worked_out.still_current())])

    cells = {cid: [cols.cell(col, cid, values) for col in req.columns] for cid in companies}
    notes, infos, other_units = [], [], {}
    for i, col in enumerate(req.columns):
        unit = _unit([row[i] for row in cells.values() if row[i]])
        other = [cid for cid, row in cells.items() if row[i] and row[i].unit != unit]
        if i == req.sort_column:
            other_units = {companies[cid].name: cells[cid][i].unit or "no unit" for cid in other}
        for cid in other:  # a figure in another unit cannot be ranked beside the rest
            cells[cid][i] = None
        if other:
            notes.append(f"{len(other)} companies left out of {cols.key(col)}: their value is not in {unit}")
        if note := _check_bounds(col, cols.key(col), unit):
            notes.append(note)
        infos.append((f"{cols.key(col)}, {unit}" if unit else cols.key(col), unit))
    matching = [cid for cid, row in cells.items() if row[req.sort_column] is not None
                and all(col.keeps(cell.value if cell else None, _scale(unit))
                                                         for col, cell, (_key, unit) in zip(req.columns, row, infos, strict=True))]
    sign = -1 if req.order == "desc" else 1
    matching.sort(key=lambda cid: (sign * cells[cid][req.sort_column].value, companies[cid].name))

    if working.recording():
        working.note(_working(req, cols, companies, matching, cells, infos))
        note_inputs(worked_out, (f for cid in matching for cell in cells[cid] if cell for f in cell.facts), {cid: c.name for cid, c in companies.items()})
    missing = sorted(companies[cid].name for cid, row in cells.items()
                     if row[req.sort_column] is None and companies[cid].name not in other_units)
    left_out = missing if len(missing) <= NAMED_MISSING else []
    return QueryCompaniesResponse(
        columns=[_column_info(key, unit, i, cells, matching) for i, (key, unit) in enumerate(infos)],
        rows=[_row(rank, companies[cid], [k for k, _ in infos], cells[cid], weights) for rank, cid in enumerate(matching[:req.limit], 1)],
        companies_in_scope=len(companies), companies_matching=len(matching),
        companies_with_value=_with_value(cells, req.sort_column),
        other_units=dict(sorted(other_units.items())[:NAMED_MISSING]),
        companies_without_value=left_out,
        formulas=list(dict.fromkeys(line for col in req.columns for n in (col.metric, col.divided_by) if n
                                    for f in cols.sources[n] if f in BY_ID for line in formula_lines(BY_ID[f]))),
        inputs=_inputs(req, cols, worked_out, matching[:req.limit], cells, companies),
        why_no_value=_why_no_value(req, cols, worked_out.why_not, values, {cid: c.name for cid, c in companies.items() if c.name in left_out}),
        also_that_year=_also_that_year(req, catalog, today, companies, values),
        as_reported=_as_reported(req, companies, matching[:req.limit], cells, [k for k, _ in infos]),
        portfolio_names=[_portfolio_name(p) for p in req.portfolio_ids or []],
        sorted_by=infos[req.sort_column][0], grouped_by=req.group_by,
        groups=_groups(req, companies, matching, cells, infos[req.sort_column][1]) if req.group_by else None,
        notes=notes + _coverage_notes(req, cols, cells, len(companies)),
        provenance=picked.envelope(req.trust_floor, as_of, missing_count=len(missing),
                                   restricted_issuers=sorted(c for c in matching[:req.limit] if companies[c].is_restricted)),
    )


def _working(req: QueryCompaniesRequest, cols: _Columns, companies: dict[str, CompanyInfo], matching: list[str],
             cells: dict[str, list[_Cell | None]], infos: list[tuple[str, str | None]]) -> working.Working:
    """Every company of the ranking with the stored values behind its figures, for the audit trail."""
    columns, formulas = ["rank", "company", "group"], []
    for i, (col, (key, _)) in enumerate(zip(req.columns, infos, strict=True), 1):
        main = "worked out" if any(f in BY_ID for f in cols.sources[col.metric]) else "value"
        inputs = [f"{side} {i}" for side in (main, "divisor" if col.divided_by else "earlier value")[: 1 + bool(col.divided_by or col.growth_years)]]
        columns += [f"{name}{part}" for name in inputs for part in ("", " unit", " period", " source", " trust")]
        columns.append(key)
        if col.divided_by or col.growth_years:
            share = infos[i - 1][1] == "%"
            formulas.append(working.RowFormula(key, "growth" if col.growth_years else "share" if share else "ratio", *inputs))
    canonical = sector_name if req.group_by == "sector" else country_name

    def row(rank: int, cid: str) -> list[Any]:
        name = getattr(companies[cid], req.group_by) if req.group_by else None
        out: list[Any] = [rank, companies[cid].name, canonical(name) if name else NO_GROUP if req.group_by else None]
        for col, cell in zip(req.columns, cells[cid], strict=True):
            facts = cell.facts if cell else ()
            used = _compared(*facts) if col.growth_years and facts else [(amount(sf), sf.canonical_unit or sf.unit) for sf in facts]
            for n in range(1 + bool(col.divided_by or col.growth_years)):
                out += [*used[n], facts[n].period_end, facts[n].source, str(facts[n].tier)] if n < len(facts) else [None] * 5
            out.append(cell.value if cell else None)
        return out

    key, unit = infos[req.sort_column]
    values = [cells[cid][req.sort_column].value for cid in matching]
    figures = [working.Figure("median", _median(values), key, median=True)] if len(values) > 1 else []
    if len(values) > 1 and (total := _total(values, unit)) is not None:
        figures.append(working.Figure("total", total, key))
    if req.group_by:
        figures += [f for g in _groups(req, companies, matching, cells, unit) for f in (
            working.Figure(f"{g.key}: median", g.median, key, where=("group", g.key), median=True),
            *([working.Figure(f"{g.key}: total", g.total, key, where=("group", g.key))] if g.total is not None else []))]
    return working.Working("compare_companies", columns, [row(n, cid) for n, cid in enumerate(matching, 1)], figures, formulas,
                           {"metric": cols.key(req.columns[req.sort_column]), "in_scope": len(companies), "matching": len(matching), "order": req.order})


def _inputs(req: QueryCompaniesRequest, cols: _Columns, worked_out: KeyFigureValues, shown: list[str], cells: dict[str, list[_Cell | None]],
            companies: dict[str, CompanyInfo]) -> list[KeyFigureInput]:
    """What went into every shown value that rests on a key figure. A figure of another year than the newest one shown carries its year."""
    if len(shown) > SHOWN_INPUTS:
        return []
    out = []
    for cid in shown:
        used: dict[tuple[str, int], StoredFact] = {}
        for col, cell in zip(req.columns, cells[cid], strict=True):
            if cell and any(f.field_id in BY_ID for f in cell.facts):
                for metric, fact in zip((col.metric, col.divided_by or col.metric), cell.facts, strict=False):
                    behind = worked_out.inputs.get((cid, fact.field_id, fact.period_end), [(cols.labels[metric], fact)])
                    used |= {(name, fiscal_year_of(f.period_end)): f for name, f in behind}
        newest = max((year for _, year in used), default=0)
        out += [KeyFigureInput(company=companies[cid].name, figure=name if year == newest else f"{name} {year}", value=amount(f),
                               unit=f.canonical_unit or f.unit, period_end=f.period_end) for (name, year), f in used.items()]
    return out


def _why_no_value(req: QueryCompaniesRequest, cols: _Columns, why_not: dict[tuple[str, str], dict[int, NoValue]], values: dict[tuple[str, str], _Series],
                  names: dict[str, str]) -> dict[str, NoValue]:
    """The reason of the asked fiscal year, else of the newest one. A key figure that has a value for that year or a later one is not the reason,
    but the value its growth starts from may be."""
    column, out = req.columns[req.sort_column], {}
    for cid, name in names.items():
        for figure in (f for n in (column.metric, column.divided_by) if n for f in cols.sources[n] if f in BY_ID):
            reasons, series = why_not.get((cid, figure)) or {}, values.get((cid, figure), {})
            year = req.fiscal_year or max(reasons, default=0)
            newest_value = max((fiscal_year_of(p) for p in series if p), default=0)
            if year in reasons and (req.fiscal_year or newest_value < year):
                out.setdefault(name, reasons[year])
            elif column.growth_years and series:
                start = (req.fiscal_year or newest_value) - column.growth_years
                reason = "not_positive" if _of_year(series, start) else "missing"
                out.setdefault(name, NoValue(reason=reason, figure=f"{cols.labels[column.metric]} {start}"))
    return out


EARLY_YEAR_END = 5  # May


def _also_that_year(req: QueryCompaniesRequest, catalog: list[MetricDef], today: date, companies: dict[str, CompanyInfo],
                    values: dict[tuple[str, str], _Series]) -> list[OtherYear]:
    if req.fiscal_year is None or req.company_ids is None:
        return []
    following = _Columns(req.model_copy(update={"fiscal_year": req.fiscal_year + 1}), catalog, today)
    found = [(c.name, following.cell(req.columns[req.sort_column], cid, values)) for cid, c in companies.items()]
    return [OtherYear(company=name, value=cell.value, unit=cell.unit, period_end=cell.period_end) for name, cell in found
            if cell and cell.period_end and int(cell.period_end[5:7]) <= EARLY_YEAR_END]


def _as_reported(req: QueryCompaniesRequest, companies: dict[str, CompanyInfo], shown: list[str], cells: dict[str, list[_Cell | None]],
                 keys: list[str]) -> list[ReportedValue]:
    if req.company_ids is None:
        return []
    return [ReportedValue(company_id=cid, company=companies[cid].name, column=key, value=round(cell.reported[0], 4), unit=cell.reported[1], period_end=cell.period_end)
            for cid in shown for key, cell in zip(keys, cells[cid], strict=True) if cell and cell.reported]


def _with_value(cells: dict[str, list[_Cell | None]], i: int) -> int:
    return sum(row[i] is not None for row in cells.values())


def _coverage_notes(req: QueryCompaniesRequest, cols: _Columns, cells: dict[str, list[_Cell | None]], in_scope: int) -> list[str]:
    key = cols.key(req.columns[req.sort_column])
    have = _with_value(cells, req.sort_column)
    notes = [f"{have} of {in_scope} companies have a value for {key}; the others are not compared"] if have < in_scope else []
    old = [cid for cid in cols.stale if cells[cid][req.sort_column] is None]
    if old:
        notes.append(f"{len(old)} companies left out: their newest value is older than {cols.oldest}")
    return notes


def _column_info(key: str, unit: str | None, i: int, cells: dict[str, list[_Cell | None]], matching: list[str]) -> ColumnInfo:
    values = [cells[cid][i].value for cid in matching if cells[cid][i]]
    return ColumnInfo(key=key, unit=unit, companies_with_value=len(values), median=_median(values), total=_total(values, unit))


def _row(rank: int, company: CompanyInfo, keys: list[str], cells: list[_Cell | None], weights: dict[str, float] | None) -> dict[str, Any]:
    row: dict[str, Any] = {"rank": rank, "company": company.name, "company_id": company.company_uuid,
                           "country": company.country and country_name(company.country), "sector": company.sector and sector_name(company.sector)}
    if weights is not None:
        row["weight_pct"] = weights[company.company_uuid]
    row |= {key: cell.value if cell else None for key, cell in zip(keys, cells, strict=True)}
    periods = {key: cell.period_end for key, cell in zip(keys, cells, strict=True) if cell and cell.period_end}
    if len(set(periods.values())) <= 1:
        return {**row, "period_end": next(iter(periods.values()), None)}
    return row | {f"{key} period_end": p for key, p in periods.items()}


def _groups(req: QueryCompaniesRequest, companies: dict[str, CompanyInfo], matching: list[str], cells: dict[str, list[_Cell | None]],
            unit: str | None) -> list[CompanyGroup]:
    canonical = sector_name if req.group_by == "sector" else country_name
    members: dict[str, list[float]] = defaultdict(list)
    for cid in matching:
        name = getattr(companies[cid], req.group_by)
        members[canonical(name) if name else NO_GROUP].append(cells[cid][req.sort_column].value)
    groups = [CompanyGroup(key=k, companies=len(v), median=_median(v), total=_total(v, unit)) for k, v in members.items()]
    return sorted(groups, key=lambda g: (-g.companies, g.key))
