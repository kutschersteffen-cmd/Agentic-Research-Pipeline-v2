"""Finds what companies state that tariffs cost them, and sets it against their own year. A rule, no language model."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from pydantic import Field

from arp.domains.data_hub.public import ReportSection
from arp.domains.rd_lab.company_risks.contents import ANSWER, Figures, RiskMeasure, TariffAmount, TariffReports

KEY = "tariffs"  # the category these amounts belong to
WORD = "tariff"
_OWN_PRICES = "Utilities"  # there a tariff is the regulated price
_LONGEST = 900
_AROUND = 70  # characters before an amount that say what it is

# "US$" counts, "R$" and "NT$" are other currencies
_AMOUNT = r"(?<![A-RT-Z])\$ ?(?P<number>\d[\d,]*(?:\.\d+)?) ?(?P<unit>million|billion)"
_AMOUNT_FIRST = re.compile(_AMOUNT + r"(?: or [\d.]+%)?(?: [\w.\-]+){0,6}? (?:in|of|from)(?: [\w.\-]+){0,4}? tariffs?\b", re.IGNORECASE)
_TARIFF_FIRST = re.compile(r"\btariffs?\b(?P<between>[^$;•]{0,200}?)" + _AMOUNT, re.IGNORECASE)
_NOT_YET = re.compile(r"\bwill\b|expect|anticipat|\bcould\b|\bmay\b|\bwould\b|project|estimates? (?:the|an|it)\b|less than|up to", re.IGNORECASE)
_CASH = re.compile(r"refund|recover|receivable|reimburs|\bpaid\b|remitted", re.IGNORECASE)
_OF_CASH = re.compile(r" (?:on|in) our cash")
_OTHER_AMOUNT = re.compile(
    r"impairment|bonds|initiatives|\bprices?\b|pricing|partially offset|as well as|\band (?:an? )?(?:approximately )?$|of which", re.IGNORECASE)
_COST = re.compile(r"cost|impact|incurred|increase|reduc|lower|expense|amounted|\bdue to\b", re.IGNORECASE)
_SENTENCES = re.compile(r"(?<=[.;])\s+(?=[A-Z•(])|\n")


def reported(sections: Iterable[ReportSection], place: dict[str, int]) -> TariffReports:
    """The first cost and the first payment or refund that each company states. `place` gives a company's place in the collection."""
    costs: dict[int, TariffAmount] = {}
    cash: dict[int, RiskMeasure] = {}
    for section in sections:
        company = place.get(section.company_id)
        if company is None or section.sector == _OWN_PRICES:
            continue
        for sentence in _sentences(section.text):
            if (cost := _cost(sentence)) is not None:
                costs.setdefault(company, TariffAmount(company=company, usd_m=cost, quote=sentence))
            elif _is_cash(sentence):
                cash.setdefault(company, RiskMeasure(company=company, quote=sentence))
    return TariffReports(costs=list(costs.values()), cash=list(cash.values()))


def _sentences(text: str) -> list[str]:
    found = (" ".join(s.split()) for s in _SENTENCES.split(text))
    return [s for s in found if WORD in s.lower() and len(s) <= _LONGEST]


def _amounts(sentence: str) -> list[tuple[re.Match[str], str]]:
    """Each amount that stands close to the word, with what is said up to it. Forecasts are left out."""
    found = [m for pattern in (_AMOUNT_FIRST, _TARIFF_FIRST) for m in pattern.finditer(sentence)]
    said = [(m, sentence[max(0, m.start() - _AROUND):m.end()]) for m in found]
    return [(m, words) for m, words in said if not _NOT_YET.search(words)]


def _of_cash(sentence: str, amount: re.Match[str], said: str) -> bool:
    return bool(_CASH.search(said + sentence[amount.end():amount.end() + 60]) or _OF_CASH.match(sentence, amount.end()))


def _cost(sentence: str) -> float | None:
    for amount, said in _amounts(sentence):
        between = amount.groupdict().get("between") or ""
        if not _of_cash(sentence, amount, said) and not _OTHER_AMOUNT.search(between) and _COST.search(said):
            return float(amount["number"].replace(",", "")) * (1000 if amount["unit"].lower() == "billion" else 1)
    return None


def _is_cash(sentence: str) -> bool:
    return any(_of_cash(sentence, amount, said) for amount, said in _amounts(sentence))


class TariffCost(TariffAmount):
    """The stated cost beside the last reported year; the shares are fractions."""

    model_config = ANSWER

    year: int | None = None
    revenue_share: float | None = Field(default=None, description="How much higher prices would have to be to cover it.")
    income_share: float | None = Field(default=None, description="Of the operating income before the cost; null with a loss or without the figure.")
    operating_income: float | None = Field(default=None, description="USD m, after the cost.")


def beside_figures(costs: Sequence[TariffAmount], figures: dict[int, Figures]) -> list[TariffCost]:
    """The heaviest first, measured by operating income."""
    found = [_beside(cost, figures.get(cost.company)) for cost in costs]
    return sorted(found, key=lambda c: (c.income_share or 0, c.usd_m), reverse=True)


def _beside(cost: TariffAmount, year: Figures | None) -> TariffCost:
    if year is None:
        return TariffCost(**cost.model_dump())
    income = year.operating_income
    return TariffCost(
        **cost.model_dump(), year=year.year, revenue_share=cost.usd_m / year.revenue if year.revenue > 0 else None,
        income_share=cost.usd_m / (income + cost.usd_m) if income is not None and income > 0 else None, operating_income=income)
