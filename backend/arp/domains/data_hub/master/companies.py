"""All companies of the Security Master (spec `data-hub`, decisions 29 and 31): search, one company, create one, add and
correct its identifiers."""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import date
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from arp.core.auth import Principal
from arp.core.errors import ClientInputError
from arp.core.gics import sector_name
from arp.core.regions import country_name
from arp.db.change_journal import recording
from arp.db.companies import lookup, normalise_identifier
from arp.db.company_merge import merged_into, not_merged_away
from arp.db.company_view import named_by_people
from arp.db.models import Company, CompanyIdentifier, DataChange, IdScheme
from arp.db.postgres_models import SecurityModel
from arp.domains.data_hub.states import matching
from arp.domains.data_hub.states.companies import read_finder
from arp.domains.data_hub.states.held import HeldSecurity, Line, finder_for, securities_in, snapshots_in_use
from arp.domains.data_hub.states.twins import name_key
from arp.holdings.validate import isin_is_valid
from arp.schemas.issuer import lei_is_valid

CREATED, IDENTIFIER = "company", "identifier"
Scheme = Literal["ISIN", "LEI", "CIK", "TICKER"]
SCHEMES: tuple[Scheme, ...] = ("ISIN", "LEI", "CIK", "TICKER")
_VALID = {
    "ISIN": isin_is_valid,
    "LEI": lei_is_valid,
    "CIK": lambda value: value.isdigit() and len(value) <= 10,
    "TICKER": lambda value: 0 < len(value) <= 20,
}
_UNSAFE = ("=", "+", "-", "@", "\t", "\r")  # a spreadsheet would run such a cell as a formula


class Taken(ClientInputError):
    """Another company has the identifier or the name."""

    status_code = 409


class NotValid(ClientInputError):
    status_code = 422


class UnknownIdentifier(ClientInputError):
    status_code = 404


# --- shapes ---


class MasterIdentifier(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    identifier_id: int = Field(validation_alias="id")
    scheme: Scheme
    value: str
    valid_from: date
    valid_to: date | None


class MasterRow(BaseModel):
    company_id: UUID
    name: str
    country: str | None
    sector: str | None
    identifiers: list[MasterIdentifier]


class MasterPage(BaseModel):
    total: int
    rows: list[MasterRow]
    countries: list[str]
    sectors: list[str]


class HeldAs(BaseModel):
    portfolio: str
    security: str  # its ISIN, else its name
    value_eur: float | None


class MasterCompany(MasterRow):
    restricted: bool
    held_in: list[HeldAs] | None  # None: the reader may not see holdings


class NewIdentifier(BaseModel):
    scheme: Scheme
    value: str


class NewCompany(BaseModel):
    name: str
    identifiers: list[NewIdentifier]
    country: str | None = None
    sector: str | None = None
    security_id: str | None = None  # match this security to it as well, as a change of its own
    even_so: bool = False  # although a company of this name exists


class IdentifierCorrection(BaseModel):
    value: str
    kind: Literal["typo", "changed"]
    on: date | None = None  # the first day of the new value; today


class MasterFilter(BaseModel):
    q: str = ""
    sector: str | None = None
    country: str | None = None


# --- reading ---


def identifiers_of(session: Session, company_ids: list[UUID]) -> dict[UUID, list[MasterIdentifier]]:
    """Each company's identifiers that people know it by, the current ones first."""
    i = CompanyIdentifier
    out: dict[UUID, list[MasterIdentifier]] = defaultdict(list)
    rows = session.scalars(select(i).where(i.company_id.in_(company_ids), i.scheme.in_(SCHEMES)).order_by(i.valid_to.desc().nulls_first(), i.id))
    for row in rows:
        out[row.company_id].append(MasterIdentifier.model_validate(row))
    return out


def list_companies(session: Session, wanted: MasterFilter, offset: int, limit: int | None) -> MasterPage:
    where = [named_by_people(), not_merged_away()]
    if wanted.q.strip():
        where.append(_matches(wanted.q.strip()))
    stored = session.execute(select(Company.country, Company.sector).where(named_by_people(), not_merged_away()).distinct()).all()
    if wanted.country:  # stored as a name or as a code
        where.append(Company.country.in_({c for c, _ in stored if c and country_name(c) == wanted.country}))
    if wanted.sector:
        where.append(Company.sector.in_({s for _, s in stored if s and sector_name(s) == wanted.sector}))
    companies = session.scalars(select(Company).where(*where).order_by(func.lower(Company.name), Company.id).offset(offset).limit(limit)).all()
    identifiers = identifiers_of(session, [c.id for c in companies])
    return MasterPage(
        total=session.scalar(select(func.count()).select_from(Company).where(*where)) or 0,
        rows=[MasterRow(**_master_data(c, identifiers[c.id])) for c in companies],
        countries=sorted({country_name(c) for c, _ in stored if c}), sectors=sorted({sector_name(s) for _, s in stored} - {sector_name(None)}),
    )


def _matches(q: str):
    """Name, or an identifier, also an ended one."""
    i = CompanyIdentifier
    known_by = select(i.company_id).where(i.scheme.in_(SCHEMES), i.value.contains(normalise_identifier("", q), autoescape=True))
    return or_(Company.name.icontains(q, autoescape=True), Company.id.in_(known_by))


def companies_csv(session: Session, wanted: MasterFilter) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["name", "country", "sector", *(s.lower() for s in SCHEMES)])
    for row in list_companies(session, wanted, 0, None).rows:
        ids = [" ".join(i.value for i in row.identifiers if i.scheme == s and i.valid_to is None) for s in SCHEMES]
        writer.writerow([_cell(v) for v in (row.name, row.country, row.sector, *ids)])
    return out.getvalue()


def _cell(value: str | None) -> str:
    return f"'{value}" if value and value.startswith(_UNSAFE) else value or ""


def read_company(session: Session, company_id: UUID, *, with_holdings: bool) -> MasterCompany:
    """One company; the id of a merged one opens the company it went into."""
    company = _company(session, company_id)
    held_in = None
    if with_holdings:
        held_in = [HeldAs(portfolio=h.name, security=s.isin or s.name, value_eur=h.value_eur)
                   for s in held_in_use(session) if s.company_id == company.id for h in s.held_in]
    return MasterCompany(**_master_data(company, identifiers_of(session, [company.id])[company.id]), restricted=company.is_restricted, held_in=held_in)


def held_in_use(session: Session) -> list[HeldSecurity]:
    """What everyone sees now, whatever a new state's files hold."""
    snapshots = snapshots_in_use(session)
    return securities_in(snapshots, finder_for(session, snapshots, []))


def changes_of(session: Session, company_id: UUID) -> list[DataChange]:
    """The recorded changes that name the company, newest first."""
    company = _company(session, company_id)
    return list(session.scalars(select(DataChange).where(DataChange.payload.contains({"company_ids": [str(company.id)]})).order_by(DataChange.at.desc())))


def _master_data(company: Company, identifiers: list[MasterIdentifier]) -> dict:
    return {"company_id": company.id, "name": company.name, "country": country_of(company), "sector": sector_of(company), "identifiers": identifiers}


def country_of(company: Company) -> str | None:
    return country_name(company.country) if company.country else None


def sector_of(company: Company) -> str | None:
    name = sector_name(company.sector)
    return None if name == sector_name(None) else name  # stored as unknown is not known


def _company(session: Session, company_id: UUID) -> Company:
    company = session.get(Company, merged_into(session, company_id) or company_id)
    if company is None:
        raise matching.UnknownCompany("Unknown company.")
    return company


# --- writing ---


def create_company(session: Session, new: NewCompany, by: Principal) -> DataChange:
    name, given = new.name.strip(), [i for i in new.identifiers if i.value.strip()]
    if not name or not given:
        raise NotValid("Give a name and at least one identifier.")
    identifiers = list(dict.fromkeys((i.scheme, _checked(session, i.scheme, i.value)) for i in given))
    if not new.even_so and (same := _of_same_name(session, name)):
        raise Taken(f"{same} already exists.")
    company = Company(id=uuid4(), name=name, country=(new.country or "").strip() or None, sector=(new.sector or "").strip() or None)
    with recording(session, CREATED, f"Created {name}", by, _of(company)) as change:
        session.add(company)
        session.flush()
        session.add_all(CompanyIdentifier(company_id=company.id, scheme=scheme, value=value) for scheme, value in identifiers)
        matching.text_key(session, company.id)
        for scheme, value in identifiers:
            _settle_holdings(session, scheme, value)
    return change


def add_identifier(session: Session, company_id: UUID, new: NewIdentifier, by: Principal) -> DataChange:
    company, value = _company(session, company_id), _checked(session, new.scheme, new.value)
    matching.text_key(session, company.id)  # before the change, see to_match.match
    with recording(session, IDENTIFIER, f"Added {new.scheme} {value} to {company.name}", by, _of(company)) as change:
        session.add(CompanyIdentifier(company_id=company.id, scheme=new.scheme, value=value))
        _settle_holdings(session, new.scheme, value)
    return change


def correct_identifier(session: Session, company_id: UUID, identifier_id: int, correction: IdentifierCorrection, by: Principal) -> DataChange:
    """`typo` replaces the value; `changed` ends it on a day and starts the new one there."""
    company, row = _company(session, company_id), session.get(CompanyIdentifier, identifier_id)
    if row is None or row.company_id != company.id or row.scheme not in SCHEMES:
        raise UnknownIdentifier("Unknown identifier.")
    if row.valid_to is not None:
        raise NotValid("This identifier has ended and stays as it is.")
    value, on = _checked(session, row.scheme, correction.value), correction.on or date.today()
    if on > date.today():
        raise NotValid("The day cannot be in the future.")
    matching.text_key(session, company.id)  # before the change, see to_match.match
    with recording(session, IDENTIFIER, f"Changed {row.scheme} {row.value} of {company.name} to {value}", by, _of(company)) as change:
        if correction.kind == "typo":
            wrong, row.value = row.value, value
            _settle_holdings(session, row.scheme, wrong, taken_from=company)
        else:
            row.valid_from, row.valid_to = min(row.valid_from, on), on  # valid_from is often only the day of the import
            session.flush()
            session.add(CompanyIdentifier(company_id=company.id, scheme=row.scheme, value=value, valid_from=on))
        _settle_holdings(session, row.scheme, value)
    return change


def _of(company: Company) -> dict:
    return {"company_ids": [str(company.id)]}


def _checked(session: Session, scheme: str, raw: str) -> str:
    """The identifier as it is stored, if it is valid and nobody has it."""
    value = normalise_identifier(scheme, raw)
    if not _VALID[scheme](value):
        raise NotValid(f"Not a valid {scheme}.")
    if owner := lookup(session, IdScheme(scheme), value):
        raise Taken(f"This {scheme} belongs to {session.get_one(Company, owner).name}.")
    return value


def _of_same_name(session: Session, name: str) -> str | None:
    names = session.scalars(select(Company.name).where(named_by_people(), not_merged_away()))
    return next((other for other in names if name_key(other) == name_key(name)), None)


def _settle_holdings(session: Session, scheme: str, value: str, taken_from: Company | None = None) -> None:
    """The stored securities with this ISIN go to the company it leads to now, as they will in every later file. `taken_from`
    had the value by mistake and loses them. What a person matched or set aside stays."""
    session.flush()
    if scheme != "ISIN":
        return
    decided = matching.read_matches(session)
    securities = [s for s in session.scalars(select(SecurityModel).where(SecurityModel.isin == value))
                  if s.security_id not in decided.companies and s.security_id not in decided.set_aside]
    if taken_from is not None:
        for security in securities:
            matching.unlink_security(session, security.security_id, taken_from.id)
    finder = read_finder(session, [s.security_id for s in securities], None)
    for security in securities:
        owner = finder.of(Line(security.security_id, value, None, security.name, None, 0, None), date.today().isoformat())
        if owner and owner.company_id and owner.company_id != security.company_uuid:
            matching.link_security(session, security.security_id, owner.company_id)
