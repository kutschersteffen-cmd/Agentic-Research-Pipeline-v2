"""The read `query_company_graph`: parents, subsidiaries, directors and officers of a company, and who among them also serves another
company in ARP."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from arp.db import models as m
from arp.db.company_data import company_names, relations_at
from arp.db.company_view import resolve_ref
from arp.db.session import transaction

MAX_COMPANIES = 10
CONFIRMED_WITHIN = timedelta(days=365)  # directors report at least their yearly share grant; who has not for a year has most likely left
CAVEATS = [
    "Directors and officers come from their own SEC filings of the last year. `last_on` is the last day a filing confirms the role: someone "
    "may have left since, and a chief executive who reports only as officer is not marked as director.",
    "Companies from the EEA, the UK, Switzerland, Canada, Chile and Korea often file no such reports: an empty list is not an empty board.",
    "A list of subsidiaries is what the source names; both sources may leave out small ones.",
]


class CompanyGraphRequest(BaseModel):
    company_ids: list[str] = Field(min_length=1, max_length=MAX_COMPANIES, description="Company UUIDs or `SCHEME:value`, such as `CIK:320193`.")
    entity_limit: int = Field(50, ge=0, le=500, description="Subsidiaries listed per company; the counts always cover all.")
    include_former: bool = Field(False, description="Also people who left or have not reported for a year, and earlier titles.")


class LinkedCompany(BaseModel):
    company_id: UUID
    name: str
    source: str


class GroupEntityOut(BaseModel):
    name: str
    country: str
    lei: str | None
    source: Literal["gleif", "sec_filing"]
    source_doc: str
    last_on: date


class RoleOut(BaseModel):
    company_id: UUID
    company: str
    role: Literal["director", "officer"]
    title: str
    first_on: date = Field(description="Day of the first filing loaded, not the day the role began.")
    last_on: date
    left_on: date | None
    source_doc: str


class PersonOut(BaseModel):
    sec_number: str
    name: str
    roles: list[RoleOut]
    elsewhere: list[RoleOut] = Field(description="Roles at other companies in ARP.")


class CompanyGraph(BaseModel):
    company_id: UUID
    name: str
    parents: list[LinkedCompany]
    subsidiary_count: int
    subsidiaries_by_country: dict[str, int]
    subsidiaries: list[GroupEntityOut]
    people: list[PersonOut]


class CompanyGraphResponse(BaseModel):
    companies: list[CompanyGraph]
    unknown: list[str]
    caveats: list[str]


class PostgresCompanyGraphSource:
    def query_company_graph(self, req: CompanyGraphRequest) -> CompanyGraphResponse:
        with transaction() as session:
            ids = {ref: resolve_ref(session, ref) for ref in req.company_ids}
            return CompanyGraphResponse(
                companies=[_graph(session, company_id, req) for company_id in dict.fromkeys(i for i in ids.values() if i)],
                unknown=[ref for ref, company_id in ids.items() if company_id is None],
                caveats=CAVEATS)


def _graph(session: Session, company_id: UUID, req: CompanyGraphRequest) -> CompanyGraph:
    entities = _entities(session, company_id)
    return CompanyGraph(
        company_id=company_id, name=company_names(session, {company_id})[company_id], parents=_parents(session, company_id),
        subsidiary_count=len(entities), subsidiaries_by_country=dict(Counter(e.country for e in entities).most_common()),
        subsidiaries=[GroupEntityOut.model_validate(e, from_attributes=True) for e in entities[:req.entity_limit]],
        people=_people(session, company_id, req.include_former))


def _parents(session: Session, company_id: UUID) -> list[LinkedCompany]:
    today = datetime.now(UTC).date()
    found = [r for r in relations_at(session, today, kind="parent_of", company_id=company_id) if r.object_id == company_id]
    names = company_names(session, {r.subject_id for r in found})
    return [LinkedCompany(company_id=r.subject_id, name=names[r.subject_id], source=r.source) for r in found]


def _entities(session: Session, company_id: UUID) -> list[m.GroupEntity]:
    """The newest list of each source, by name; an entity both sources name comes once, from the filing."""
    rows = session.scalars(select(m.GroupEntity).where(m.GroupEntity.company_id == company_id)).all()
    newest = {source: max(r.last_on for r in rows if r.source == source) for source in {r.source for r in rows}}
    current = sorted((r for r in rows if r.last_on == newest[r.source]), key=lambda r: r.source == "gleif")
    once: dict[str, m.GroupEntity] = {}
    named_by_filing = {_key(r.name) for r in current if r.source == "sec_filing"}
    for r in current:
        if r.source == "sec_filing" or _key(r.name) not in named_by_filing:
            once[f"{r.source}|{r.id}"] = r
    return sorted(once.values(), key=lambda r: r.name.casefold())


def _key(name: str) -> str:
    return "".join(c for c in name.casefold() if c.isalnum())


def _people(session: Session, company_id: UUID, include_former: bool) -> list[PersonOut]:
    here = select(m.PersonRole.sec_number).where(m.PersonRole.company_id == company_id)
    rows = session.execute(
        select(m.Person.name, m.PersonRole, m.Company.name)
        .join(m.PersonRole, m.PersonRole.sec_number == m.Person.sec_number).join(m.Company, m.Company.id == m.PersonRole.company_id)
        .where(m.Person.sec_number.in_(here)).order_by(m.PersonRole.last_on.desc(), m.PersonRole.role, m.PersonRole.title)).all()
    newest: dict[tuple[str, UUID], date] = {}
    for _, role, _ in rows:
        newest.setdefault((role.sec_number, role.company_id), role.last_on)  # newest first
    loaded_to = session.scalar(select(func.max(m.PersonRole.last_on)))
    people: dict[str, PersonOut] = {}
    for name, role, company in rows:
        is_current = (role.left_on is None and role.last_on == newest[(role.sec_number, role.company_id)]
                      and role.last_on >= loaded_to - CONFIRMED_WITHIN)
        if not (is_current or include_former):
            continue
        person = people.setdefault(role.sec_number, PersonOut(sec_number=role.sec_number, name=name, roles=[], elsewhere=[]))
        out = RoleOut(company_id=role.company_id, company=company, role=role.role, title=role.title, first_on=role.first_on,
                      last_on=role.last_on, left_on=role.left_on, source_doc=role.source_doc)
        (person.roles if role.company_id == company_id else person.elsewhere).append(out)
    return sorted((p for p in people.values() if p.roles), key=lambda p: (p.name.casefold(), p.sec_number))
