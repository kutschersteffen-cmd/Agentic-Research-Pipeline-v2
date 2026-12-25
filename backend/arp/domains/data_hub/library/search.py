"""Documents, values and passages of the Data Library: every word of the search must be found, newest first."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime
from pathlib import PurePath
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import Text, and_, cast, extract, func, literal, or_, select
from sqlalchemy.orm import Session

from arp.db import models as m
from arp.db.companies import normalise_identifier
from arp.db.company_view import _primary_citations
from arp.db.postgres_models import ThemeGraphNodeModel
from arp.domains.data_hub.library.hidden import hidden_ids

HIDDEN = "Hidden"

ValueStatus = Literal["Checked by a person", "Taken over by ARP", "To review"]
STATUS_OF: dict[m.FactStatus, ValueStatus] = {
    m.FactStatus.APPROVED: "Checked by a person", m.FactStatus.EDITED: "Checked by a person",
    m.FactStatus.AUTO_ACCEPTED: "Taken over by ARP",
    m.FactStatus.PENDING_REVIEW: "To review", m.FactStatus.HELD: "To review",
}


class LibraryDocument(BaseModel):
    doc_id: str
    title: str
    company_id: UUID
    company: str
    kind: str  # a DocType value
    format: str  # "PDF", "XLSX", ... or "" when the file's type is not known
    published_at: date | None
    added_at: datetime
    values: int  # current values that quote it


class LibraryValue(BaseModel):
    fact_id: int
    field_id: str
    field: str
    company_id: UUID
    company: str
    value: Any
    unit: str | None
    year: int | None
    page: int | None
    basis: str = ""  # what the value is about within its field, e.g. a pay element or a segment
    status: ValueStatus
    doc_id: str | None
    document: str | None


class LibraryDocuments(BaseModel):
    total: int
    rows: list[LibraryDocument]


class LibraryValues(BaseModel):
    total: int
    rows: list[LibraryValue]
    by_status: dict[ValueStatus, int]


def like(word: str) -> str:
    """An ILIKE pattern that finds `word` anywhere, its own wildcards taken literally."""
    return "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _companies_named(word: str):
    """Ids of the companies whose name or active identifier holds the word."""
    ci = m.CompanyIdentifier
    return select(m.Company.id).where(m.Company.name.ilike(like(word))).union(
        select(ci.company_id).where(ci.valid_to.is_(None), ci.value.ilike(like(normalise_identifier("", word)))))


def names_of(session: Session, ids: Iterable[UUID]) -> dict[UUID, str]:
    return dict(session.execute(select(m.Company.id, m.Company.name).where(m.Company.id.in_(set(ids)))).all())


# --- documents ---------------------------------------------------------------------------------------------------


def _format(d: m.Document) -> str:
    kind = PurePath((d.local_path or d.source_url or "").split("?")[0]).suffix.lstrip(".").upper()[:5]
    return "HTML" if kind == "HTM" else kind


def document_rows(session: Session, docs: list[m.Document]) -> list[LibraryDocument]:
    names, f, c = names_of(session, (d.company_id for d in docs)), m.CompanyFact, m.ValueCitation
    values = dict(session.execute(
        select(c.doc_id, func.count(f.id.distinct())).join(f, f.observation_id == c.observation_id)
        .where(c.doc_id.in_([d.doc_id for d in docs]), f.valid_to.is_(None)).group_by(c.doc_id)).all())
    return [LibraryDocument(doc_id=d.doc_id, title=d.title, company_id=d.company_id, company=names[d.company_id], kind=d.doc_type,
                            format=_format(d), published_at=d.published_at, added_at=d.first_seen_at, values=values.get(d.doc_id, 0))
            for d in docs]


def documents(session: Session, words: list[str], *, company: UUID | None, hidden: bool, offset: int, limit: int,
              run: str | None = None) -> LibraryDocuments:
    """With `run`: the documents that at least one value of that run cites."""
    d, c, o = m.Document, m.ValueCitation, m.FieldObservation
    where = [d.doc_id.in_(hidden_ids()) if hidden else d.doc_id.not_in(hidden_ids())]
    if company is not None:
        where.append(d.company_id == company)
    if run is not None:
        where.append(d.doc_id.in_(select(c.doc_id).join(o, o.id == c.observation_id).where(o.run_id == run)))
    where += [or_(d.title.ilike(like(w)), func.replace(d.doc_type, "_", " ").ilike(like(w)), d.company_id.in_(_companies_named(w)))
              for w in words]
    total = session.scalar(select(func.count()).select_from(d).where(*where)) or 0
    page = session.scalars(select(d).where(*where).order_by(d.first_seen_at.desc(), d.doc_id).offset(offset).limit(limit)).all() if limit else []
    return LibraryDocuments(total=total, rows=document_rows(session, list(page)))


# --- values ------------------------------------------------------------------------------------------------------


THEME_FIELD = literal("theme:") + ThemeGraphNodeModel.activity_id  # a theme verdict's field; its definition only repeats this id


def field_names(session: Session, field_ids: Iterable[str]) -> dict[str, str]:
    """The name of each field, for a theme verdict the name of the activity it is about."""
    ids, d, node = set(field_ids), m.FieldDefinition, ThemeGraphNodeModel
    names = dict(session.execute(select(d.field_id, d.name).where(d.field_id.in_(ids)).order_by(d.version)).all())  # the newest wins
    if not (themes := [i for i in ids if i.startswith("theme:")]):
        return names
    activities = session.execute(select(THEME_FIELD, node.name).where(THEME_FIELD.in_(themes)).order_by(node.taxonomy_version)).all()
    return names | {field_id: name[:1].upper() + name[1:] for field_id, name in activities}


def value_rows(session: Session, facts: list[tuple[m.CompanyFact, m.FieldObservation]]) -> list[LibraryValue]:
    names = names_of(session, (f.company_id for f, _ in facts))
    fields = field_names(session, (f.field_id for f, _ in facts))
    cites = _primary_citations(session, [o.id for _, o in facts])
    out = []
    for f, o in facts:
        cite, title = cites.get(o.id, (None, None))
        out.append(LibraryValue(
            fact_id=f.id, field_id=f.field_id, field=fields.get(f.field_id, f.field_id), company_id=f.company_id,
            company=names[f.company_id], value=f.value, unit=o.unit or f.canonical_unit, year=f.period_end.year if f.period_end else None,
            page=cite.page if cite else None, basis=o.basis or "", status=STATUS_OF[f.status], doc_id=cite.doc_id if cite else None, document=title))
    return out


def _value_matches(word: str):
    f, d = m.CompanyFact, m.FieldDefinition
    tests = [f.field_id.in_(select(d.field_id).where(d.name.ilike(like(word)))), f.field_id.ilike(like(word)),
             f.field_id.in_(select(THEME_FIELD).where(ThemeGraphNodeModel.name.ilike(like(word)))),
             f.company_id.in_(_companies_named(word)), cast(f.value, Text).ilike(like(word))]
    if word.isdigit() and len(word) == 4:
        tests.append(extract("year", f.period_end) == int(word))
    return or_(*tests)


def values(session: Session, words: list[str], *, company: UUID | None, status: str | None, offset: int, limit: int,
           run: str | None = None) -> LibraryValues:
    """With `run`: the values whose observation belongs to that run."""
    f, o = m.CompanyFact, m.FieldObservation
    where = [f.valid_to.is_(None), *(_value_matches(w) for w in words)]
    if company is not None:
        where.append(f.company_id == company)
    if run is not None:
        where.append(f.observation_id.in_(select(o.id).where(o.run_id == run)))
    by_status: dict[ValueStatus, int] = dict.fromkeys(STATUS_OF.values(), 0)
    for fact_status, n in session.execute(select(f.status, func.count()).where(and_(*where)).group_by(f.status)):
        by_status[STATUS_OF[fact_status]] += n
    if status is not None:
        where.append(f.status.in_([k for k, label in STATUS_OF.items() if label == status]))
    rows = session.execute(select(f, o).join(o, o.id == f.observation_id).where(*where)
                           .order_by(f.valid_from.desc(), f.id.desc()).offset(offset).limit(limit)).all() if limit else []
    return LibraryValues(total=sum(by_status.values()) if status is None else by_status.get(status, 0),
                         rows=value_rows(session, [(fact, obs) for fact, obs in rows]), by_status=by_status)
