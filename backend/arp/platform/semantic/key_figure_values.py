"""Works out key figures from a company's stored figures (spec key-figures). All inputs of a value come from one source, one fiscal year and
one currency. Where an input is missing or the result would mislead there is no value, and the reason is kept."""

from __future__ import annotations

import ast
import operator
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import Literal

from pydantic import BaseModel

from arp.core.fiscal_year import fiscal_year_of
from arp.platform.semantic.key_figures import AVERAGE, BY_ID, STORED, KeyFigure, name_of, tree
from arp.platform.semantic.ports import StoredFact
from arp.platform.semantic.trust import weakest

_ByYear = dict[int, StoredFact]
SMALL = 0.001  # of total assets: AbbVie's average equity of almost nothing would make its return on equity 15,000 %
_OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


class NoValue(BaseModel):
    """Why a key figure has no value: which figure is missing, stored only from another source than the rest, zero or less, tiny beside
    total assets, or outside the range the formula is made for; or the inputs are stored in different units."""

    reason: Literal["missing", "other_source", "not_positive", "too_small", "out_of_range", "different_units"]
    figure: str = ""


class _NoValue(Exception):
    def __init__(self, reason: str, figure: str = "") -> None:
        super().__init__(reason)
        self.why = NoValue(reason=reason, figure=figure)


@dataclass
class KeyFigureValues:
    facts: list[StoredFact] = field(default_factory=list)
    inputs: dict[tuple[str, str, str], list[tuple[str, StoredFact]]] = field(default_factory=dict)  # (company, key figure, period end) -> what went in
    why_not: dict[tuple[str, str], dict[int, NoValue]] = field(default_factory=dict)  # (company, key figure) -> per fiscal year, why there is none

    def still_current(self) -> list[StoredFact]:
        """Without the figures of companies whose newer year has the inputs but no meaningful result: last year's return on equity is no
        answer when the equity has since been used up."""
        ended = {key: max((y for y, why in reasons.items() if why.reason not in ("missing", "other_source")), default=0) for key, reasons in self.why_not.items()}
        return [f for f in self.facts if fiscal_year_of(f.period_end) > ended[(f.company_uuid, f.field_id)]]


def amount(fact: StoredFact) -> float | None:
    if fact.canonical_value is not None:
        return fact.canonical_value
    return float(fact.value) if isinstance(fact.value, int | float) and not isinstance(fact.value, bool) else None


def work_out(facts: Iterable[StoredFact], figure_ids: Iterable[str], key_of: dict[str, str]) -> KeyFigureValues:
    """The key figures of every company and fiscal year. `facts` are whole-company annual values, `key_of` maps their fields to the keys of
    STORED. Where two sources give a year, the first by name wins, as for stored figures."""
    by_company: dict[str, dict[str, dict[str, _ByYear]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(dict)))
    for f in sorted(facts, key=lambda f: f.period_end or ""):  # of two period ends in one fiscal year the later stays
        if f.period_end and f.field_id in key_of:
            by_company[f.company_uuid][f.source or ""][key_of[f.field_id]][fiscal_year_of(f.period_end)] = f
    out = KeyFigureValues()
    for company, sources in by_company.items():
        for figure in (BY_ID[i] for i in figure_ids):
            _company_figure(out, company, figure, [sources[s] for s in sorted(sources)])
    return out


def _company_figure(out: KeyFigureValues, company: str, figure: KeyFigure, sources: list[dict[str, _ByYear]]) -> None:
    years: dict[int, StoredFact | NoValue] = {}
    for stored in sources:
        for year in {y for by_year in stored.values() for y in by_year}:
            if isinstance(years.get(year), StoredFact):
                continue
            calculation = _Calculation(stored, year, sources)
            try:
                years[year] = fact = calculation.fact(figure)
            except _NoValue as none:
                years.setdefault(year, none.why)
            else:
                out.inputs[(company, figure.id, fact.period_end)] = [(name, f) for (name, _year), f in calculation.used.items()]
    out.facts += [f for f in years.values() if isinstance(f, StoredFact)]
    out.why_not[(company, figure.id)] = {y: why for y, why in years.items() if isinstance(why, NoValue)}


class _Calculation:
    """One fiscal year of one company from one source."""

    def __init__(self, stored: dict[str, _ByYear], year: int, every_source: list[dict[str, _ByYear]]) -> None:
        self.stored, self.year, self.every_source = stored, year, every_source
        self.used: dict[tuple[str, int], StoredFact] = {}  # by name and year: of a balance that is averaged also the year before

    def fact(self, figure: KeyFigure) -> StoredFact:
        value = self.value(figure, self.year)
        used = list(self.used.values())
        units = {f.canonical_unit or f.unit for f in used}
        if len(units) > 1:
            raise _NoValue("different_units")
        unit = figure.unit or units.pop()
        value *= 100 if unit == "%" else 1
        now = max((f for f in used if fiscal_year_of(f.period_end) == self.year), key=lambda f: f.period_end)
        rates = {(f.fx_rate, f.reported_currency) for f in used}
        rate, currency = rates.pop() if len(rates) == 1 else (None, None)  # EBITDA converts back to the reported currency at the rate of its parts
        return replace(now, field_id=figure.id, value=value, unit=unit, canonical_value=value, canonical_unit=unit, observation_id=None, citations=(),
                       tier=weakest(f.tier for f in used), fx_rate=rate, reported_currency=currency)

    def value(self, figure: KeyFigure, year: int) -> float:
        if figure.only_if:
            key, low, high = figure.only_if
            if not low <= self.named(key, year) <= high:
                raise _NoValue("out_of_range", name_of(key))
        return self.calculate(tree(figure.formula), year, figure.small_divisor)

    def named(self, key: str, year: int) -> float:
        if key not in STORED:
            return self.value(BY_ID[key], year)
        fact = self.stored.get(key, {}).get(year)
        if fact is None:
            elsewhere = any(year in stored.get(key, {}) for stored in self.every_source)
            raise _NoValue("other_source" if elsewhere else "missing", name_of(key))
        self.used[(name_of(key), year)] = fact
        return amount(fact)

    def calculate(self, node: ast.expr, year: int, small_divisor: bool = False) -> float:
        match node:
            case ast.Name(id=key):
                return self.named(key, year)
            case ast.Constant(value=number):
                return number
            case ast.Call(func=ast.Name(id=name), args=[balance]) if name == AVERAGE:
                ends = [self.calculate(balance, y) for y in (year, year - 1)]
                if min(ends) <= 0:  # half of a positive and a negative equity says nothing
                    raise _NoValue("not_positive", _said(balance))
                return sum(ends) / 2
            case ast.BinOp(left=left, op=op, right=right):
                a, b = self.calculate(left, year), self.calculate(right, year)
                if isinstance(op, ast.Div):
                    self.check_divisor(right, b, year, small_divisor)
                return _OPERATORS[type(op)](a, b)
        raise ValueError(f"not a part of a key figure's formula: {ast.unparse(node)}")

    def check_divisor(self, node: ast.expr, value: float, year: int, small_divisor: bool) -> None:
        """A margin on no revenue, or debt over negative equity, misleads."""
        if value <= 0:
            raise _NoValue("not_positive", _said(node))
        assets = self.stored.get("total_assets", {}).get(year)
        if assets and not small_divisor and value < SMALL * amount(assets):
            raise _NoValue("too_small", _said(node))


def _said(node: ast.expr) -> str:
    """The divisor in words: `average Equity`, `Revenue`."""
    names = " + ".join(name_of(n.id) for n in ast.walk(node) if isinstance(n, ast.Name) and n.id != AVERAGE)
    return f"average {names}" if isinstance(node, ast.Call) else names
