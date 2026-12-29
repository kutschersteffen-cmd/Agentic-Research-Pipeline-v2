"""What ARP has published about a company: the revenue by segment and activity of its newest year, and its description."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import select

from arp.core.fiscal_year import fiscal_year_of
from arp.db import models as m
from arp.db.origin_facts import OriginFact, origin_facts, segment_facts
from arp.db.session import transaction
from arp.domains.argus.involvement.items import PublishedRevenue
from arp.domains.argus.involvement.model import RevenueAmount, TextSource
from arp.schemas.company_profile_fields import DESCRIPTION
from arp.schemas.segment_fields import ACT_HIGH, ACT_LOW, EXTERNAL, GROUP, NACE_SHARE, OTHER


@dataclass(frozen=True)
class Segment:
    name: str
    amount: RevenueAmount
    nace: list[str]


@dataclass(frozen=True)
class Published:
    year: int
    group: RevenueAmount | None
    consolidation: RevenueAmount | None
    segments: list[Segment]
    revenue: list[PublishedRevenue]
    profile: str | None
    profile_source: TextSource


@dataclass(frozen=True)
class _Cited:
    doc_id: str
    page: int | None
    quote: str | None


def _amount(fact: OriginFact | None) -> RevenueAmount | None:
    if fact is None or (fact.canonical_value is None and fact.value is None):
        return None
    if fact.canonical_value is None:
        return RevenueAmount(value=float(fact.value), unit=fact.unit)
    return RevenueAmount(value=float(fact.canonical_value), unit=fact.canonical_unit)


def _citations(observation_ids: Iterable[int]) -> dict[int, _Cited]:
    """The first citation of each observation."""
    c = m.ValueCitation
    with transaction() as s:
        rows = s.execute(select(c.observation_id, c.doc_id, c.page, c.quote).where(c.observation_id.in_(observation_ids)).order_by(c.id.desc()))
        return {obs: _Cited(doc_id, page, quote) for obs, doc_id, page, quote in rows}


def _source(cited: _Cited | None, period_end: date | None) -> TextSource:
    return TextSource(doc_id=cited and cited.doc_id, page=cited and cited.page, doc_year=fiscal_year_of(period_end) if period_end else None)


def _segments(facts: list[OriginFact]) -> list[Segment]:
    nace: dict[str, list[str]] = {}
    for f in facts:
        segment, _, code = f.basis.removeprefix("segment:").partition(" nace:")
        if f.origin_id == NACE_SHARE and code and f.canonical_value != 0:
            nace.setdefault(segment, []).append(code)
    names = {f.basis.removeprefix("segment:"): f for f in facts if f.origin_id == EXTERNAL}
    return [Segment(name, _amount(f), nace.get(name, [])) for name, f in names.items()]


def _revenue(facts: list[OriginFact]) -> list[PublishedRevenue]:
    by_activity: dict[str, dict[str, OriginFact]] = {}
    for f in facts:
        if f.origin_id in (ACT_LOW, ACT_HIGH):
            by_activity.setdefault(f.basis.removeprefix("activity:"), {})[f.origin_id] = f
    cited = _citations([f.observation_id for bounds in by_activity.values() for f in bounds.values()])
    out = []
    for activity, bounds in by_activity.items():
        top = bounds.get(ACT_HIGH) or bounds[ACT_LOW]
        found = cited.get(top.observation_id)
        out.append(PublishedRevenue(activity, _amount(bounds.get(ACT_LOW)), _amount(bounds.get(ACT_HIGH)), found and found.quote,
                                    _source(found, top.period_end)))
    return out


def _profile(company_id: UUID) -> tuple[str | None, TextSource]:
    newest = max(origin_facts([DESCRIPTION], [company_id]), key=lambda f: (f.period_end or date.min, f.valid_from), default=None)
    if newest is None or not newest.value:
        return None, TextSource()
    return str(newest.value), _source(_citations([newest.observation_id]).get(newest.observation_id), newest.period_end)


def published(company_id: UUID) -> Published | None:
    """The published facts of the newest year with external segment revenue; None when the company has none."""
    facts = segment_facts([company_id])
    end = max((f.period_end for f in facts if f.origin_id == EXTERNAL and f.period_end), default=None)
    if end is None:
        return None
    facts = [f for f in facts if f.period_end == end]
    totals = {f.origin_id: f for f in facts if f.origin_id in (GROUP, OTHER)}
    text, source = _profile(company_id)
    return Published(year=fiscal_year_of(end), group=_amount(totals.get(GROUP)), consolidation=_amount(totals.get(OTHER)),
                     segments=_segments(facts), revenue=_revenue(facts), profile=text, profile_source=source)
