"""Writes the company graph. Each function takes the session; the caller owns the transaction. Loading the same source twice, or
older files after newer ones, gives the same rows."""

from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import case, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from arp.db import models as m
from arp.db.company_merge import not_merged_away
from arp.domains.data_hub.company_graph.insider_filings import Filing
from arp.domains.data_hub.company_graph.subsidiaries import SubsidiaryList

_BATCH = 2000


def companies_with(session: Session, scheme: m.IdScheme, only: Iterable[UUID] = ()) -> list[tuple[UUID, str, str]]:
    """(id, name, identifier) of the companies with an active identifier of this scheme, by name; all, or `only` these."""
    query = (select(m.Company.id, m.Company.name, func.max(m.CompanyIdentifier.value))
             .join(m.CompanyIdentifier, m.CompanyIdentifier.company_id == m.Company.id)
             .where(m.CompanyIdentifier.scheme == scheme, m.CompanyIdentifier.valid_to.is_(None), not_merged_away())
             .group_by(m.Company.id, m.Company.name).order_by(m.Company.name))
    if only := list(only):
        query = query.where(m.Company.id.in_(only))
    return [tuple(row) for row in session.execute(query)]


def issuers_by_cik(session: Session) -> dict[str, UUID]:
    return {cik.zfill(10): company_id for company_id, _, cik in companies_with(session, m.IdScheme.CIK)}


def _name_key(name: str) -> str:
    return "".join(c for c in name.casefold() if c.isalnum())


def store_entities(session: Session, company_id: UUID, found: SubsidiaryList) -> int:
    """Stores the list and returns how many entities it names. An entity an older list named keeps its row with its last date."""
    own = _name_key(session.get_one(m.Company, company_id).name)
    rows = {(e.name, e.country): {
        "company_id": company_id, "name": e.name, "country": e.country, "lei": e.lei, "source": found.source, "source_doc": found.source_doc,
        "first_on": found.on, "last_on": found.on} for e in found.entities if _name_key(e.name) != own}
    if not rows:
        return 0
    new = insert(m.GroupEntity).values(list(rows.values()))
    t, x = m.GroupEntity, new.excluded
    newer = x.last_on >= t.last_on
    session.execute(new.on_conflict_do_update(constraint="uq_group_entities_entity", set_={
        "first_on": func.least(t.first_on, x.first_on), "last_on": func.greatest(t.last_on, x.last_on),
        "lei": func.coalesce(x.lei, t.lei), "source_doc": case((newer, x.source_doc), else_=t.source_doc)}))
    return len(rows)


def blocked_numbers(session: Session) -> set[str]:
    return set(session.scalars(select(m.BlockedPerson.sec_number)))


def store_roles(session: Session, filings: Iterable[Filing], issuers: dict[str, UUID]) -> tuple[int, int]:
    """Stores the people and their roles and returns how many of each the filings name. Blocked people are left out."""
    blocked = blocked_numbers(session)
    people: dict[str, str] = {}
    roles: dict[tuple, dict] = {}
    newest: dict[tuple[str, UUID], Filing] = {}
    for f in sorted(filings, key=lambda f: (f.on, f.url)):
        if f.sec_number in blocked:
            continue
        company_id = issuers[f.issuer_cik]
        people[f.sec_number] = f.name
        newest[(f.sec_number, company_id)] = f
        for role, title in f.roles:
            row = roles.setdefault((f.sec_number, company_id, role, title), {
                "sec_number": f.sec_number, "company_id": company_id, "role": role, "title": title, "first_on": f.on})
            row |= {"last_on": f.on, "source_doc": f.url}
    _upsert_people(session, people)
    _upsert_roles(session, list(roles.values()))
    _mark_left(session, newest)
    return len(people), len(roles)


def _upsert_people(session: Session, people: dict[str, str]) -> None:
    rows = [{"sec_number": n, "name": name} for n, name in people.items()]
    for i in range(0, len(rows), _BATCH):
        new = insert(m.Person).values(rows[i:i + _BATCH])
        session.execute(new.on_conflict_do_update(index_elements=["sec_number"], set_={"name": new.excluded.name}))


def _upsert_roles(session: Session, rows: list[dict]) -> None:
    for i in range(0, len(rows), _BATCH):
        new = insert(m.PersonRole).values(rows[i:i + _BATCH])
        t, x = m.PersonRole, new.excluded
        session.execute(new.on_conflict_do_update(constraint="uq_person_roles_role", set_={
            "first_on": func.least(t.first_on, x.first_on), "last_on": func.greatest(t.last_on, x.last_on),
            "source_doc": case((x.last_on >= t.last_on, x.source_doc), else_=t.source_doc)}))


def _mark_left(session: Session, newest: dict[tuple[str, UUID], Filing]) -> None:
    """The newest filing of a person for a company decides whether the person has left it."""
    r = m.PersonRole
    pairs = {(row.sec_number, row.company_id): row for row in session.execute(
        select(r.sec_number, r.company_id, func.max(r.last_on).label("last_on"), func.max(r.left_on).label("left_on"))
        .where(r.sec_number.in_({n for n, _ in newest})).group_by(r.sec_number, r.company_id))}
    for (sec_number, company_id), f in newest.items():
        stored = pairs[(sec_number, company_id)]
        left_on = f.on if f.left else None
        if f.on >= stored.last_on and left_on != stored.left_on:
            session.execute(update(r).where(r.sec_number == sec_number, r.company_id == company_id).values(left_on=left_on))


def forget_person(session: Session, sec_number: str) -> str | None:
    """Deletes a person with every role and blocks the SEC number for later loads. Returns the name that was stored."""
    sec_number = sec_number.zfill(10)
    session.execute(insert(m.BlockedPerson).values(sec_number=sec_number).on_conflict_do_nothing())
    # A merge of two companies keeps the old rows for its undo; those name the person's SEC number too.
    session.execute(delete(m.ChangeJournalRow).where(
        m.ChangeJournalRow.table_name.in_(("people", "person_roles")),
        func.coalesce(m.ChangeJournalRow.old_row, m.ChangeJournalRow.new_row)["sec_number"].astext == sec_number))
    return session.scalar(delete(m.Person).where(m.Person.sec_number == sec_number).returning(m.Person.name))
