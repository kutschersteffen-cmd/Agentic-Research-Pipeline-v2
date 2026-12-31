"""Company registry: resolves a company row (universe file, provider record) to one company UUID
through identifier aliases (`company_identifiers`)."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Collection
from contextlib import suppress
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import ARRAY, String, any_, cast, literal, or_, select
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from arp.core.gics import sector_name
from arp.core.regions import country_name
from arp.db.company_merge import move_rows, refuse_unless_mergeable
from arp.db.models import Company, CompanyIdentifier, IdScheme, RunCompany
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
    if scheme == IdScheme.UNIVERSE:  # what a file or a run calls a company: also its registry id, which is no stored alias
        return registry_ids(session, [value]).get(value)
    return _stored(session, scheme, value)


def _stored(session: Session, scheme: str, value: str) -> UUID | None:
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
    (followed through a merge), else the active LEI alias, the
    registry id or UNIVERSE alias `universe_id` is, or the ISIN alias. Never creates one."""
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
    if lei and (found := _active(session, IdScheme.LEI, lei)):
        return found
    if universe_id and (found := registry_ids(session, [universe_id]).get(universe_id)):
        return found
    return _active(session, IdScheme.ISIN, isin) if isin else None


def _any(values: Collection, kind):
    """`= ANY(...)` with the values as one array: Postgres takes at most 65,535 parameters, and a Security Master can have more issuers."""
    return any_(literal(list(values), ARRAY(kind)))


def registry_ids(session: Session, keys: Collection[str]) -> dict[str, UUID]:
    """The company each of `keys` names: its registry id (followed through a merge) or an older id, which is a `UNIVERSE`
    alias or `isin_<ISIN>`. A key that names no company is left out."""
    if not keys:
        return {}
    spellings: dict[str, dict[str, list[str]]] = {
        scheme: defaultdict(list) for scheme in (IdScheme.ISIN, IdScheme.UNIVERSE, IdScheme.MERGED_INTO)}
    own: dict[UUID, list[str]] = defaultdict(list)
    for key in keys:
        value = normalise_identifier(IdScheme.UNIVERSE, key)
        for scheme in (IdScheme.UNIVERSE, IdScheme.MERGED_INTO):
            spellings[scheme][value].append(key)
        if value.startswith("ISIN_"):
            spellings[IdScheme.ISIN][value.removeprefix("ISIN_")].append(key)
        with suppress(ValueError):
            own[UUID(key)].append(key)
    named = select(literal("own").label("scheme"), cast(Company.id, String), Company.id).where(Company.id == _any(own, PGUUID)).union_all(
        select(CompanyIdentifier.scheme, CompanyIdentifier.value, CompanyIdentifier.company_id).where(
            or_(*((CompanyIdentifier.scheme == scheme) & (CompanyIdentifier.value == _any(values, String)) for scheme, values in spellings.items())),
            CompanyIdentifier.valid_to.is_(None)))
    counts_last = [IdScheme.ISIN, IdScheme.UNIVERSE, "own", IdScheme.MERGED_INTO]  # the last one that names a company wins
    rows = sorted(session.execute(named), key=lambda row: counts_last.index(row.scheme))
    return {key: company_id for scheme, value, company_id in rows
            for key in (own[company_id] if scheme == "own" else spellings[scheme][value])}


def countries_of(session: Session, keys: Collection[str], run_ids: Collection[str] = ()) -> dict[str, str | None]:
    """The country the register stores for each company that `keys` names (an id of the registry, an older one, or the id a run gave it); the country
    a run's company list carries serves where the register has none. A company without one maps to None."""
    ids = registry_ids(session, keys)
    ref_country: dict[str, str | None] = {}
    if run_ids:
        for company_id, ref in session.execute(select(RunCompany.company_id, RunCompany.ref).where(RunCompany.run_id == _any(set(run_ids), String))):
            key = str(ref.get("company_id") or "")
            if key in keys:
                ids.setdefault(key, company_id)
                ref_country[key] = ref.get("country")
    countries = dict(session.execute(select(Company.id, Company.country).where(Company.id == _any(set(ids.values()), PGUUID))).all()) if ids else {}
    return {key: countries.get(company_id) or ref_country.get(key) for key, company_id in ids.items()}


def add_issuer_ids(session: Session, issuers: dict[str, list[tuple[str, str]]]) -> None:
    """Records the id a Security Master file gives an issuer as an older id of its company, so that files which name the issuer
    find it. `issuers`: the (scheme, value) identifiers of each. An issuer of no company, or of several, is left out."""
    ids = {issuer: [(scheme, normalise_identifier(scheme, value)) for scheme, value in given] for issuer, given in issuers.items()}
    values = {value for given in ids.values() for _, value in given}
    owner = {(scheme, value): company_id for scheme, value, company_id in session.execute(
        select(CompanyIdentifier.scheme, CompanyIdentifier.value, CompanyIdentifier.company_id).where(
            CompanyIdentifier.value == _any(values, String), CompanyIdentifier.valid_to.is_(None)))}
    known = registry_ids(session, issuers)
    new: dict[str, UUID] = {}
    for issuer, given in ids.items():
        owners = {owner[i] for i in given if i in owner}
        if issuer not in known and len(owners) == 1:
            new.setdefault(normalise_identifier(IdScheme.UNIVERSE, issuer), owners.pop())
    session.add_all(CompanyIdentifier(company_id=company_id, scheme=str(IdScheme.UNIVERSE), value=value) for value, company_id in new.items())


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


def companies_for_refs(session: Session, refs: list[CompanyRef]) -> list[UUID | None]:
    """`company_for_ref` of each of `refs`, in one query per kind of identifier, not three or four per company."""
    leis = [normalise_identifier(IdScheme.LEI, r.lei or "") for r in refs]
    isins = [normalise_identifier(IdScheme.ISIN, r.isin or "") for r in refs]
    by_lei, by_isin = _stored_many(session, IdScheme.LEI, set(leis)), _stored_many(session, IdScheme.ISIN, set(isins))
    by_id = registry_ids(session, {r.company_id for r in refs if r.company_id} | {str(r.entity_id) for r in refs if r.entity_id})
    return [(r.entity_id and by_id.get(str(r.entity_id))) or by_lei.get(lei) or by_id.get(r.company_id) or by_isin.get(isin)
            for r, lei, isin in zip(refs, leis, isins, strict=True)]


def _stored_many(session: Session, scheme: IdScheme, values: set[str]) -> dict[str, UUID]:
    values.discard("")
    if not values:
        return {}
    rows = session.execute(select(CompanyIdentifier.value, CompanyIdentifier.company_id).where(
        CompanyIdentifier.scheme == str(scheme), CompanyIdentifier.value == _any(values, String), CompanyIdentifier.valid_to.is_(None)))
    return {value: company_id for value, company_id in rows}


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
                    if found[(scheme, value)] is None or (scheme == IdScheme.UNIVERSE and _must_keep(session, company_id, value)):
                        session.add(CompanyIdentifier(company_id=company_id, scheme=str(scheme), value=value))
                session.flush()
            return Resolution(company_id, created, [])
        except IntegrityError:
            # another session registered one of these identifiers first; re-read and attach to it
            if attempt:
                raise
    raise AssertionError("unreachable")


def _must_keep(session: Session, company_id: UUID, value: str) -> bool:
    """Whether a key that names the company without an alias is stored as one: rows filed under `isin_<ISIN>` are read by the
    alias, and a company without an older id stays filed under its registry id (see `keep_key`)."""
    if value == normalise_identifier(IdScheme.UNIVERSE, str(company_id)):
        return universe_id(session, company_id) is None
    return value.startswith("ISIN_") and _stored(session, IdScheme.UNIVERSE, value) is None


def resolve_company(session: Session, company: CompanyRef) -> Resolution:
    attrs = {
        k: v for k, v in company.model_dump(include={"country", "sector", "isic_code", "fiscal_year_end", "regimes"}).items() if v
    }
    if company.country:
        attrs["country"] = country_name(company.country)
    return resolve(session, identifiers_of(company), name=company.name, allow_create=True, attrs=attrs)


def universe_id(session: Session, company_id: UUID) -> str | None:
    """The id earlier runs and documents of a company are filed under (until documents are filed by central id)."""
    return session.scalar(select(CompanyIdentifier.value).where(
        CompanyIdentifier.company_id == company_id, CompanyIdentifier.scheme == str(IdScheme.UNIVERSE),
        CompanyIdentifier.valid_to.is_(None)).order_by(CompanyIdentifier.id).limit(1))


def keep_key(session: Session, company_id: UUID, key: str) -> bool:
    """Records `key` (a list's own id, or the registry id) as a `UNIVERSE` alias, so that a later list with another id does not
    change the key the company's documents are filed under. False when it is another company's, or empty."""
    value = normalise_identifier(IdScheme.UNIVERSE, key)
    if not value or _active(session, IdScheme.UNIVERSE, value) not in (None, company_id):
        return False
    if _stored(session, IdScheme.UNIVERSE, value) is None:
        try:
            with session.begin_nested():
                session.add(CompanyIdentifier(company_id=company_id, scheme=str(IdScheme.UNIVERSE), value=value))
        except IntegrityError:  # another upload took it first
            return False
    return True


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
