"""Company registry: resolves a company row (universe file, provider record) to one company UUID
through identifier aliases (`company_identifiers`)."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from arp.core.gics import sector_name
from arp.db.company_merge import move_rows, refuse_unless_mergeable
from arp.db.models import Company, CompanyIdentifier, IdScheme
from arp.schemas.common import CompanyRef


@dataclass
class Resolution:
    company_id: UUID | None
    created: bool
    conflict: list[UUID] = field(default_factory=list)


def normalise_identifier(scheme: str, value: str) -> str:
    v = "".join(value.split()).upper()
    return v.lstrip("0") if scheme == "CIK" else v


def identifiers_of(company: CompanyRef) -> list[tuple[IdScheme, str]]:
    pairs = [
        (IdScheme.LEI, company.lei),
        (IdScheme.ISIN, company.isin),
        (IdScheme.CIK, company.cik),
        (IdScheme.UNIVERSE, company.company_id),
    ]  # never TICKER: tickers repeat across exchanges and get reused, so they must not match or merge companies
    return [(s, normalise_identifier(s, v)) for s, v in pairs if v and normalise_identifier(s, v)]


def _active(session: Session, scheme: str, value: str) -> UUID | None:
    return session.scalar(
        select(CompanyIdentifier.company_id).where(
            CompanyIdentifier.scheme == str(scheme),
            CompanyIdentifier.value == normalise_identifier(scheme, value),
            CompanyIdentifier.valid_to.is_(None),
        )
    )


def lookup(session: Session, scheme: IdScheme, value: str) -> UUID | None:
    return _active(session, scheme, value)


def company_for(
    session: Session, *, issuer_key: str | None = None, issuer_scheme: str | None = None,
    isin: str | None = None, universe_id: str | None = None,
) -> UUID | None:
    """The company a legacy-keyed row names, or None: an INTERNAL issuer key that is a company UUID
    (followed through a merge), else the active LEI, UNIVERSE or ISIN alias. Never creates one."""
    if issuer_key and issuer_scheme == "INTERNAL":
        try:
            key = UUID(issuer_key)
        except ValueError:
            key = None  # a security-master issuer id, not a registry UUID
        if key is not None:
            merged = _active(session, IdScheme.MERGED_INTO, str(key))
            if merged or session.get(Company, key):
                return merged or key
    lei = issuer_key if issuer_scheme == "LEI" else None
    for scheme, value in ((IdScheme.LEI, lei), (IdScheme.UNIVERSE, universe_id), (IdScheme.ISIN, isin)):
        if value and normalise_identifier(scheme, value) and (found := _active(session, scheme, value)):
            return found
    return None


def run_company(company: Company, company_id: str, activity_codes: list[str]) -> CompanyRef:
    """A registry company as a run takes it, keyed `company_id`."""
    return CompanyRef(
        company_id=company_id, entity_id=company.id, name=company.name, country=company.country, sector=company.sector,
        isic_code=company.isic_code, activity_codes=activity_codes, fiscal_year_end=company.fiscal_year_end, regimes=list(company.regimes or []))


def company_for_ref(session: Session, ref: CompanyRef) -> UUID | None:
    """The registry company a run company names, or None: its `entity_id` (followed through a merge), else its
    LEI, universe id or ISIN alias. Never creates one."""
    if ref.entity_id and (found := company_for(session, issuer_key=str(ref.entity_id), issuer_scheme="INTERNAL")):
        return found
    lei = normalise_identifier(IdScheme.LEI, ref.lei or "")
    return company_for(session, issuer_key=lei or None, issuer_scheme="LEI", universe_id=ref.company_id, isin=ref.isin)


def resolve(
    session: Session, ids: list[tuple[IdScheme, str]], *, name: str, allow_create: bool, attrs: dict | None = None
) -> Resolution:
    ids = [(s, normalise_identifier(s, v)) for s, v in ids if v and s != IdScheme.TICKER and normalise_identifier(s, v)]
    for attempt in (0, 1):
        found = {s_v: _active(session, *s_v) for s_v in ids}
        owners = list(dict.fromkeys(c for c in found.values() if c is not None))
        if len(owners) > 1:
            return Resolution(None, False, owners)
        if not owners and not (allow_create and ids):
            return Resolution(None, False, [])
        try:
            with session.begin_nested():
                created = not owners
                if created:
                    company = Company(name=name, **(attrs or {}))
                    session.add(company)
                    session.flush()
                company_id = company.id if created else owners[0]
                for scheme, value in ids:
                    if found[(scheme, value)] is None:
                        session.add(CompanyIdentifier(company_id=company_id, scheme=str(scheme), value=value))
                session.flush()
            return Resolution(company_id, created, [])
        except IntegrityError:
            # another session registered one of these identifiers first; re-read and attach to it
            if attempt:
                raise
    raise AssertionError("unreachable")


def resolve_company(session: Session, company: CompanyRef) -> Resolution:
    attrs = {
        k: v for k, v in company.model_dump(include={"country", "sector", "isic_code", "fiscal_year_end", "regimes"}).items() if v
    }
    return resolve(session, identifiers_of(company), name=company.name, allow_create=True, attrs=attrs)


def universe_id(session: Session, company_id: UUID) -> str | None:
    """The id earlier runs and documents of a company are filed under (until documents are filed by central id)."""
    return session.scalar(select(CompanyIdentifier.value).where(
        CompanyIdentifier.company_id == company_id, CompanyIdentifier.scheme == str(IdScheme.UNIVERSE),
        CompanyIdentifier.valid_to.is_(None)).order_by(CompanyIdentifier.id).limit(1))


def universe_key(session: Session, company_id: UUID) -> str:
    """The key a company's runs and documents are filed under: its universe id, else its central id."""
    central = str(company_id)
    universe = universe_id(session, company_id)
    return central if universe in (None, normalise_identifier(IdScheme.UNIVERSE, central)) else universe


def universe_keys(session: Session, company_ids: list[UUID]) -> dict[UUID, str]:
    """`universe_key` of many companies in one query."""
    if not company_ids:
        return {}
    first: dict[UUID, str] = {}
    for company_id, value in session.execute(select(CompanyIdentifier.company_id, CompanyIdentifier.value).where(
            CompanyIdentifier.company_id.in_(company_ids), CompanyIdentifier.scheme == str(IdScheme.UNIVERSE),
            CompanyIdentifier.valid_to.is_(None)).order_by(CompanyIdentifier.id)):
        first.setdefault(company_id, value)  # the oldest, as `universe_id` takes it
    return {i: str(i) if first.get(i) in (None, normalise_identifier(IdScheme.UNIVERSE, str(i))) else first[i] for i in company_ids}


def ensure_universe_company(session: Session, universe_id: str, *, name: str | None = None) -> UUID:
    res = resolve(session, [(IdScheme.UNIVERSE, universe_id)], name=name or universe_id, allow_create=True)
    assert res.company_id is not None
    return res.company_id


def merge(session: Session, keep: UUID, drop: UUID) -> Counter:
    """Re-points every row that references `drop` at `keep` (see `company_merge.move_rows`), then records `keep`
    MERGED_INTO-aliased by `drop`'s id. `keep` takes over a country or sector it does not have. Returns the row counts of `move_rows`. Raises ValueError, changing nothing, when the pair cannot be merged."""
    refuse_unless_mergeable(session, keep, drop)
    moved = move_rows(session, keep, drop)
    kept, dropped = session.get_one(Company, keep), session.get_one(Company, drop)
    kept.is_restricted = kept.is_restricted or dropped.is_restricted  # the guard on proposals must not get lost
    kept.country = kept.country or dropped.country
    if sector_name(kept.sector) == sector_name(None):  # `Unknown` counts as none
        kept.sector = dropped.sector or kept.sector
    session.add(
        CompanyIdentifier(
            company_id=keep, scheme=IdScheme.MERGED_INTO, value=normalise_identifier(IdScheme.MERGED_INTO, str(drop))
        )
    )
    session.flush()
    return moved


def resolve_universe(companies: list[CompanyRef], session) -> tuple[list[CompanyRef], list[dict]]:
    """Sets `entity_id` on each company via the registry. Identity conflicts are returned (not resolved)."""
    resolved: list[CompanyRef] = []
    conflicts: list[dict] = []
    for c in companies:
        r = resolve_company(session, c)
        if r.conflict:
            conflicts.append({"kind": "identity_conflict", "company_id": c.company_id, "conflict": [str(u) for u in r.conflict]})
        else:
            resolved.append(c.model_copy(update={"entity_id": r.company_id}))
    return resolved, conflicts


from arp.schemas.issuer import register_session_resolver  # noqa: E402

register_session_resolver(lambda session, company: resolve_company(session, company).company_id)
