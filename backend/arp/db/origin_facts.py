"""Published facts looked up by the id a field had in the schema first copied (spec sector-schemas, slices 1 and 3).

A project copy renames every field and its facts are published under the new id; `FieldDefinition.source_field_id` keeps the
old one. A fact matches an id when its field id is that id or its field's `source_field_id` is."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from arp.core.nace import nace2_to_isic4
from arp.db import models as m
from arp.db.session import transaction
from arp.schemas.segment_fields import EXTERNAL, GROUP, NACE_SHARE, SEGMENT_FIELDS

PUBLISHED = (m.FactStatus.AUTO_ACCEPTED, m.FactStatus.APPROVED, m.FactStatus.EDITED)


@dataclass(frozen=True)
class OriginFact:
    company_id: UUID
    origin_id: str  # the id that was looked up
    field_id: str  # the id the fact was published under
    period_end: date | None
    basis: str
    value: object
    canonical_value: Decimal | None
    canonical_unit: str | None
    status: m.FactStatus
    valid_from: datetime
    observation_id: int
    unit: str | None = None  # the unit as printed, where the observation is read (`segment_facts`)


def _origins(s: Session, field_ids: set[str]) -> dict[str, str]:
    """Published-under id -> looked-up id, for the fields that are copies of one of `field_ids`."""
    source = m.FieldDefinition.definition["source_field_id"].astext
    rows = s.execute(select(m.FieldDefinition.field_id, source).where(source.in_(field_ids)).distinct())
    return {field_id: origin for field_id, origin in rows}


def copies_of(field_ids: Sequence[str]) -> dict[str, str]:
    """Copy id -> the id it copies, for the fields that are copies (a project's schema copy) of one of `field_ids`."""
    if not field_ids:
        return {}
    with transaction() as s:
        return _origins(s, set(field_ids))


def _read(s: Session, field_ids: set[str], company_ids: Sequence[UUID]) -> list[OriginFact]:
    copies = _origins(s, field_ids)
    facts = s.scalars(select(m.CompanyFact).where(
        m.CompanyFact.valid_to.is_(None), m.CompanyFact.company_id.in_(company_ids),
        m.CompanyFact.status.in_(PUBLISHED), m.CompanyFact.field_id.in_(field_ids | copies.keys())))
    newest: dict[tuple, OriginFact] = {}
    for f in facts:
        origin = f.field_id if f.field_id in field_ids else copies[f.field_id]
        key = (f.company_id, origin, f.period_end, f.basis)
        if key not in newest or f.valid_from > newest[key].valid_from:
            newest[key] = OriginFact(
                f.company_id, origin, f.field_id, f.period_end, f.basis, f.value, f.canonical_value, f.canonical_unit,
                f.status, f.valid_from, f.observation_id)
    return sorted(newest.values(), key=lambda x: (str(x.company_id), x.origin_id, x.period_end or date.min, x.basis))


def origin_facts(field_ids: Sequence[str], company_ids: Sequence[UUID], *, session: Session | None = None) -> list[OriginFact]:
    """The current published facts (`auto_accepted`, `approved` or `edited`) of the companies for the fields and for every copy
    of them. Of several for one company, period and basis (an original and a copy) the newest `valid_from` counts."""
    if not field_ids or not company_ids:
        return []
    ids = set(field_ids)
    if session is not None:
        return _read(session, ids, company_ids)
    with transaction() as s:
        return _read(s, ids, company_ids)


def _hashable(value: object) -> object:
    return value if isinstance(value, str | int | float | bool | type(None)) else repr(value)


def _segment_facts(s: Session, company_ids: Sequence[UUID]) -> list[OriginFact]:
    ids = set(SEGMENT_FIELDS)
    facts = _read(s, ids, company_ids)
    seen_in = list(s.execute(select(m.FieldObservation.id, m.FieldObservation.run_id, m.FieldObservation.unit).where(
        m.FieldObservation.id.in_({f.observation_id for f in facts}))))
    runs, units = {oid: run for oid, run, _ in seen_in}, {oid: unit for oid, _, unit in seen_in}
    newest: dict[tuple, OriginFact] = {}  # (company, period) -> its newest published external revenue
    for f in facts:
        key = (f.company_id, f.period_end)
        if f.origin_id == EXTERNAL and (key not in newest or f.valid_from > newest[key].valid_from):
            newest[key] = f
    # A value a later run read again stores no new fact, so the run's own result says which items it saw.
    copies, seen, items = _origins(s, ids), {}, {}
    results: dict[tuple, list[dict]] = {}  # (run, company) -> its results, in one query
    for run, company, result in s.execute(select(m.RunResult.run_id, m.RunResult.company_id, m.RunResult.result).where(
            tuple_(m.RunResult.run_id, m.RunResult.company_id).in_({(runs[f.observation_id], f.company_id) for f in newest.values() if runs.get(f.observation_id)}))):
        results.setdefault((run, company), []).append(result)
    for key, f in newest.items():
        for result in results.get((runs.get(f.observation_id), f.company_id), ()):
            seen.setdefault(key, set()).update(
                (copies.get(r["field_id"], r["field_id"]), r.get("period_end"), r.get("basis") or "", _hashable(r.get("value")))
                for r in result.get("fields", []))
            items.setdefault(key, set()).update(
                (copies.get(r["field_id"], r["field_id"]), r.get("period_end"), r.get("basis") or "") for r in result.get("fields", []))
    out = []
    for f in facts:
        key = (f.company_id, f.period_end)
        # A fact of an older run stays only where the newest run read the same value again (it stored nothing then); a person's
        # edit stays where it read the item at all.
        item = (f.origin_id, f.period_end.isoformat() if f.period_end else None, f.basis)
        again = (*item, _hashable(f.value)) in seen.get(key, ()) or (f.status == m.FactStatus.EDITED and item in items.get(key, ()))
        if key in newest and (runs.get(f.observation_id) == runs.get(newest[key].observation_id) or again):
            out.append(replace(f, unit=units.get(f.observation_id)))
    return out


def segment_facts(company_ids: Sequence[UUID], *, session: Session | None = None) -> list[OriginFact]:
    """The current published facts of `sch_segment_revenue` (and its copies). All facts of one company and period come from one run,
    that of the newest published `seg_revenue_external`; facts of other runs are ignored, so a segment that was renamed is not
    counted twice."""
    if not company_ids:
        return []
    if session is not None:
        return _segment_facts(session, company_ids)
    with transaction() as s:
        return _segment_facts(s, company_ids)


def _codes(facts: list[OriginFact], min_pct: float) -> list[str]:
    """ISIC codes of the NACE classes with at least `min_pct` of the group revenue of the latest year in `facts` (one company)."""
    external = [f for f in facts if f.origin_id == EXTERNAL and f.canonical_value is not None]
    if not external:
        return []
    end = max((f.period_end for f in external if f.period_end), default=None)
    if end is None:
        return []
    amount = {f.basis.removeprefix("segment:"): float(f.canonical_value) for f in external if f.period_end == end}
    group = next((float(f.canonical_value) for f in facts if f.origin_id == GROUP and f.period_end == end and f.canonical_value is not None), None)
    if not group:
        return []  # no published group revenue to measure the classes against
    revenue: dict[str, float] = {}
    for f in facts:
        segment, nace = f.basis.removeprefix("segment:").partition(" nace:")[::2]
        if f.origin_id == NACE_SHARE and f.period_end == end and nace and segment in amount and f.canonical_value is not None:
            revenue[nace] = revenue.get(nace, 0.0) + amount[segment] * float(f.canonical_value) / 100
    return sorted({isic for nace, v in revenue.items() if group > 0 and v / group * 100 >= min_pct for isic in nace2_to_isic4(nace)})


def activity_codes(company_ids: Sequence[UUID], *, min_pct: float = 10.0, session: Session | None = None) -> dict[UUID, list[str]]:
    """ISIC Rev. 4 codes of each company's activities: the NACE classes whose revenue (external revenue of a segment times
    the class's share of it) is at least `min_pct` percent of the published group revenue of the latest financial year, from published
    facts only. Companies without any are left out."""
    facts = segment_facts(company_ids, session=session)
    by_company: dict[UUID, list[OriginFact]] = {}
    for f in facts:
        by_company.setdefault(f.company_id, []).append(f)
    return {c: codes for c, fs in by_company.items() if (codes := _codes(fs, min_pct))}
