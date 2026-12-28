"""What the pages of a theme show of the company risks: the risks that set its companies apart, and who names one of its words."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence

from pydantic import BaseModel, Field

from arp.domains.data_hub.public import ReportSection
from arp.domains.rd_lab.company_risks.contents import RiskCompany, RisksOverview
from arp.domains.rd_lab.company_risks.store import CompanyRiskStore

_RISKS_SHOWN = 4
_SAYS_NOTHING = "share"  # everyone warns about the share price
_LONGEST_QUOTE = 400


class ThemeCompanyRisk(BaseModel):
    key: str
    name: str
    heading: str
    named_by: int
    measure: str | None = Field(description="What the company says it does about it, as far as the rule found it.")


class ThemeCompanyRisks(BaseModel):
    company_id: str
    name: str
    sector: str
    url: str
    risks: list[ThemeCompanyRisk]


class ThemeRisks(BaseModel):
    collected: int = Field(description="Companies in the whole collection.")
    companies: list[ThemeCompanyRisks]
    without_report: int = Field(description="Companies of the theme that are not in the collection.")


def risks_of_theme(kept: CompanyRiskStore, members: set[str]) -> ThemeRisks:
    """For each company of the theme the risks that the fewest others name."""
    overview = kept.overview()
    counts = Counter(c for company in overview.companies for c in company.names)
    found = [(i, c) for i, c in enumerate(overview.companies) if c.company_id in members]
    rarest = {i: _rarest(overview, company, counts) for i, company in found}
    details = {c: kept.risk(overview.categories[c].key) for c in {c for chosen in rarest.values() for c in chosen}}

    def risk(company: int, category: int) -> ThemeCompanyRisk:
        detail = details[category]
        return ThemeCompanyRisk(
            key=overview.categories[category].key, name=overview.categories[category].name, named_by=counts[category],
            heading=next(m.heading for m in detail.mentions if m.company == company),
            measure=next((m.quote for said in detail.measures.values() for m in said if m.company == company), None))

    return ThemeRisks(
        collected=len(overview.companies), without_report=len(members) - len(found),
        companies=[ThemeCompanyRisks(company_id=c.company_id, name=c.name, sector=c.sector, url=c.url, risks=[risk(i, r) for r in rarest[i]])
                   for i, c in found])


def _rarest(overview: RisksOverview, company: RiskCompany, counts: Counter[int]) -> list[int]:
    telling = [c for c in company.names if overview.categories[c].key != _SAYS_NOTHING]
    return sorted(telling, key=lambda c: counts[c])[:_RISKS_SHOWN]


class RiskNamer(BaseModel):
    company_id: str
    name: str
    sector: str
    url: str
    quote: str


class RiskNamers(BaseModel):
    collected: int
    companies: list[RiskNamer]


def whole_words(words: Sequence[str]) -> str:
    """One pattern for all of them, for Postgres and Python alike: not inside a longer word, any space between two words."""
    return r"(?<!\w)(?:" + "|".join(r"\s+".join(map(re.escape, word.split())) for word in words) + r")(?!\w)"


def namers(sections: Sequence[ReportSection], companies: Sequence[RiskCompany], words: Sequence[str]) -> RiskNamers:
    pattern = re.compile(whole_words(words), re.IGNORECASE)
    collected = {c.company_id for c in companies}
    found = [RiskNamer(company_id=s.company_id, name=s.name, sector=s.sector, url=s.url, quote=_sentence(s.text, hit))
             for s in sections if s.company_id in collected and (hit := pattern.search(s.text))]
    return RiskNamers(collected=len(collected), companies=found)


def _sentence(text: str, hit: re.Match[str]) -> str:
    """The sentence around the hit; of a very long one the part around it."""
    start = max(text.rfind(end, 0, hit.start()) + len(end) for end in (". ", "\n"))
    stop = min((at for end in (". ", "\n") if (at := text.find(end, hit.end())) >= 0), default=len(text)) + 1
    from_, to = max(start, hit.start() - _LONGEST_QUOTE // 2), min(stop, hit.end() + _LONGEST_QUOTE // 2)
    return f"{'…' if from_ > start else ''}{' '.join(text[from_:to].split())}{'…' if to < stop else ''}"
