"""Which company a security without one probably belongs to (spec `data-hub`, decision 28), and why. A person decides."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from typing import NamedTuple
from uuid import UUID

from pydantic import BaseModel

from arp.core.regions import country_name
from arp.domains.data_hub.states.held import HeldSecurity
from arp.domains.data_hub.states.twins import name_key

_INSTRUMENT_WORDS = frozenset((
    "right", "rights", "subscription", "warrant", "warrants", "entitlement", "entitlements", "receipt", "receipts", "adr", "gdr",
    "nil", "paid", "rts", "wts",
))  # fmt: skip


class KnownCompany(NamedTuple):
    company_id: UUID
    name: str
    country: str | None


class MatchSuggestion(BaseModel):
    company_id: UUID
    name: str
    reasons: list[str]


def issuer_key(security_name: str) -> str:
    """The issuer in a security's name: "Right, Alpha Biologics Co." is `alpha biologics`."""
    words = re.sub(r"[^\w\s&.'’-]", " ", security_name).split()
    return name_key(" ".join(w for w in words if name_key(w) not in _INSTRUMENT_WORDS))


class Suggester:
    """Looks a security up among all companies and what the portfolios hold of them."""

    def __init__(self, companies: Iterable[KnownCompany], held: Iterable[HeldSecurity]) -> None:
        self._by_name: dict[str, list[KnownCompany]] = defaultdict(list)
        self._by_first_word: dict[str, list[KnownCompany]] = defaultdict(list)
        self._holders: dict[UUID, set[tuple[str, str]]] = defaultdict(set)
        for company in companies:
            if key := name_key(company.name):
                self._by_name[key].append(company)
                self._by_first_word[key.split()[0]].append(company)
        for security in held:
            if security.company_id is not None:
                self._holders[security.company_id] |= _holders_of(security)

    def suggest(self, security: HeldSecurity) -> MatchSuggestion | None:
        """The company, when exactly one fits."""
        key, code = issuer_key(security.name), (security.isin or "")[:2].upper()
        if not key:
            return None
        same_name = self._by_name.get(key, [])
        fits = same_name or [c for c in self._by_first_word.get(key.split()[0], []) if _is_from(c, code) and self._held_beside(c, security)]
        if len(fits) != 1:
            return None
        reasons = [
            ("Same name in the holdings file", bool(same_name)),
            (f"Same country, {code}", _is_from(fits[0], code)),
            ("Its share is held in the same portfolio", self._held_beside(fits[0], security)),
        ]
        return MatchSuggestion(company_id=fits[0].company_id, name=fits[0].name, reasons=[text for text, true in reasons if true])

    def _held_beside(self, company: KnownCompany, security: HeldSecurity) -> bool:
        return bool(self._holders.get(company.company_id, set()) & _holders_of(security))


def _holders_of(security: HeldSecurity) -> set[tuple[str, str]]:
    return {(h.kind, h.holder_id) for h in security.held_in}


def _is_from(company: KnownCompany, code: str) -> bool:
    return bool(code and company.country) and country_name(company.country) == country_name(code)
