"""What a person decided about who is who (spec `data-hub`, decisions 16 and 28): the company of a security, securities set
aside, and companies of one name kept apart. A decision counts at once and holds for later files.

Every function works in the caller's session, so that `change_journal.recording` can journal it and undo it as a whole.
The decisions are `app_documents`, one per security and one per pair, so that undoing one never meets another."""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations
from uuid import UUID

from sqlalchemy import delete, exists, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from arp.core.errors import ClientInputError
from arp.db.companies import normalise_identifier
from arp.db.company_merge import merged_into
from arp.db.models import Company, CompanyIdentifier, IdScheme
from arp.db.postgres_models import CompanyModel, HoldingModel, SecurityModel, SecurityResolutionModel
from arp.db.session import transaction
from arp.domains.data_hub.states.store import documents, refuse_while_writing
from arp.domains.data_hub.states.twins import Pair
from arp.holdings.intake import KnownCompany
from arp.schemas.common import now_iso

MATCHES, APART = "data_hub_matches", "data_hub_kept_apart"


class UnknownCompany(ClientInputError):
    status_code = 404


@dataclass
class Matches:
    companies: dict[str, UUID] = field(default_factory=dict)  # by security id, followed through merges
    set_aside: set[str] = field(default_factory=set)


def merge_aliases(session: Session) -> dict[UUID, UUID]:
    """Every company merged away, with the one it went into."""
    rows = session.execute(select(CompanyIdentifier.value, CompanyIdentifier.company_id).where(
        CompanyIdentifier.scheme == str(IdScheme.MERGED_INTO), CompanyIdentifier.valid_to.is_(None)))
    return {UUID(value): company_id for value, company_id in rows if UUID(value) != company_id}


def read_matches(session: Session) -> Matches:
    merged, found = merge_aliases(session), Matches()
    for security_id, decision in documents(session, MATCHES).list_items():
        if decision["company_id"] is None:
            found.set_aside.add(security_id)
        else:
            company_id = UUID(decision["company_id"])
            found.companies[security_id] = merged.get(company_id, company_id)
    return found


def match(session: Session, security_id: str, company_id: UUID, by: str) -> None:
    """`security_id` belongs to `company_id`, in every holding stored and in every later file. A security that only a load of
    the new state names has no row yet: its decision waits here for the release."""
    refuse_while_writing(session)
    company_id = merged_into(session, company_id) or company_id
    if session.get(Company, company_id) is None:
        raise UnknownCompany("Unknown company.")
    documents(session, MATCHES).put(security_id, {"company_id": str(company_id), "by": by, "at": now_iso()})
    if session.get(SecurityModel, security_id) is not None:
        link_security(session, security_id, company_id)


def set_aside(session: Session, security_ids: list[str], by: str) -> None:
    """These securities need no company: cash, funds and the like."""
    refuse_while_writing(session)
    for security_id in security_ids:
        documents(session, MATCHES).put(security_id, {"company_id": None, "by": by, "at": now_iso()})


def link_security(session: Session, security_id: str, company_id: UUID) -> None:
    """Writes the company on the security, its resolution and its holdings rows: the registry id, and the older text id
    that observations and Ask ARP go by."""
    key = text_key(session, company_id)
    session.execute(update(SecurityModel).where(SecurityModel.security_id == security_id).values(company_uuid=company_id, company_id=key))
    resolved = {"company_id": key, "company_uuid": company_id, "confidence": 1.0, "method": "manual", "needs_review": False, "resolved_at": now_iso()}
    session.execute(insert(SecurityResolutionModel).values(security_id=security_id, **resolved)
                    .on_conflict_do_update(index_elements=["security_id"], set_=resolved))
    session.execute(update(HoldingModel).where(HoldingModel.security_id == security_id).values(company_id=company_id))


def is_linked(session: Session, security_id: str, company_id: UUID) -> bool:
    """Whether a stored row still names the company for this security."""
    s, h = SecurityModel, HoldingModel
    return bool(session.scalar(select(
        exists().where(s.security_id == security_id, s.company_uuid == company_id) | exists().where(h.security_id == security_id, h.company_id == company_id))))


def unlink_security(session: Session, security_id: str, company_id: UUID) -> None:
    """Takes `company_id` off the security, its resolution and its holdings rows. Rows that name another company stay."""
    s, r, h = SecurityModel, SecurityResolutionModel, HoldingModel
    session.execute(update(s).where(s.security_id == security_id, s.company_uuid == company_id).values(company_uuid=None, company_id=None))
    session.execute(delete(r).where(r.security_id == security_id, r.company_uuid == company_id))
    session.execute(update(h).where(h.security_id == security_id, h.company_id == company_id).values(company_id=None))


def text_key(session: Session, company_id: UUID) -> str:
    return text_keys(session, {company_id})[company_id]


def text_keys(session: Session, company_ids: set[UUID]) -> dict[UUID, str]:
    """Each company's id in `legacy_companies`, its oldest one; a company without a row there gets one under its registry id."""
    rows = session.execute(text("""
        SELECT DISTINCT ON (ci.company_id) ci.company_id, lc.company_id FROM company_identifiers ci
        JOIN legacy_companies lc ON upper(regexp_replace(lc.company_id, '\\s', '', 'g')) = ci.value
        WHERE ci.company_id = ANY(:ids) AND ci.scheme = 'UNIVERSE' AND ci.valid_to IS NULL ORDER BY ci.company_id, ci.id"""),
        {"ids": list(company_ids)})  # fmt: skip
    known = {company_id: key for company_id, key in rows}
    return {company_id: known.get(company_id) or _add_text_key(session, company_id) for company_id in company_ids}


def _add_text_key(session: Session, company_id: UUID) -> str:
    company, key = session.get_one(Company, company_id), str(company_id)
    session.add(CompanyModel(company_id=key, name=company.name, country=company.country, sector=company.sector, isic_code=company.isic_code))
    session.add(CompanyIdentifier(company_id=company_id, scheme=str(IdScheme.UNIVERSE), value=normalise_identifier(IdScheme.UNIVERSE, key)))
    session.flush()
    return key


def decided_companies(dsn: str) -> dict[str, KnownCompany | None]:
    """What people decided, by security id, as the intake takes it; None: set aside."""
    with transaction(dsn) as session:
        found = read_matches(session)
        keys = text_keys(session, set(found.companies.values()))
        known = {security_id: KnownCompany(keys[company_id], company_id) for security_id, company_id in found.companies.items()}
        return {**known, **dict.fromkeys(found.set_aside)}


def keep_apart(session: Session, company_ids: list[UUID], by: str) -> None:
    """These companies share a name and are different ones: no pair of them is asked about again."""
    for a, b in combinations(sorted(set(company_ids)), 2):
        documents(session, APART).put(f"{a}:{b}", {"by": by, "at": now_iso()})


def kept_apart(session: Session) -> set[Pair]:
    """The pairs kept apart, each company followed through merges."""
    merged = merge_aliases(session)
    pairs = ([UUID(part) for part in key.split(":")] for key in documents(session, APART).list_keys())
    return {frozenset(merged.get(company_id, company_id) for company_id in pair) for pair in pairs}
