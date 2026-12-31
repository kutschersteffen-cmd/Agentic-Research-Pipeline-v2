"""The hits of the ways that need no report (spec theme-lab-wide-search): the industry code, the names of reported segments and the supply chain;
and what ARP already stores that names an activity (spec theme-lab-known-data): reported segments, texts of the Company Page, earlier results.

Worked out when the list is built, for the whole index in a fixed number of queries, whatever its size."""

from __future__ import annotations

import re
from collections.abc import Collection
from datetime import date
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from arp.db.company_data import relations_at
from arp.db.company_ledger import SEGMENT_AXES
from arp.db.company_list import Point, revenue_parts, strata_points
from arp.db.models import CompanyFact, FactStatus
from arp.db.origin_facts import segment_facts
from arp.db.session import transaction
from arp.db.theme_exposure_read import included_box_names
from arp.domains.rd_lab.theme_builder.ratings import CompanyRating
from arp.research.search_words import names_hold_word, prepared
from arp.research.wide_search import Hits, StoredHit
from arp.schemas.common import CompanyRef
from arp.schemas.segment_fields import EXTERNAL

SUPPLY_KINDS = ("supplier_of", "ppa_supplier_of")
IN_THEME = ("High", "Medium", "Low")  # the levels of a rating that put a company in the theme
SHOWN_LENGTH = 300  # a stored text longer than this is cut around its hit
_COUNTED = (FactStatus.AUTO_ACCEPTED, FactStatus.APPROVED, FactStatus.EDITED)
_OWN_FIELDS = ("theme:", "vote:", "vote_decision:")  # facts of other workspaces, not what the company says about itself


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
    for company, points in strata_points(session, list(ids), ("revenue",)).items():
        parts: list[Point] = revenue_parts(points)
        newest = max((p.period_end for p in parts), default=None)
        for p in parts:
            axis, _, name = p.basis.partition(":")
            if p.period_end == newest and axis != "geography" and not (company in names and axis in SEGMENT_AXES):
                names.setdefault(company, []).append(name)
    return names


def _page_texts(session: Session, ids: Collection[UUID]) -> dict[UUID, list[str]]:
    """The texts of the Company Page of each company, in the order a hit is looked for: by field, the newest period first, then the basis and the place in a list."""
    rows = session.execute(
        select(CompanyFact.company_id, CompanyFact.value).where(
            CompanyFact.company_id.in_(set(ids)), CompanyFact.valid_to.is_(None), CompanyFact.status.in_(_COUNTED),
            func.jsonb_typeof(CompanyFact.value).in_(("string", "array")),
            *(~CompanyFact.field_id.startswith(prefix, autoescape=True) for prefix in _OWN_FIELDS))
        .order_by(CompanyFact.company_id, CompanyFact.field_id, CompanyFact.period_end.desc().nulls_last(), CompanyFact.basis, CompanyFact.id))
    texts: dict[UUID, list[str]] = {}
    for company, value in rows:
        texts.setdefault(company, []).extend(t for t in (value if isinstance(value, list) else [value]) if isinstance(t, str) and t.strip())
    return texts


def _shown(text: str, words: list[str], near: bool = False) -> str:
    """The text, or if it is long, its first 300 characters, or the 300 that start at the hit with "…" before and after."""
    if len(text) <= SHOWN_LENGTH:
        return text
    whole = text[:SHOWN_LENGTH] if text[SHOWN_LENGTH].isspace() else text[:SHOWN_LENGTH].rpartition(" ")[0]  # a word cut at the 300th character is no hit
    if names_hold_word(prepared([whole]), words, near):
        return text[:SHOWN_LENGTH] + "…"
    start = _hit_start(text, words, near)
    end = start + SHOWN_LENGTH
    return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")


def _hit_start(text: str, words: list[str], near: bool) -> int:
    """Where the first hit starts in the text as it was written: the last place from which a few words on still hold it, by the rule that found it."""
    tokens = [m.span() for m in re.finditer(r"\S+", text)]
    width = max(len(w.split()) + (3 if near else 0) for w in words)  # one more than the words: a word may be hyphenated over a line break

    def holds(i: int) -> bool:
        return i < len(tokens) and names_hold_word(prepared([text[tokens[i][0]:tokens[min(i + width, len(tokens) - 1)][1]]]), words, near)

    first = next((i for i in range(len(tokens)) if holds(i)), 0)
    while holds(first + 1):
        first += 1
    return tokens[first][0]


def _stored_hits(wanted: dict[str, list[str]], texts: list[str], near: bool) -> list[StoredHit]:
    """One entry per activity whose search words a text holds: the first text that does, cut for showing. `wanted` are the words as `prepared` gives them."""
    together = prepared([" ".join(texts)])  # one look at all texts; most companies hold no word at all
    named = {activity: words for activity, words in wanted.items() if names_hold_word(together, words, near)}
    normal = [(text, prepared([text])) for text in texts] if named else []
    found = []
    for activity, words in named.items():
        for text, name in normal:
            if matching := [w for w in words if names_hold_word(name, [w], near)]:
                found.append(StoredHit(activity_id=activity, text=_shown(text, matching, near)))
                break
    return found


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
    industry_codes: list[str], words: dict[str, list[str]], *, near_words: bool = False, taxonomy_id: str | None = None,
) -> dict[str, Hits]:
    """The real hits of each company of the index, by its company id. `words` are the search words of each activity; `ratings` are the ones
    before the applied filter, so applying the same settings again changes nothing. `taxonomy_id`: the earlier results of this theme itself are no hit."""
    ids = {registry[c.company_id] for c in refs if c.company_id in registry}
    rated = {registry[r.company_id] for r in ratings if r.rating in IN_THEME and r.company_id in registry}
    with transaction() as session:
        names, linked = segment_names(session, ids), _in_theme_chain(session, rated)
        pages, earlier = _page_texts(session, ids), included_box_names(session, ids, without_taxonomy=taxonomy_id)  # one query each, whatever the index
    wanted = {activity: prepared(activity_words) for activity, activity_words in words.items()}
    hits = {}
    for ref in refs:
        uuid = registry.get(ref.company_id)
        named = prepared(names.get(uuid, []))
        hits[ref.company_id] = Hits(
            code=bool(set(industry_codes) & divisions.get(ref.company_id, set())), chain=uuid in linked,
            segments=[activity for activity, activity_words in wanted.items() if names_hold_word(named, activity_words, near_words)],
            segment_names=_stored_hits(wanted, sorted(names.get(uuid, []), key=str.casefold), near_words),
            pages=_stored_hits(wanted, pages.get(uuid, []), near_words), earlier=_stored_hits(wanted, earlier.get(uuid, []), near_words))
    return hits
