"""Published facts looked up by the id a field had in the schema first copied (spec sector-schemas, slice 1).

A project copy renames every field and its facts are published under the new id; `FieldDefinition.source_field_id` keeps the
old one. A fact matches an id when its field id is that id or its field's `source_field_id` is."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from arp.db import models as m
from arp.db.session import transaction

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


def _origins(s: Session, field_ids: set[str]) -> dict[str, str]:
    """Published-under id -> looked-up id, for the fields that are copies of one of `field_ids`."""
    source = m.FieldDefinition.definition["source_field_id"].astext
    rows = s.execute(select(m.FieldDefinition.field_id, source).where(source.in_(field_ids)).distinct())
    return {field_id: origin for field_id, origin in rows}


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
