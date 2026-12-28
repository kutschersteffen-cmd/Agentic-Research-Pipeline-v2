"""Companies listed twice (spec `data-hub`, decision 30): the groups of one name, what ARP advises, keeping them apart."""

from __future__ import annotations

from collections import defaultdict
from itertools import combinations
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import InstrumentedAttribute, Session

from arp.core.auth import Principal
from arp.core.errors import ClientInputError
from arp.db.change_journal import recording
from arp.db.company_merge import merged_into
from arp.db.models import Company, CompanyFact, DataChange
from arp.db.postgres_models import StwEngagementModel, VoteMeetingModel
from arp.db.session import transaction
from arp.domains.data_hub.changes import merge_companies
from arp.domains.data_hub.master.companies import MasterIdentifier, country_of, held_in_use, identifiers_of, sector_of
from arp.domains.data_hub.master.to_match import Holder, known_companies
from arp.domains.data_hub.states import matching
from arp.domains.data_hub.states.held import HeldSecurity
from arp.domains.data_hub.states.picture import picture_now
from arp.domains.data_hub.states.store import refuse_while_writing
from arp.domains.data_hub.states.twins import twins

KEEP_APART = "keep_apart"
Advice = Literal["Merge", "Keep apart"]


class TwinEntry(BaseModel):
    company_id: UUID
    name: str
    name_apart: str  # the name it gets when the companies are kept apart
    country: str | None
    sector: str | None
    identifiers: list[MasterIdentifier]
    held_in: list[Holder]
    votes: int  # shareholder meetings
    engagements: int


class TwinGroup(BaseModel):
    name: str
    advice: Advice
    entries: list[TwinEntry]  # the one with the most data first: a merge keeps it unless the person picks another


class ListedTwice(BaseModel):
    groups: list[TwinGroup]


class NotApplied(BaseModel):
    name: str
    reason: str


class Followed(BaseModel):
    merged: int
    kept_apart: int
    failed: list[NotApplied]


def read_twice(dsn: str) -> ListedTwice:
    held = picture_now(dsn).securities_in_use
    with transaction(dsn) as session:
        return list_twice(session, held)


def list_twice(session: Session, held: list[HeldSecurity] | None = None) -> ListedTwice:
    """`held`: `held_in_use`, when already read."""
    groups = twins(((c.company_id, c.name) for c in known_companies(session)), matching.kept_apart(session))
    ids = [i for group in groups for i in group]
    companies = {c.id: c for c in session.scalars(select(Company).where(Company.id.in_(ids)))}
    identifiers, held_in = identifiers_of(session, ids), _held_in(held_in_use(session) if held is None else held)
    votes, engagements = _count(session, VoteMeetingModel.company_uuid, ids), _count(session, StwEngagementModel.company_uuid, ids)
    values = _count(session, CompanyFact.company_id, ids)

    def group_of(members: list[UUID]) -> TwinGroup:
        apart = names_apart([companies[i] for i in members])
        entries = [
            TwinEntry(
                company_id=i, name=companies[i].name, name_apart=apart[i], country=country_of(companies[i]), sector=sector_of(companies[i]),
                identifiers=[x for x in identifiers[i] if x.valid_to is None], held_in=held_in.get(i, []), votes=votes.get(i, 0),
                engagements=engagements.get(i, 0),
            )
            for i in members
        ]
        entries.sort(key=lambda e: _amount_of_data(e, values.get(e.company_id, 0)), reverse=True)
        return TwinGroup(name=entries[0].name, advice=advice([companies[i] for i in members]), entries=entries)

    return ListedTwice(groups=[group_of(members) for members in groups])


def advice(companies: list[Company]) -> Advice:
    """`Keep apart` when two of them are known to differ in country or sector."""
    differ = any(
        a and b and a != b for x, y in combinations(companies, 2) for a, b in ((country_of(x), country_of(y)), (sector_of(x), sector_of(y))))
    return "Keep apart" if differ else "Merge"


def names_apart(companies: list[Company]) -> dict[UUID, str]:
    """`EQT (Sweden)`: the country tells them apart, else the sector; a company with neither keeps its name."""
    tell_by = next((of for of in (country_of, sector_of) if len({of(c) for c in companies}) > 1), None)
    return {c.id: f"{c.name} ({mark})" if tell_by and (mark := tell_by(c)) else c.name for c in companies}


class AlreadyApart(ClientInputError):
    status_code = 409


def _lock(session: Session, company_ids: list[UUID]) -> None:
    """Whoever decides about one of these companies at the same time waits, and then sees what was decided."""
    session.execute(select(Company.id).where(Company.id.in_(company_ids)).order_by(Company.id).with_for_update())


def _are_apart(session: Session, company_ids: list[UUID]) -> bool:
    apart = matching.kept_apart(session)
    return all(frozenset(pair) in apart for pair in combinations(company_ids, 2))


def keep_apart(session: Session, company_ids: list[UUID], names: dict[UUID, str], by: Principal) -> DataChange:
    """Remembers that these are different companies and gives them names that say so."""
    ids = list(dict.fromkeys(company_ids))
    _lock(session, ids)
    companies = [session.get(Company, i) for i in ids]
    if len(companies) < 2 or any(c is None or merged_into(session, c.id) for c in companies):
        raise matching.UnknownCompany("Name at least two companies that ARP has.")
    if _are_apart(session, ids):
        raise AlreadyApart("These companies are kept apart already.")
    new_names = names_apart(companies) | {i: name.strip() for i, name in names.items() if name.strip()}  # type: ignore[arg-type]
    payload = {"company_ids": [str(c.id) for c in companies]}  # type: ignore[union-attr]
    with recording(session, KEEP_APART, f"Kept {companies[0].name} apart", by, payload) as change:  # type: ignore[union-attr]
        matching.keep_apart(session, [c.id for c in companies], by.name)  # type: ignore[union-attr]
        for company in companies:
            company.name = new_names[company.id]  # type: ignore[union-attr]
    return change


def follow_advice(dsn: str, by: Principal) -> Followed:
    """Does for every group what ARP advises, each group in its own transaction: one that fails stays in the list."""
    with transaction(dsn) as session:
        refuse_while_writing(session)
        groups = list_twice(session).groups
    done = Followed(merged=0, kept_apart=0, failed=[])
    for group in groups:
        kept, *others = [e.company_id for e in group.entries]
        try:
            with transaction(dsn) as session:
                _lock(session, [kept, *others])
                if any(merged_into(session, i) for i in (kept, *others)) or _are_apart(session, [kept, *others]):
                    continue  # somebody else decided it in the meantime
                if group.advice == "Merge":
                    for other in others:
                        merge_companies(session, kept, other, by)
                else:
                    keep_apart(session, [kept, *others], {}, by)
        except (ClientInputError, ValueError) as exc:
            done.failed.append(NotApplied(name=group.name, reason=str(exc)))
        except SQLAlchemyError:
            done.failed.append(NotApplied(name=group.name, reason="The database refused it. Open the group and try again."))
        else:
            done.merged += group.advice == "Merge"
            done.kept_apart += group.advice == "Keep apart"
    return done


def _held_in(securities: list[HeldSecurity]) -> dict[UUID, list[Holder]]:
    """What each company is held with, by portfolio."""
    values: dict[UUID, dict[str, float | None]] = defaultdict(dict)
    for security in securities:
        if security.company_id is not None:
            held = values[security.company_id]
            for h in security.held_in:
                held[h.name] = (held.get(h.name) or 0) + h.value_eur if h.value_eur is not None else held.get(h.name)
    return {i: [Holder(name=name, value_eur=value) for name, value in held.items()] for i, held in values.items()}


def _count(session: Session, company: InstrumentedAttribute, ids: list[UUID]) -> dict[UUID, int]:
    return dict(session.execute(select(company, func.count()).where(company.in_(ids)).group_by(company)).all())  # type: ignore[arg-type]


def _amount_of_data(entry: TwinEntry, values: int) -> tuple[float, int, int]:
    return sum(h.value_eur or 0 for h in entry.held_in), entry.votes + entry.engagements + values, len(entry.identifiers)
