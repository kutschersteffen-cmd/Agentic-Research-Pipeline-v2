"""The hits of the ways that need no report (spec theme-lab-wide-search): the industry code, the names of reported segments and the supply chain.

Worked out when the list is built, for the whole index in a fixed number of queries, whatever its size."""

from __future__ import annotations

from collections.abc import Collection
from datetime import date
from uuid import UUID

from sqlalchemy.orm import Session

from arp.db.company_data import relations_at
from arp.db.company_ledger import SEGMENT_AXES
from arp.db.company_list import Point, revenue_parts, strata_points
from arp.db.origin_facts import segment_facts
from arp.db.session import transaction
from arp.domains.rd_lab.theme_builder.ratings import CompanyRating
from arp.research.search_words import names_hold_word, prepared
from arp.research.wide_search import Hits
from arp.schemas.common import CompanyRef
from arp.schemas.segment_fields import EXTERNAL

SUPPLY_KINDS = ("supplier_of", "ppa_supplier_of")
IN_THEME = ("High", "Medium", "Low")  # the levels of a rating that put a company in the theme


def _own_segments(session: Session, ids: Collection[UUID]) -> dict[UUID, list[str]]:
    """The names of the segments of the company's own newest published report."""
    facts = [f for f in segment_facts(list(ids), session=session) if f.origin_id == EXTERNAL and f.period_end]
    newest: dict[UUID, date] = {}
    for f in facts:
        newest[f.company_id] = max(newest.get(f.company_id, f.period_end), f.period_end)
    names: dict[UUID, list[str]] = {}
    for f in facts:
        if f.period_end == newest[f.company_id]:
            names.setdefault(f.company_id, []).append(f.basis.removeprefix("segment:"))
    return names


def segment_names(session: Session, ids: Collection[UUID]) -> dict[UUID, list[str]]:
    """Per registry company the names of its reported segments and product lines, as the ledger's `segment_axes` shows them
    without the axis `geography`: its own segments stand in for the provider's segments, the provider's other axes stay."""
    names = _own_segments(session, ids)
    for company, points in strata_points(session, list(ids)).items():
        parts: list[Point] = revenue_parts(points)
        newest = max((p.period_end for p in parts), default=None)
        for p in parts:
            axis, _, name = p.basis.partition(":")
            if p.period_end == newest and axis != "geography" and not (company in names and axis in SEGMENT_AXES):
                names.setdefault(company, []).append(name)
    return names


def _in_theme_chain(session: Session, rated: set[UUID]) -> set[UUID]:
    """The companies that are rated, or are a supplier or customer of one that is."""
    linked = set(rated)
    for kind in SUPPLY_KINDS:
        for relation in relations_at(session, date.today(), kind=kind):
            if relation.subject_id in rated:
                linked.add(relation.object_id)
            if relation.object_id in rated:
                linked.add(relation.subject_id)
    return linked


def index_hits(
    refs: list[CompanyRef], registry: dict[str, UUID], divisions: dict[str, set[str]], ratings: list[CompanyRating],
    industry_codes: list[str], words: dict[str, list[str]],
) -> dict[str, Hits]:
    """The real hits of each company of the index, by its company id. `words` are the search words of each activity; `ratings` are the ones
    before the applied filter, so applying the same settings again changes nothing."""
    ids = {registry[c.company_id] for c in refs if c.company_id in registry}
    rated = {registry[r.company_id] for r in ratings if r.rating in IN_THEME and r.company_id in registry}
    with transaction() as session:
        names, linked = segment_names(session, ids), _in_theme_chain(session, rated)
    wanted = {activity: prepared(activity_words) for activity, activity_words in words.items()}
    hits = {}
    for ref in refs:
        uuid = registry.get(ref.company_id)
        named = prepared(names.get(uuid, []))
        hits[ref.company_id] = Hits(
            code=bool(set(industry_codes) & divisions.get(ref.company_id, set())), chain=uuid in linked,
            segments=[activity for activity, activity_words in wanted.items() if names_hold_word(named, activity_words)])
    return hits
