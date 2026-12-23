"""The company of a security (spec `data-hub`, decision 16): a person's match, then the Security Master, then the registry's ISIN,
then the company the security has today. Two answers at one level count as none. Read once, then asked per security."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import NamedTuple, Protocol
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from arp.db.companies import normalise_identifier
from arp.db.models import Company, CompanyIdentifier, IdScheme
from arp.db.postgres_models import CompanyModel
from arp.domains.data_hub.states.matching import Matches, read_matches
from arp.schemas.issuer import IdentifierMap
from arp.storage.identifier_map import IdentifierIndex, IdentifierMapStore

REGISTERED = (IdScheme.LEI, IdScheme.ISIN)  # what the registry knows a company by, next to its issuer id


class Owner(NamedTuple):
    """The company found. An issuer the registry does not know yet has only its id in the Security Master."""

    company_id: UUID | None
    issuer_id: str | None = None

    @property
    def key(self) -> str:
        return str(self.company_id) if self.company_id else f"issuer:{self.issuer_id}"


class Listed(Protocol):
    """A line of a holdings file or a stored one: what identifies its security."""

    security_id: str
    isin: str | None
    lei: str | None


class SecurityToday(NamedTuple):
    security_id: str
    name: str
    asset_class: str
    company_id: UUID | None
    text_id: str | None


@dataclass
class Registry:
    """The active identifiers of the companies, by normalised value. `text_names`: companies known by their older text id."""

    names: dict[UUID, str] = field(default_factory=dict)
    countries: dict[UUID, str | None] = field(default_factory=dict)
    by_scheme: dict[str, dict[str, UUID]] = field(default_factory=dict)
    text_names: dict[str, str] = field(default_factory=dict)

    def find(self, scheme: str, value: str | None) -> UUID | None:
        return self.by_scheme.get(scheme, {}).get(normalise_identifier(scheme, value)) if value else None

    def of_text_id(self, text_id: str) -> Owner:
        """The company behind an id as holdings, observations and the Security Master write it."""
        if found := self.find(IdScheme.UNIVERSE, text_id):
            return Owner(found)
        try:
            company_id = UUID(text_id)
        except ValueError:
            return Owner(None, text_id)
        company_id = self.find(IdScheme.MERGED_INTO, text_id) or company_id
        return Owner(company_id) if company_id in self.names else Owner(None, text_id)

    def name_of(self, owner: Owner) -> str:
        known = self.names.get(owner.company_id) if owner.company_id else None
        return known or self.text_names.get(owner.issuer_id or "") or owner.issuer_id or ""


def read_registry(session: Session) -> Registry:
    registry = Registry(text_names={text_id: name for text_id, name in session.execute(select(CompanyModel.company_id, CompanyModel.name))})
    for company_id, name, country in session.execute(select(Company.id, Company.name, Company.country)):
        registry.names[company_id], registry.countries[company_id] = name, country
    active = select(CompanyIdentifier.scheme, CompanyIdentifier.value, CompanyIdentifier.company_id).where(CompanyIdentifier.valid_to.is_(None))
    for scheme, value, company_id in session.execute(active):
        registry.by_scheme.setdefault(scheme, {})[value] = company_id
    return registry


@dataclass
class CompanyFinder:
    registry: Registry
    matches: Matches
    master: list[IdentifierMap]
    today: dict[str, SecurityToday]
    _indexes: dict[str, IdentifierIndex] = field(default_factory=dict)
    _by_issuer: dict[str, list[IdentifierMap]] = field(default_factory=lambda: defaultdict(list))

    def of(self, line: Listed, on: str) -> Owner | None:
        if company_id := self.matches.companies.get(line.security_id):
            return Owner(company_id)
        if issuer := self.issuer(line, on):
            return self._registered(issuer, on)
        if company_id := self.registry.find(IdScheme.ISIN, line.isin):
            return Owner(company_id)
        today = self.today.get(line.security_id)
        if today is None or not (today.company_id or today.text_id):
            return None
        if today.company_id is None and today.text_id == f"isin_{line.isin}" and self.registry.of_text_id(today.text_id).company_id is None:
            return None  # the import's stand-in for "no company found"
        return Owner(today.company_id) if today.company_id else self.registry.of_text_id(today.text_id or "")

    def issuer(self, line: Listed, on: str) -> str | None:
        """The Security Master's one issuer on that day, by ISIN, else by LEI."""
        if on not in self._indexes:
            self._indexes[on] = IdentifierIndex(self.master, on)
        for scheme, value in (("ISIN", line.isin), ("LEI", line.lei)):
            issuers = self._indexes[on].resolve(scheme, value) if value else []
            if len(issuers) == 1:
                return issuers[0]
        return None

    def _registered(self, issuer: str, on: str) -> Owner:
        """The issuer's company as a release finds it: by its id, else by any of its LEIs and ISINs, when they all say the same."""
        owner = self.registry.of_text_id(issuer)
        if owner.company_id is None:
            found = {self.registry.find(scheme, value) for scheme, value in self._identifiers_of(issuer, on)} - {None}
            if len(found) == 1:
                return Owner(found.pop())
        return owner

    def _identifiers_of(self, issuer: str, on: str) -> list[tuple[str, str]]:
        if not self._by_issuer:
            for row in self.master:
                self._by_issuer[row.issuer_key].append(row)
        return [(r.scheme, r.value) for r in self._by_issuer[issuer]
                if r.scheme in REGISTERED and not (r.valid_from and on < r.valid_from) and not (r.valid_to and on >= r.valid_to)]  # fmt: skip


def read_finder(session: Session, security_ids: Iterable[str], master: list[IdentifierMap] | None) -> CompanyFinder:
    """`master`: the Security Master a state brings; None: the one in use."""
    rows = IdentifierMapStore(session.connection()).rows() if master is None else master
    return CompanyFinder(read_registry(session), read_matches(session), rows, _securities_today(session, set(security_ids)))


def _securities_today(session: Session, security_ids: set[str]) -> dict[str, SecurityToday]:
    """By the ids asked for: ARP's own id of a security, or the ISIN a file names it by where ARP has it under another id."""
    rows = session.execute(text("""
        SELECT s.isin, s.security_id, s.name, s.asset_class, COALESCE(s.company_uuid, r.company_uuid), COALESCE(s.company_id, r.company_id)
        FROM securities s LEFT JOIN security_resolutions r ON r.security_id = s.security_id AND NOT r.needs_review
        WHERE s.security_id = ANY(:ids) OR s.isin = ANY(:ids) ORDER BY s.security_id"""), {"ids": sorted(security_ids)})
    found, by_isin = {}, defaultdict(list)
    for isin, *row in rows:
        security = SecurityToday(*row)
        found[security.security_id] = security
        by_isin[isin].append(security)
    for isin, securities in by_isin.items():
        if isin and isin not in found and len({(s.company_id, s.text_id) for s in securities}) == 1:
            found[isin] = securities[0]
    return found
